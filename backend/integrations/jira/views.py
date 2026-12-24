"""Canonical owner-scoped JIRA session resource."""

import logging

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.api_errors import error_response

from orgs.access_policy import enabled_for_module

from .permissions import MINUTES, WATCHER, application_access
from .serializers import JiraSessionConnectSerializer
from .session_http import jira_session_error_response
from .sessions import (
    JiraSessionError,
    disconnect_jira_session,
    restore_jira_session,
    connect_jira_session,
    get_jira_session,
    has_legacy_jira_credential,
)

logger = logging.getLogger(__name__)


@api_view(["GET"])
@permission_classes([IsAuthenticated, application_access(WATCHER, MINUTES)])
def project_options(request):
    """Expose only labels and identifiers for JIRA selections, never project settings."""
    projects = enabled_for_module("jira").order_by("name", "slug").values("name", "slug")
    return Response(list(projects), headers={"Cache-Control": "private, no-store"})


class JiraSessionView(APIView):
    """Connect, inspect, or clear the current user's ephemeral JIRA session."""

    permission_classes = [IsAuthenticated]

    def finalize_response(self, request, response, *args, **kwargs):
        """Apply no-store to successful and rejected credential exchange responses."""

        finalized = super().finalize_response(request, response, *args, **kwargs)
        finalized["Cache-Control"] = "no-store"
        finalized["Pragma"] = "no-cache"
        return finalized

    def get(self, request):
        invalid = reject_query_credentials(request)
        if invalid:
            return invalid
        record = get_jira_session(request.user)
        if record is None:
            return Response(disconnected_payload())
        return Response(record.public_payload())

    def post(self, request):
        invalid = reject_query_credentials(request)
        if invalid:
            return invalid
        serializer = JiraSessionConnectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data.get("personal_access_token")
        try:
            record = connect_jira_session(
                request.user,
                token if token is not None else serializer.validated_data["JSESSIONID"],
                auth_method="personal_access_token" if token is not None else "session_id",
            )
        except JiraSessionError as error:
            return jira_session_error_response(error)
        except Exception as error:
            logger.warning(
                "JIRA session connection failed failure_type=%s",
                error.__class__.__name__,
            )
            return error_response(
                "JIRA session validation is unavailable.",
                code="JIRA_SESSION_UNAVAILABLE",
                response_status=502,
            )
        return Response(record.public_payload())

    def put(self, request):
        """Restore the authenticated owner's connection without a browser credential."""

        invalid = reject_query_credentials(request)
        if invalid:
            return invalid
        if request.data:
            return error_response("Restore takes no credentials.", code="INVALID_INPUT", response_status=400)
        try:
            record = restore_jira_session(request.user)
        except JiraSessionError as error:
            return jira_session_error_response(error)
        return Response(record.public_payload() if record else disconnected_payload())

    def delete(self, request):
        invalid = reject_query_credentials(request)
        if invalid:
            return invalid
        disconnect_jira_session(request.user)
        return Response(status=204)


def reject_query_credentials(request):
    if not has_legacy_jira_credential(request.query_params):
        return None
    return error_response(
        "Send JIRA credentials only in the canonical session POST body.",
        code="JIRA_SESSION_QUERY_FORBIDDEN",
        response_status=400,
    )


def disconnected_payload():
    return {"state": "disconnected", "user": None, "expires_at": None}
