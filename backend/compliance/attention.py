"""Current, user-specific Compliance alerts. Reads never query vendor services."""

from datetime import datetime, time
from hashlib import sha256

from django.db.models import F, Q, Value
from django.db.models.functions import Coalesce, Trim
from django.utils import timezone

from orgs.access_policy import authorized_compliance_project_ids

from .follows import active_follows
from .models import RevisionCheck


def compliance_attention_items(user, item_factory, visible):
    follows = active_follows(user)
    today = timezone.localdate()
    late = follows.filter(
        Q(document__release_date__isnull=True) | Q(document__release_date__gt=today)
    ).alias(
        target=Coalesce("document__revised_target_date", "document__target_date"),
    ).filter(target__lt=today).order_by("target", "pk")
    # Do not turn an AW Center edit into a vendor alert. Evidence is only valid
    # while the identity and registered issue still match the checked snapshot.
    revisions = RevisionCheck.objects.filter(
        follow__in=follows,
        follow__document__project_id__in=authorized_compliance_project_ids(user, "integrate"),
        follow__document__project__module_links__domain=F("provider"),
    ).exclude(published_issue="").exclude(published_issue=F("registered_issue")).filter(
        _matches(RevisionCheck.Target.DOCUMENT, "document_no", "document_issue")
        | _matches(RevisionCheck.Target.COVER, "cover_page__number", "cover_page__issue")
    ).select_related("follow__document__project").order_by("-checked_at", "pk")
    return [
        *visible(late, lambda follow: _overdue_item(item_factory, follow)),
        *visible(revisions, lambda check: _revision_item(item_factory, check)),
    ]


def _matches(target, number, issue):
    return Q(
        target=target,
        number=Trim("follow__document__" + number),
        registered_issue=Trim(Coalesce("follow__document__" + issue, Value(""))),
    )


def _document_path(document):
    return f"/compdocs/{document.project.slug}?document={document.pk}&workspace=tracking"


def _overdue_item(factory, follow):
    document = follow.document
    target = document.current_target_date
    due_at = timezone.make_aware(datetime.combine(target, time.min))
    return factory(
        identifier=f"compliance-overdue:{follow.pk}:{target.isoformat()}",
        kind="compliance_overdue",
        severity="warning",
        title=f"Delivery overdue: {document.document_name}",
        detail=f"No delivery has occurred by today for the {target:%d.%m.%Y} target.",
        guidance="Consider emailing the responsible people about the overdue delivery.",
        mail_target={"project": document.project.slug, "document_id": str(document.pk)},
        action_label="Open document",
        action_path=_document_path(document),
        occurred_at=due_at,
        due_at=due_at,
    )


def _revision_item(factory, check):
    document = check.follow.document
    # The decision key must fit the Action Center limit and stay stable on refresh.
    evidence = (check.follow_id, check.target, check.number, check.provider, check.published_issue)
    key = sha256(str(evidence).encode()).hexdigest()
    return factory(
        identifier=f"compliance-revision:{key}",
        kind="compliance_revision",
        severity="warning",
        title=f"{check.get_target_display()} revision differs: {document.document_name}",
        detail=(
            f"{check.number} · AW Center: {check.registered_issue or '—'} · "
            f"{check.get_provider_display()}: {check.published_issue}"
        ),
        guidance="Check the published revision against the registered revision.",
        action_label="Open document",
        action_path=_document_path(document),
        occurred_at=check.checked_at,
        due_at=None,
    )
