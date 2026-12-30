"""Authenticated Watcher reminder draft endpoint."""

from jira import JIRAError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import error_response
from integrations.jira.client import JiraSubtaskLimitExceeded
from integrations.jira.sessions import JiraSessionError

from .permissions import WATCHER, application_access
from .session_http import jira_session_error_response, reject_jira_credentials
from .document_snapshot import DccSnapshotError
from .reminder_serializers import ReminderDraftSerializer
from .reminder_service import prepare_reminder_draft


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(WATCHER)])
@reject_jira_credentials
def reminder_draft(request, record_id):
    """Return only the fields required by the operator's local mail client."""
    serializer = ReminderDraftSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        draft = prepare_reminder_draft(request.user, record_id, serializer.validated_data)
    except JiraSessionError as error:
        return jira_session_error_response(error)
    except DccSnapshotError as error:
        return error_response(str(error), error.code, response_status=error.response_status)
    except JiraSubtaskLimitExceeded:
        return error_response(
            "The parent has too many subtasks for one reminder.", "DCC_REMINDER_SUBTASK_LIMIT", response_status=400,
        )
    except (JIRAError, ValueError):
        return error_response(
            "JIRA could not prepare the reminder.",
            "DCC_REMINDER_JIRA_UNAVAILABLE",
            response_status=502,
        )
    return Response(draft, headers={"Cache-Control": "private, no-store"})
