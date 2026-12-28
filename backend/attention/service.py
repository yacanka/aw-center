"""Permission-aware attention signals spanning AW Center workflows."""

from datetime import timedelta
from itertools import islice

from django.db.models import Count, F, Q
from django.utils import timezone

from awcenter.job_links import visible_owned_jobs
from compliance.attention import compliance_attention_items
from compliance.models import ImportAudit
from integrations.jira.issue_draft_models import JiraIssueDraft, JiraIssueDraftStatus
from jobs.models import Job
from jobs.recovery import recovery_hint
from orgs.access_policy import authorized_project_ids
from orgs.models import ProjectRoleAssignment
from users.models import UserInvitation

from .decisions import hidden_item_keys
from .job_attention import FAILURES, actionable_jobs, public_failure_code

MAX_SOURCE_ITEMS = 6
MAX_ITEMS = 12
RECENT_WINDOW = timedelta(days=14)
INVITATION_WARNING_WINDOW = timedelta(hours=6)
SEVERITY_ORDER = {"critical": 0, "warning": 1}


def build_action_center(user, *, include_codes=False):
    """Return one user's bounded and decision-filtered attention payload."""

    items = sorted(available_items(user), key=item_sort_key)
    visible_items = items[:MAX_ITEMS]
    return {
        "generated_at": timezone.now(),
        "summary": item_summary(visible_items),
        "items": [public_item(item, include_codes) for item in visible_items],
    }


def available_items(user, requested_id=None):
    """Return all currently authorized attention candidates for one user."""

    hidden = hidden_item_keys(user)
    hidden.discard(requested_id)

    def visible(query, factory):
        candidates = map(factory, query.iterator(chunk_size=32))
        return list(islice((item for item in candidates if item["id"] not in hidden), MAX_SOURCE_ITEMS))

    items = job_items(user, visible, requested_id)
    items.extend(jira_draft_items(user, visible))
    items.extend(import_items(user, visible))
    if can_manage_invitations(user):
        items.extend(invitation_items(visible))
    items.extend(compliance_attention_items(user, attention_item, visible))
    return items


def job_items(user, visible, requested_id):
    """Return unresolved recent failures owned by the current user."""

    owned = visible_owned_jobs(user, Job.objects).filter(updated_at__gte=recent_boundary())
    jobs = actionable_jobs(user, owned, requested_id=requested_id).order_by("-updated_at", "pk")
    return visible(jobs, job_item)


def job_item(job):
    """Convert one safe job failure into an attention item."""

    detail = job.message or {
        "JOB_TIMEOUT": "The job exceeded its time limit.",
        "JOB_LEASE_EXPIRED": "The worker stopped reporting progress before the job finished.",
        "JOB_INPUT_CORRUPT": "The saved input no longer matches the original upload.",
    }.get(job.error_code, "The worker stopped before it could confirm a result for this job.")
    return attention_item(
        identifier=f"job:{job.pk}",
        kind="job",
        severity="critical",
        title=job.title,
        detail=detail,
        _code=public_failure_code(job),
        guidance=recovery_hint(public_failure_code(job)),
        action_label="Review job",
        action_path=f"/jobs?job={job.pk}",
        occurred_at=job.updated_at,
    )


def jira_draft_items(user, visible):
    """Return approved or failed bridge drafts that still need a human action."""

    project_ids = authorized_project_ids(
        user,
        ProjectRoleAssignment.Domain.JIRA,
        ProjectRoleAssignment.Role.VIEWER,
    )
    drafts = (
        JiraIssueDraft.objects.filter(
            owner=user,
            status__in=[JiraIssueDraftStatus.APPROVED, *FAILURES],
            updated_at__gte=recent_boundary(),
        )
        .exclude(status__in=FAILURES, publication_job__status__in=FAILURES, publication_job__owner=user)
        .annotate(
            project_count=Count("projects", distinct=True),
            authorized_project_count=Count(
                "projects",
                filter=Q(projects__id__in=project_ids, projects__enabled=True),
                distinct=True,
            ),
        )
        .filter(
            project_count__gt=0,
            project_count=F("authorized_project_count"),
        )
        .order_by("-updated_at", "pk")
    )
    return visible(drafts, jira_draft_item)


def jira_draft_item(draft):
    """Convert one unresolved JIRA bridge state into a safe attention item."""

    failed = draft.status in FAILURES
    detail = "Approved draft awaits publication."
    if failed:
        detail = draft.last_error_message or "AW Center could not confirm publication of this draft in JIRA."
    return attention_item(
        identifier=f"jira-draft:{draft.pk}", kind="jira_draft",
        _code=("RECONCILIATION_REQUIRED" if draft.status == "reconciliation_required"
               else "JIRA_DRAFT_PUBLISH_FAILED" if failed else None),
        severity="critical" if failed else "warning",
        title=draft.summary, detail=detail,
        guidance=(recovery_hint(draft.last_error_code or "JIRA_DRAFT_PUBLISH_FAILED") if failed
                  else "Publish the approved version or revise it before sending."),
        action_label="Review JIRA draft", action_path=f"/jobs?job={draft.source_job_id}",
        occurred_at=draft.updated_at,
    )


def import_items(user, visible):
    """Return recent failed or partially rejected import audits."""

    project_ids = authorized_project_ids(
        user,
        ProjectRoleAssignment.Domain.COMPLIANCE,
        ProjectRoleAssignment.Role.VIEWER,
    )
    audits = ImportAudit.objects.filter(
        project_id__in=project_ids,
        status__in=[ImportAudit.Status.FAILED, ImportAudit.Status.PARTIAL],
        started_at__gte=recent_boundary(),
    ).select_related("project").order_by("-started_at", "pk")
    return visible(audits, import_item)


def import_item(audit):
    """Convert one sanitized import audit into an attention item."""

    failed = audit.status == ImportAudit.Status.FAILED
    code = "IMPORT_ROWS_REJECTED"
    detail = f"{audit.rejected_count} of {audit.total_rows} rows rejected."
    guidance = "Review the recorded row errors, correct the source file, and import again."
    if audit.skipped_count:
        code = "IMPORT_ROWS_SKIPPED"
        detail = f"{audit.skipped_count} of {audit.total_rows} rows skipped due to project permissions."
        if audit.rejected_count:
            detail += f" {audit.rejected_count} rejected due to errors."
        guidance = "Review the skipped rows and check the required project permissions before retrying."
    elif failed:
        first = next(iter(audit.error_summary or []), {})
        if isinstance(first, dict) and first.get("code") in ("IMPORT_TARGET_CONFLICT", "VERSION_CONFLICT"):
            code = "IMPORT_TARGET_CONFLICT"
            detail = "The import targets changed after preview."
            guidance = "Run a new preview and review the changes before confirming the import."
        else:
            code = "IMPORT_CONFIRMATION_FAILED"
            detail = "AW Center could not finish confirming this import."
            guidance = "Review the import history and current records before starting a new preview."
    return attention_item(
        identifier=f"import:{audit.pk}",
        _code=code,
        kind="import",
        severity="critical" if failed else "warning",
        title=f"CompDoc import: {audit.source_filename}",
        detail=detail,
        guidance=guidance,
        action_label="Review import",
        action_path=f"/compdocs/{audit.project.slug}?audit={audit.pk}",
        occurred_at=audit.started_at,
    )


def invitation_items(visible):
    """Return active invitations approaching their expiry boundary."""

    now = timezone.now()
    invitations = UserInvitation.objects.filter(
        used_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=now,
        expires_at__lte=now + INVITATION_WARNING_WINDOW,
    ).order_by("expires_at", "pk")
    return visible(invitations, invitation_item)


def invitation_item(invitation):
    """Convert one expiring invitation into an administrator action."""

    return attention_item(
        identifier=f"invitation:{invitation.pk}",
        kind="invitation",
        severity="warning",
        title=f"Invitation expires soon: {invitation.email}",
        detail="The invitation will expire within six hours.",
        guidance="Confirm delivery or create a replacement link before it expires.",
        action_label="Manage invitations",
        action_path="/users?invitations=active",
        occurred_at=invitation.created_at,
        due_at=invitation.expires_at,
    )


def attention_item(**values):
    """Attach an internal timestamp used only for deterministic ranking."""

    values["id"] = values.pop("identifier")
    return {**values, "_sort_at": values["occurred_at"]}


def item_sort_key(item):
    """Sort critical signals first and newest signals first within severity."""

    return SEVERITY_ORDER[item["severity"]], -item["_sort_at"].timestamp()


def public_item(item, include_codes=False):
    """Remove internal ranking metadata from one response item."""

    result = {key: value for key, value in item.items() if not key.startswith("_")}
    if include_codes and item.get("_code"):
        result["code"] = item["_code"]
    return result


def item_summary(items):
    """Count visible attention items by severity."""

    critical = sum(item["severity"] == "critical" for item in items)
    warning = sum(item["severity"] == "warning" for item in items)
    return {"total": len(items), "critical": critical, "warning": warning}


def can_manage_invitations(user):
    """Mirror the invitation API's delegated administrator boundary."""

    return bool(user.is_staff and user.has_perm("auth.add_user"))


def recent_boundary():
    """Return the bounded action-center history window."""
    return timezone.now() - RECENT_WINDOW
