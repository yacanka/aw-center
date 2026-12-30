"""Canonical Watcher routes; no browser-supplied integration credentials."""

from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import error_response
from integrations.jira.sessions import JiraSessionError
from .permissions import WATCHER, application_access
from .failures import JIRA_READ_ERRORS
from .session_http import jira_read_error_response, jira_session_error_response, reject_jira_credentials
from .access_policy import project_records_for_user
from .document_snapshot import DccSnapshotError
from .record_serializers import JiraTrackedIssueSerializer, WatcherStatusBatchSerializer
from .subtask_serializers import SubtaskTargetSerializer
from .watcher_service import import_watcher_record, live_watcher_status, live_watcher_statuses


def watcher_response(operation):
    try:
        return operation()
    except JiraSessionError as error:
        return jira_session_error_response(error)
    except DccSnapshotError as error:
        return error_response(str(error), error.code, response_status=error.response_status)
    except JIRA_READ_ERRORS as error:
        return jira_read_error_response(error, "load the issue for Watcher", "DCC_WATCHER_JIRA_UNAVAILABLE")


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(WATCHER)])
@reject_jira_credentials
def import_watcher_issue(request):
    serializer = SubtaskTargetSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return watcher_response(lambda: Response(JiraTrackedIssueSerializer(import_watcher_record(
        request.user, serializer.validated_data["issue"])).data, status=201))


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(WATCHER)])
@reject_jira_credentials
def watcher_status(request, record_id):
    record = get_object_or_404(project_records_for_user(request.user), pk=record_id)
    return watcher_response(lambda: Response(live_watcher_status(request.user, record)))


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(WATCHER)])
@reject_jira_credentials
def watcher_status_batch(request):
    serializer = WatcherStatusBatchSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    record_ids = serializer.validated_data["record_ids"]
    return watcher_response(lambda: Response({"results": live_watcher_statuses(request.user, record_ids)}))
