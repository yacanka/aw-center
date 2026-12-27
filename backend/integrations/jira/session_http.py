"""HTTP policy shared by JIRA workflows using the owner's server-side session."""

from functools import wraps

from awcenter.api_errors import error_response

from .failures import jira_read_failure
from .sessions import JiraSessionError, has_legacy_jira_credential


def reject_jira_credentials(view):
    """Run inside DRF authentication, before any workflow validation or side effects."""

    @wraps(view)
    def guarded(request, *args, **kwargs):
        if has_legacy_jira_credential((request.data, request.query_params)):
            return error_response(
                "Connect JIRA through the integrations session endpoint.",
                code="JIRA_SESSION_CANONICAL_REQUIRED",
                response_status=400,
            )
        return view(request, *args, **kwargs)

    return guarded


def jira_session_error_response(error: JiraSessionError):
    return error_response(error.detail, code=error.code, response_status=error.response_status)


def jira_read_error_response(error, operation, fallback_code):
    detail, code = jira_read_failure(error, operation, fallback_code)
    return error_response(detail, code, response_status=502)
