"""Public adapter for a single immutable list under a published ECR parent."""

from collections.abc import Mapping

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from jobs.api import job_creation_response
from jobs.models import Job

from .failures import JIRA_READ_ERRORS
from .permissions import SUBTASKS, require_application
from .session_http import jira_read_error_response, jira_session_error_response, reject_jira_credentials
from .sessions import JiraSessionError, jira_connector_for
from .subtask_contracts import sanitize_subtask_fields, validate_item_field_contract
from .subtask_jobs import JOB_KIND, enqueue_subtask_batch, operation_identifier
from .subtask_serializers import SubtaskBatchSerializer


def selected_items(data, issue_key):
    """Bind each supplied row to the server-confirmed issue, excluding target overrides."""

    if not isinstance(data, Mapping) or set(data) != {"items"}:
        raise ValidationError({"items": "Supply only the selected list of subtasks."})
    serializer = SubtaskBatchSerializer(data={"issue": issue_key, "items": data["items"]})
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data["items"]


@reject_jira_credentials
def reviewed_subtask_response(request, *, issue_key, projects, workflow_id):
    """Recover the latest attempt or validate a list against live JIRA metadata."""

    require_application(request.user, SUBTASKS)
    key = f"ecr-subtasks-{workflow_id}"
    items = selected_items(request.data, issue_key) if request.method == "POST" else None
    if items is None:
        latest = Job.objects.filter(
            owner=request.user,
            kind=JOB_KIND,
            parameters__operation_id=operation_identifier(request.user.pk, key),
            parameters__ecr_workflow_id=workflow_id,
            parameters__issue_key=issue_key,
        ).order_by("-created_at").first()
        if latest:
            return Response({"job_id": str(latest.id), "status": latest.status})

    try:
        connector = jira_connector_for(request.user)
        connector.set_issue(issue_key)
        fields = sanitize_subtask_fields(connector.get_subtask_fields())
    except JiraSessionError as error:
        return jira_session_error_response(error)
    except JIRA_READ_ERRORS as error:
        return jira_read_error_response(
            error, "load JIRA subtask fields for this ECR", "JIRA_SUBTASK_FIELDS_UNAVAILABLE",
        )
    if items is None:
        return Response({"fields": fields})

    validate_item_field_contract(items, fields)
    job, created = enqueue_subtask_batch(
        request.user, issue_key, projects, items, key,
        getattr(request, "request_id", ""), ecr_workflow_id=workflow_id,
    )
    return job_creation_response(job, created)
