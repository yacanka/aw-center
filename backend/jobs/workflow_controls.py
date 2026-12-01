"""Recovery and user controls for durable workflows."""

from datetime import timedelta

from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone

from .models import Job, JobStatus
from .services import request_cancellation
from .workflow_models import WorkflowRun, WorkflowStatus
from .workflow_services import synchronize_workflow_job
from .workflow_state import ACTIVE_WORKFLOW_STATUSES, set_workflow_state


def reconcile_active_workflows():
    """Heal workflows interrupted after a durable job state transition."""

    terminal = (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.RECONCILIATION_REQUIRED)
    cutoff = timezone.now() - timedelta(seconds=30)
    current = Job.objects.filter(workflow_run=OuterRef("pk"), workflow_step=OuterRef("current_step")).order_by(
        "-attempt", "-created_at", "-id",
    )
    candidates = WorkflowRun.objects.filter(status__in=ACTIVE_WORKFLOW_STATUSES).annotate(
        current_status=Subquery(current.values("status")[:1])
    ).filter(Q(current_status__in=terminal) | Q(current_status__isnull=True, created_at__lt=cutoff))
    for workflow_id in candidates.order_by("created_at", "id").values_list("id", flat=True)[:100]:
        with transaction.atomic():
            workflow = WorkflowRun.objects.select_for_update().get(pk=workflow_id)
            if workflow.status not in ACTIVE_WORKFLOW_STATUSES:
                continue
            job = workflow.jobs.filter(workflow_step=workflow.current_step).order_by("-attempt", "-created_at", "-id").first()
            if job and job.status in terminal:
                synchronize_workflow_job(job)
            elif not job and workflow.created_at < cutoff:
                set_workflow_state(
                    workflow, WorkflowStatus.FAILED,
                    "The first workflow step could not be queued.", "WORKFLOW_INITIALIZATION_FAILED",
                )


def cancel_workflow(workflow):
    """Request cancellation and preserve the worker-confirmed terminal state."""

    active_jobs = workflow.jobs.filter(
        status__in=[JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.CANCEL_REQUESTED]
    )
    for job in active_jobs:
        request_cancellation(job)
    workflow.refresh_from_db()
    if workflow.status in ACTIVE_WORKFLOW_STATUSES and not active_jobs.exists():
        set_workflow_state(workflow, WorkflowStatus.CANCELLED, "Workflow cancelled.", "")
    return workflow
