"""Apply a saved subtask list only to the owner's confirmed ECR issue."""

from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from integrations.jira.reviewed_subtasks import reviewed_subtask_response

from .ecr_access import PUBLISHER, require_ecr_role
from .ecr_contracts import EcrStateConflict
from .models import EcrWorkflow, EcrWorkflowStatus


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def ecr_workflow_subtasks(request, workflow_id):
    """Use the frozen parent and project scope, never a caller-supplied issue key."""

    workflow = get_object_or_404(EcrWorkflow, pk=workflow_id, owner=request.user)
    require_ecr_role(request.user, workflow, PUBLISHER)
    state = workflow.publication_state
    if (
        workflow.status != EcrWorkflowStatus.PUBLISHED
        or not workflow.jira_issue_key
        or not state.get("parent_confirmed")
        or not state.get("attachment_confirmed")
        or workflow.selected_subtasks
    ):
        raise EcrStateConflict()
    return reviewed_subtask_response(
        request,
        issue_key=workflow.jira_issue_key,
        projects=list(workflow.projects.all()),
        workflow_id=str(workflow.id),
    )
