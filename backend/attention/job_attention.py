"""One live decision and supersession policy for job notices, summaries and lists."""

import re
from datetime import timedelta

from django.db.models import CharField, Exists, OuterRef, Q, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Concat, Replace
from django.utils import timezone

from jobs.models import Job, JobEvent, JobStatus

from .models import ActionCenterDecision

FAILURES = (JobStatus.FAILED, JobStatus.RECONCILIATION_REQUIRED)
CHANGE_LIMIT = 50


def _compact_uuid(value):
    # Django stores UUIDs without separators on SQLite and with them on PostgreSQL.
    return Replace(Cast(value, CharField()), Value("-"), Value(""))


def actionable_jobs(user, owned, *, requested_id=None):
    """Filter an already authorized queryset before any ordering or pagination."""
    newer_attempt = Job.objects.filter(owner=user, retry_of_id=OuterRef("pk"))
    resumed = Job.objects.filter(
        owner=user, kind="dcc.create_jira_subtasks", source_job_id=OuterRef("pk"),
        parameters__mode="resume",
    ).alias(
        resumed_id=_compact_uuid(KeyTextTransform("resume_of", "parameters")),
    ).filter(resumed_id=_compact_uuid(OuterRef("pk")))
    hidden = ActionCenterDecision.objects.filter(user=user).filter(
        Q(acknowledged_at__isnull=False) | Q(snoozed_until__gt=timezone.now())
    )
    if requested_id:
        hidden = hidden.exclude(item_key=requested_id)
    hidden = hidden.alias(compact_key=Replace("item_key", Value("-"), Value(""))).filter(
        Q(compact_key=Concat(Value("job:"), _compact_uuid(OuterRef("pk"))))
        | Q(compact_key=Concat(Value("jiradraft:"), _compact_uuid(OuterRef("jira_publication_draft__pk"))))
    )
    return owned.filter(status__in=FAILURES).filter(
        ~Exists(newer_attempt),
        ~Q(kind="dcc.create_jira_subtasks") | ~Exists(resumed),
        ~Q(kind="dcc.publish_jira_draft") | Q(jira_publication_draft__status__in=(*FAILURES, "publishing")),
        ~Q(kind="automations.publish_ecr_jira") | Q(ecr_publication_workflow__status__in=(*FAILURES, "publishing")),
        ~Q(kind="compliance.allocate_cover_page_number") | Q(cover_page_number_allocations__isnull=False),
        ~Exists(hidden),
    )


def public_failure_code(job):
    if job.status == JobStatus.RECONCILIATION_REQUIRED:
        return "RECONCILIATION_REQUIRED"
    return job.error_code if re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", job.error_code) else "JOB_FAILED"


def job_changes(user, owned, *, after=None, since=None, elapsed_ms=None):
    """Advance past hidden events too. A caller may overlap reads to catch late commits."""
    events = JobEvent.objects.filter(job_id__in=owned.values("pk"), status__in=FAILURES)
    baseline = None
    if elapsed_ms is not None:
        # Anchor the first read to server time, even after a disconnected start.
        boundary = timezone.now() - timedelta(milliseconds=min(elapsed_ms, 365 * 86400000))
        baseline = events.filter(created_at__lt=boundary).order_by("-pk").values_list("pk", flat=True).first() or 0
        after = baseline
    if after is None and since is None:
        latest = events.order_by("-pk").values_list("pk", flat=True).first()
        return {"cursor": latest or 0, "more": False, "items": []}

    events = events.filter(pk__gt=after or 0)
    if since is not None:
        events = events.filter(created_at__gte=since)
    rows = list(events.order_by("pk").values_list("pk", "job_id", "status")[:CHANGE_LIMIT + 1])
    batch = rows[:CHANGE_LIMIT]
    candidates = owned.filter(pk__in=[row[1] for row in batch])
    jobs = {job.id: job for job in actionable_jobs(user, candidates).only("id", "status", "error_code")} if batch else {}
    return {
        **({"baseline": baseline} if baseline is not None else {}),
        "cursor": batch[-1][0] if batch else after or 0,
        "more": len(rows) > CHANGE_LIMIT,
        "items": [
            {"event_id": event_id, "job_id": str(job_id), "status": status, "code": public_failure_code(jobs[job_id])}
            for event_id, job_id, status in batch if job_id in jobs and jobs[job_id].status == status
        ],
    }
