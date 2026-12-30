"""Marker-idempotent worker executor for bounded JIRA subtask batches."""

import json

from rest_framework.exceptions import PermissionDenied, ValidationError

from integrations.jira.contracts import validate_issue_key
from integrations.jira.field_values import encode_value
from integrations.jira.failures import JIRA_READ_ERRORS, create_result_is_uncertain, jira_read_failure, jira_write_detail
from integrations.jira.sessions import JiraSessionError, jira_connector_for, require_jira_session
from jobs.artifacts import materialize_job_input, temporary_output
from jobs.contracts import JobExecutionFailure, JobExecutionResult, JobExecutionUncertain
from jobs.execution import cancellation_requested, update_progress

from .access_policy import enabled_projects_by_ids
from .subtask_jobs import JOB_KIND, load_payload, require_batch_scope


def execute_jira_subtask_batch(job):
    """Create missing marker-bound subtasks and emit a private receipt."""

    validate_authorization(job, job.parameters)
    input_path = materialize_job_input(job)
    output_path = temporary_output(".json")
    result_ready = False
    created_keys = []
    reused_keys = []
    try:
        payload = load_payload(input_path, job)
        client = resolve_connector(job)
        encoded_fields = prepare_extra_fields(client, payload)
        total = len(payload["items"])
        for index, item in enumerate(payload["items"], start=1):
            if cancellation_requested(job.id):
                from jobs.contracts import JobCancelled

                raise JobCancelled()
            marker = marker_label(payload["operation_id"], index)
            update_progress(job.id, progress_before(index, total), f"Checking subtask {index} of {total}.")
            existing = find_existing(job, client, marker)
            if existing:
                reused_keys.append(existing)
                continue
            extra_fields = encoded_fields[index - 1]
            fields = client.build_subtask_fields(
                item["summary"],
                item.get("description", ""),
                item.get("assignee") or None,
                item.get("due_date"),
                {
                    **extra_fields,
                    "labels": [*(extra_fields.get("labels") or []), marker, "aw-center-subtask"],
                },
            )
            if "assignee" in extra_fields:
                fields["assignee"] = extra_fields["assignee"]
            ensure_session(job)
            validate_authorization(job, payload)
            try:
                issue = client.create_subtask_from_fields(fields, item.get("assignee") or None)
                created_keys.append(validate_issue_key(issue.key))
            except Exception as error:
                if create_result_is_uncertain(error):
                    raise JobExecutionUncertain(jira_write_detail(
                        error, f"JIRA may have created subtask {index}. Resume the original batch to check.",
                    )) from error
                raise JobExecutionFailure(
                    jira_write_detail(error, f"JIRA rejected subtask {index}."),
                    "JIRA_SUBTASK_CREATE_REJECTED",
                    retryable=False,
                ) from error
        receipt = {
            "type": "jira_subtask_batch",
            "issue_key": payload["issue_key"],
            "created_count": len(created_keys),
            "reused_count": len(reused_keys),
            "subtask_keys": created_keys + reused_keys,
        }
        output_path.write_text(
            json.dumps(receipt, separators=(",", ":"), sort_keys=True),
            encoding="utf-8",
        )
        result_ready = True
        return JobExecutionResult(
            output_path,
            "jira-subtask-receipt.json",
            f"Confirmed {total} JIRA subtasks.",
            receipt,
        )
    except (JobExecutionFailure, JobExecutionUncertain) as error:
        # This attempt stops at the first error. A failed lookup is not a failed create.
        confirmed = len(created_keys) + len(reused_keys)
        rejected = error.code == "JIRA_SUBTASK_CREATE_REJECTED"
        uncertain = isinstance(error, JobExecutionUncertain)
        if confirmed or rejected or uncertain:
            error.batch_counts = {
                "confirmed_count": confirmed,
                "failed_count": int(rejected),
                "uncertain_count": int(uncertain),
            }
        raise
    finally:
        input_path.unlink(missing_ok=True)
        if not result_ready:
            output_path.unlink(missing_ok=True)


def validate_authorization(job, payload):
    if not job.owner.is_active:
        # Preserve credential invalidation and the reconnect error for disabled accounts.
        ensure_session(job)
    try:
        projects = enabled_projects_by_ids(payload["project_ids"])
        require_batch_scope(job.owner, projects, job.parameters)
    except PermissionDenied as error:
        raise JobExecutionFailure(
            "JIRA application access or project scope is no longer available.",
            "JIRA_APPLICATION_REQUIRED",
        ) from error


def resolve_connector(job):
    try:
        client = jira_connector_for(job.owner)
        client.set_issue(job.parameters["issue_key"])
        return client
    except JiraSessionError as error:
        raise JobExecutionFailure(
            "Reconnect JIRA before creating subtasks.",
            "JIRA_RECONNECT_REQUIRED",
        ) from error


def prepare_extra_fields(client, payload):
    """Revalidate and encode the live JIRA field contract before any external write."""

    from .subtask_contracts import sanitize_subtask_fields, validate_item_field_contract

    try:
        metadata = client.get_subtask_fields()
        public_metadata = sanitize_subtask_fields(metadata)
        validate_item_field_contract(payload["items"], public_metadata)
        public_field_ids = {item["id"] for item in public_metadata}
        fields_by_id = {
            field["id"]: field
            for field in metadata
            if field.get("id") in public_field_ids
        }
        encoded_items = []
        for item in payload["items"]:
            values = dict(item.get("fields", {}))
            if item.get("assignee") and "assignee" in fields_by_id:
                values["assignee"] = item["assignee"]
            encoded_items.append({
                key: encode_value(value, fields_by_id[key])
                for key, value in values.items()
                if value not in (None, "", [])
            })
        return encoded_items
    except JIRA_READ_ERRORS as error:
        detail, code = jira_read_failure(
            error, "check JIRA fields before creating subtasks", "JIRA_SUBTASK_FIELDS_UNAVAILABLE",
        )
        raise JobExecutionFailure(detail, code) from error
    except (ValidationError, ValueError, KeyError, TypeError) as error:
        raise JobExecutionFailure(
            "The saved subtask values no longer match the current JIRA fields.",
            "JIRA_SUBTASK_FIELD_CONTRACT_CHANGED",
        ) from error


def find_existing(job, client, marker):
    ensure_session(job)
    try:
        issue = client.find_issue_by_label(marker)
        return validate_issue_key(issue.key) if issue else None
    except Exception as error:
        raise JobExecutionFailure(
            jira_write_detail(error, "AW Center could not check which subtasks already exist."),
            "JIRA_SUBTASK_MARKER_LOOKUP_FAILED",
        ) from error


def ensure_session(job):
    try:
        require_jira_session(job.owner)
    except JiraSessionError as error:
        raise JobExecutionFailure(
            "Reconnect JIRA before creating subtasks.",
            "JIRA_RECONNECT_REQUIRED",
        ) from error


def marker_label(operation_id, index):
    return f"awcenter-st-{operation_id}-{index}"


def progress_before(index, total):
    return min(95, int(((index - 1) / max(total, 1)) * 95))
