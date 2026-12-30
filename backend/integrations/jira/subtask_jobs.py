"""Durable enqueue and explicit-resume boundary for JIRA subtask batches."""

import hashlib
import json

from django.core.files.base import ContentFile
from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from integrations.jira.sessions import require_jira_session
from jobs.artifacts import materialize_job_input
from jobs.contracts import JobExecutionFailure
from jobs.models import Job, JobStatus
from jobs.services import create_job, require_idempotency_key
from orgs.access_policy import has_role_for_all_projects, require_project_features

from .permissions import MINUTES, SUBTASKS
from .access_policy import JIRA_DOMAIN, PUBLISHER, enabled_projects_by_ids, require_project_scope
from .subtask_serializers import MAX_SUBTASKS_PER_BATCH

JOB_KIND = "dcc.create_jira_subtasks"


def batch_application(parameters):
    # Only the meeting endpoint sets this flag. Older plans belong to Subtasks.
    return MINUTES if parameters.get("meeting") is True else SUBTASKS


def require_batch_scope(actor, projects, parameters):
    """Recheck the originating application's grants on submission, resume and execution."""

    require_project_scope(actor, projects, batch_application(parameters))
    if parameters.get("workbook"):
        require_project_features(next(iter(projects)), "jira", "office")
    if parameters.get("ecr_workflow_id") and not has_role_for_all_projects(
        actor, projects, JIRA_DOMAIN, PUBLISHER,
    ):
        raise PermissionDenied({
            "detail": "The publisher role is required for every ECR project.",
            "code": "DCC_PROJECT_ROLE_REQUIRED",
        })


def enqueue_subtask_batch(
    actor, issue_key, projects, items, idempotency_key, request_id="", *,
    meeting=False, workbook=False, ecr_workflow_id=None,
):
    """Persist an immutable, credential-free subtask plan."""

    key = require_idempotency_key(idempotency_key)
    origin = {"meeting": meeting, "workbook": workbook}
    if ecr_workflow_id:
        origin["ecr_workflow_id"] = ecr_workflow_id
    require_batch_scope(actor, projects, origin)
    operation_id = operation_identifier(actor.pk, key)
    payload = {
        "schema_version": 1,
        "operation_id": operation_id,
        "issue_key": issue_key,
        "project_ids": sorted(project.pk for project in projects),
        "items": serialize_items(items),
        **origin,
    }
    parameters = job_parameters(payload, mode="create")
    return create_job(
        actor,
        JOB_KIND,
        f"Create {len(items)} JIRA subtasks for {issue_key}",
        parameters,
        json_input(payload),
        key,
        request_id,
        reconcile_on_lease_loss=True,
    )


@transaction.atomic
def enqueue_subtask_resume(actor, source_job_id, idempotency_key, request_id=""):
    """Create a new fenced attempt that reuses the original provider markers."""

    key = require_idempotency_key(idempotency_key)
    source = Job.objects.select_for_update().filter(
        pk=source_job_id,
        owner=actor,
        kind=JOB_KIND,
    ).first()
    if source is None:
        raise ValidationError({"job": "The subtask job was not found."})
    if source.status not in {JobStatus.FAILED, JobStatus.RECONCILIATION_REQUIRED}:
        raise ValidationError({"job": "Only a failed or uncertain subtask job can be resumed."})
    projects = enabled_projects_by_ids(source.parameters.get("project_ids", ()))
    require_batch_scope(actor, projects, source.parameters)
    require_jira_session(actor)
    input_path = materialize_job_input(source)
    try:
        payload = load_payload(input_path, source)
    finally:
        input_path.unlink(missing_ok=True)
    parameters = job_parameters(payload, mode="resume", resume_of=source.id)
    return create_job(
        actor,
        JOB_KIND,
        f"Resume JIRA subtasks for {payload['issue_key']}",
        parameters,
        json_input(payload),
        key,
        request_id,
        source_job=source,
        reconcile_on_lease_loss=True,
    )


def load_payload(path, job):
    """Verify that both execution and manual resume use the original plan."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise JobExecutionFailure(
            "AW Center could not read the stored JIRA subtask plan.", "JOB_FILE_IO_ERROR",
        ) from error
    except (ValueError, RecursionError) as error:
        raise JobExecutionFailure(
            "AW Center could not decode the stored JIRA subtask plan.", "JIRA_SUBTASK_INPUT_INVALID",
        ) from error
    required = {"schema_version", "operation_id", "issue_key", "project_ids", "items"}
    if not isinstance(payload, dict) or not required.issubset(payload):
        raise JobExecutionFailure("The stored JIRA subtask plan is incomplete.", "JIRA_SUBTASK_INPUT_INVALID")
    items = payload["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_SUBTASKS_PER_BATCH:
        raise JobExecutionFailure(
            f"The stored plan must contain 1 to {MAX_SUBTASKS_PER_BATCH} subtasks.", "JIRA_SUBTASK_INPUT_INVALID",
        )
    if any(payload[key] != job.parameters.get(key) for key in required - {"items"}) or (
        payload.get("meeting", False) != job.parameters.get("meeting", False)
        or payload.get("workbook", False) != job.parameters.get("workbook", False)
        or payload.get("ecr_workflow_id") != job.parameters.get("ecr_workflow_id")
        or len(items) != job.parameters.get("item_count")
    ):
        raise JobExecutionFailure("The stored subtask plan does not match the original job.", "JIRA_SUBTASK_INPUT_INVALID")
    return payload


def operation_identifier(owner_id, idempotency_key):
    digest = hashlib.sha256(f"{owner_id}:{idempotency_key}".encode("utf-8")).hexdigest()
    return digest[:24]


def serialize_items(items):
    return [
        {
            "summary": item["summary"],
            "description": item.get("description", ""),
            "assignee": item.get("assignee", ""),
            "due_date": item["due_date"].isoformat() if item.get("due_date") else None,
            "fields": item.get("fields", {}),
        }
        for item in items
    ]


def job_parameters(payload, *, mode, resume_of=None):
    parameters = {
        "schema_version": payload["schema_version"],
        "operation_id": payload["operation_id"],
        "issue_key": payload["issue_key"],
        "project_ids": payload["project_ids"],
        "item_count": len(payload["items"]),
        "mode": mode,
        "meeting": payload.get("meeting", False),
        "workbook": payload.get("workbook", False),
        "resume_of": str(resume_of) if resume_of else None,
    }
    if payload.get("ecr_workflow_id"):
        parameters["ecr_workflow_id"] = payload["ecr_workflow_id"]
    return parameters


def json_input(payload):
    content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return ContentFile(content.encode("utf-8"), name="jira-subtask-batch.json")
