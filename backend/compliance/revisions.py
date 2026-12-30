"""Verify publications with the subscriber's own connections, outside write transactions."""

from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from requests.exceptions import RequestException
from rest_framework.exceptions import NotFound

from awcenter.cache_locks import atomic_cache_add, cache_entry_lock
from integrations.connections import service as connections
from integrations.docproof import (
    DocProofIncompleteResults, DocProofPublishedRevisionUnavailable, normalize_document_number, search_document_issue,
)
from integrations.teamcenter.exceptions import TeamcenterAuthenticationError, TeamcenterError
from integrations.teamcenter.revisions import published_revision
from orgs.access_policy import (
    authorized_compliance_project_ids, require_compliance_permission, require_project_features,
)

from .dashboard_access import AmbiguousCompany, require_unique_document_company
from .follows import active_follows
from .models import RevisionCheck
from .reset_guard import reset_sensitive_write
from .services import VersionConflict


@dataclass(frozen=True)
class Subject:
    follow_id: UUID
    project_id: int
    target: str
    number: str
    issue: str
    document_version: int
    cover_version: int


def _subjects(user, project_id, provider, number, *, lock=False):
    """Share evidence only among matching follows in the same authorized project."""
    follows = active_follows(user).filter(
        Q(document__document_no=number) | Q(document__cover_page__number=number),
        document__project_id=project_id,
        document__project__module_links__domain=provider,
        document__project_id__in=authorized_compliance_project_ids(user, "integrate"),
    ).order_by("document_id")
    if lock:
        follows = follows.select_for_update(of=("self", "document", "document__project", "document__cover_page"))
    subjects = {}
    for follow in follows:
        document = follow.document
        cover = document.cover_page
        for target, identifier, issue in (
            ("document", document.document_no, document.document_issue),
            ("cover", cover.number, cover.issue),
        ):
            if (identifier or "").strip() == number:
                subjects[follow.pk, target] = Subject(
                    follow.pk, project_id, target, number, (issue or "").strip(), document.version, cover.version,
                )
    return subjects


def _lookup(user, provider, number, version):
    if provider == RevisionCheck.Provider.TEAMCENTER:
        return published_revision(number, owner=user, version=version)
    normalized = normalize_document_number(number)
    if not normalized:
        return None, [], "Document not found", None
    issue, failure = search_document_issue(normalized, owner=user)
    if failure or issue is None:
        return None, [], "Not published" if failure == "unpublished" else "Document not found", None
    return str(issue), [], None, None


@transaction.atomic
@reset_sensitive_write
def _record(user, provider, version, requested, subjects, published, checked_at):
    # Serialize against disconnect, including on SQLite. Never hold locks during a vendor call.
    _, current = connections.fence_credential(user, provider, with_version=True)
    if current != version:
        raise connections.connection_changed()
    subject = subjects[requested]
    active = _subjects(user, subject.project_id, provider, subject.number, lock=True)
    if active.get(requested) != subjects[requested]:
        raise VersionConflict("The followed document changed during the revision check.")
    require_unique_document_company(subject.project_id, provider, subject.number)
    # The credential and matching follows are locked. Write shared covers together
    # and preserve newer results even if a previous request outlived its cache lock.
    newer = set(RevisionCheck.objects.filter(
        follow_id__in={key[0] for key in active}, provider=provider, checked_at__gte=checked_at,
    ).values_list("follow_id", "target"))
    checks = [
        RevisionCheck(
            follow_id=subject.follow_id, provider=provider, target=subject.target,
            number=subject.number, registered_issue=subject.issue,
            published_issue=published or "", checked_at=checked_at,
        )
        for key, subject in subjects.items() if active.get(key) == subject and key not in newer
    ]
    RevisionCheck.objects.bulk_create(
        checks, update_conflicts=True, unique_fields=["follow", "target", "provider"],
        update_fields=["number", "registered_issue", "published_issue", "checked_at"],
    )


def _response(number, *, issue=None, in_work=None, checked_at=None, error=None, released_at=None):
    return {
        "number": number, "issue": issue, "in_work": in_work or [],
        "checked_at": checked_at, "error": error, "released_at": released_at,
    }


def check_revision(*, user, follow_id, target, number, provider, manual=False):
    requested = (follow_id, target)
    follow = active_follows(user).filter(pk=follow_id).first()
    if not follow:
        raise NotFound()
    project = follow.document.project
    require_compliance_permission(user, project, "integrate")
    require_project_features(project, provider)
    subjects = _subjects(user, project.pk, provider, number)
    if requested not in subjects:
        raise VersionConflict("The followed document number changed.")
    try:
        require_unique_document_company(project.pk, provider, number)
        _, version = connections.require_credential(user, provider, with_version=True)
        return _check_connected(user, provider, version, requested, subjects, manual)
    except AmbiguousCompany:
        return _response(number, error="Ambiguous company")
    except DocProofPublishedRevisionUnavailable:
        return _response(number, error="Published, revision unavailable")
    except DocProofIncompleteResults:
        return _response(number, error="Incomplete results")
    except (connections.ConnectionsError, TeamcenterAuthenticationError):
        return _response(number, error="Connection required")
    except (RequestException, TeamcenterError):
        return _response(number, error="Lookup failed")


def _check_connected(user, provider, version, requested, subjects, manual):
    number = subjects[requested].number
    lookup_scope = f"{user.pk}:{subjects[requested].project_id}:{provider}:{number}"
    key = "compliance:revision:" + sha256(lookup_scope.encode()).hexdigest()
    token = uuid4().hex
    if not atomic_cache_add(key, token, timeout=120):
        raise VersionConflict("A revision check for this number is already in progress.")
    try:
        checked_at = timezone.now()
        if not manual:
            recent = _recent_results(user, provider, subjects, checked_at)
            if recent:
                check = recent[requested]
                return _response(number, issue=check.published_issue or None, checked_at=check.checked_at)
        issue, in_work, error, released_at = _lookup(user, provider, number, version)
        if error is None or error in {"Not published", "Document not found"}:
            _record(user, provider, version, requested, subjects, issue, checked_at)
        return _response(
            number, issue=issue, in_work=in_work, checked_at=checked_at, error=error, released_at=released_at,
        )
    finally:
        with cache_entry_lock(key) as acquired:
            if acquired and cache.get(key) == token:
                cache.delete(key)


def _recent_results(user, provider, subjects, now):
    """Do not skip a newly followed sibling just because its shared cover was checked."""
    fresh = RevisionCheck.objects.filter(
        follow__user=user, provider=provider, follow_id__in={key[0] for key in subjects},
        checked_at__gt=now - timedelta(minutes=1),
    )
    results = {(row.follow_id, row.target): row for row in fresh}
    for key, subject in subjects.items():
        row = results.get(key)
        if not row or row.number != subject.number or row.registered_issue != subject.issue:
            return None
    return results
