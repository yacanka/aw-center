"""Classify JIRA failures without exposing provider details."""

import json

from jira import JIRAError
from requests.exceptions import RequestException

from integrations.transport_errors import http_failure, transport_failure

JIRA_READ_ERRORS = (JIRAError, RequestException, json.JSONDecodeError)
_FIELD_LABELS = {
    "summary": "summary", "description": "description", "assignee": "assignee",
    "duedate": "due date", "priority": "priority", "project": "project",
    "issuetype": "issue type", "parent": "parent issue", "labels": "labels",
    "components": "components", "fixVersions": "fix versions",
}


def jira_status_code(error):
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    try:
        return int(status)
    except (TypeError, ValueError):
        return None


def jira_failure(error):
    """Only use typed failures and HTTP status, never upstream fields or messages."""
    if not isinstance(error, JIRAError):
        return transport_failure("JIRA", error)
    status = jira_status_code(error)
    if status == 401:
        return "JIRA rejected the current session.", "JIRA_SESSION_INVALID"
    if status == 403:
        return "JIRA denied access to the connected account.", "JIRA_ACCESS_DENIED"
    if status == 404:
        return "JIRA could not find the requested resource or it is hidden from this account.", "JIRA_RESOURCE_NOT_FOUND"
    return http_failure("JIRA", status)


def jira_read_failure(error, operation, fallback_code):
    """Retain the caller's operation, including when the provider gives no usable status."""
    message = f"AW Center could not {operation}."
    failure = jira_failure(error)
    if failure:
        detail, code = failure
        return f"{message} {detail}", code
    return message, fallback_code


def jira_write_detail(error, message):
    """Keep write-specific reconciliation instructions even when the cause is known."""
    if isinstance(error, JIRAError) and jira_status_code(error) in (400, 422):
        fields = _rejected_fields(error.response)
        if fields:
            return f"{message} Check the {', '.join(fields)} in JIRA."
        return f"{message} The request did not match JIRA's requirements."
    failure = jira_failure(error)
    return f"{failure[0]} {message}" if failure else message


def _rejected_fields(response):
    """Only expose known field labels, never arbitrary keys or provider values."""
    try:
        content = getattr(response, "content", None)
    except (RequestException, RuntimeError):
        return []
    if not isinstance(content, bytes) or len(content) > 64 * 1024:
        return []
    try:
        payload = json.loads(content)
    except (ValueError, RecursionError):
        return []
    errors = payload.get("errors") if isinstance(payload, dict) else None
    if not isinstance(errors, dict):
        return []
    return [label for key, label in _FIELD_LABELS.items() if key in errors]


def create_result_is_uncertain(error):
    """Return whether a failed create may already have reached JIRA."""

    if isinstance(error, JIRAError):
        status = jira_status_code(error)
        return status is None or status >= 500
    return True
