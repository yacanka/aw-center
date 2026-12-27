"""Classify exceptions left unhandled by an endpoint without exposing diagnostics."""

import errno
import sqlite3

from django.core.exceptions import RequestDataTooBig, TooManyFieldsSent, TooManyFilesSent
from django.db import DatabaseError, IntegrityError, OperationalError
from django.db.models.deletion import ProtectedError, RestrictedError


_ACTIONS = {
    "compliance-import-preview": "Compliance import preview",
    "compliance-import-confirm": "Compliance import",
    "compliance-doors-import-preview": "DOORS import preview",
    "compliance-doors-import-confirm": "DOORS import",
    "compliance-dashboard": "Certification Dashboard",
    "compliance-dashboard-executable": "Certification Dashboard download",
    "get_excel_columns": "Reading the Excel column headers",
    "cover_page_job_create": "Cover page creation",
    "job_download": "Job result download",
    "change-password": "Password change",
    "password-reset": "Password reset request",
    "password-reset-confirm": "Password reset",
    "preferences": "User preferences",
}


def _action(request):
    # Use only server-defined URL names. Paths, query strings and view arguments can
    # contain private identifiers, file names or reset capabilities.
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", None)
    method = getattr(request, "method", "")
    if name == "session":
        return {"POST": "Sign-in", "DELETE": "Sign-out"}.get(method, "Session check")
    if name == "compare":
        return {"api/tools/excel/compare/": "Excel comparison",
                "api/tools/word/compare/": "Word comparison"}.get(getattr(match, "route", None), "File comparison")
    if name in _ACTIONS:
        return _ACTIONS[name]
    if name:
        words = name.replace("_", " ").replace("-", " ").split()
        acronyms = {"jira", "pdf", "ddf", "ecr", "doors", "dcc"}
        title = " ".join(word.upper() if word in acronyms else word for word in words)
        return title[:1].upper() + title[1:]
    return {"GET": "Loading data", "DELETE": "Deleting the selected item",
            "PUT": "Saving changes", "PATCH": "Saving changes", "POST": "Submitting the request"}.get(method)


_FAILURES = (
    (RequestDataTooBig, 413, "UPLOAD_TOO_LARGE", "The submitted data exceeds the server size limit."),
    (TooManyFilesSent, 400, "TOO_MANY_FILES", "The upload contains more files than AW Center accepts at once."),
    (TooManyFieldsSent, 400, "TOO_MANY_FIELDS", "The submission contains more form fields than AW Center accepts at once."),
    ((ProtectedError, RestrictedError), 409, "RECORD_IN_USE", "Other records still depend on the item selected for deletion."),
    (IntegrityError, 409, "DATA_CONFLICT", "The change conflicts with a stored value or a related record."),
    (DatabaseError, 500, "DATABASE_OPERATION_FAILED", "AW Center could not complete the database operation."),
    (TimeoutError, 504, "OPERATION_TIMEOUT", "The operation exceeded its time limit before the result was confirmed."),
    (ConnectionError, 502, "DEPENDENCY_CONNECTION_FAILED", "AW Center lost or could not establish a required connection."),
    (FileNotFoundError, 500, "SERVER_FILE_MISSING", "A file required on the server could not be found."),
    (PermissionError, 500, "SERVER_ACCESS_DENIED", "AW Center lacks permission to access a required server resource."),
    (MemoryError, 500, "SERVER_MEMORY_LIMIT", "The server ran out of memory while processing this request."),
)


def _failure(exception):
    if isinstance(exception, OperationalError):
        code = getattr(exception.__cause__, "sqlite_errorcode", None)
        if isinstance(code, int) and code & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return 503, "CONTENT_STORAGE_BUSY", "The database is busy with another operation."
    if isinstance(exception, OSError) and exception.errno == errno.ENOSPC:
        return 507, "SERVER_STORAGE_FULL", "The server has no space left to store the result."
    for classes, status_code, code, detail in _FAILURES:
        if isinstance(exception, classes):
            return status_code, code, detail
    return 500, "INTERNAL_ERROR", "AW Center stopped processing the request before it could confirm the result."


def describe_failure(exception, request):
    """Return HTTP status, stable code and an operation-specific public message."""

    status_code, code, detail = _failure(exception)
    action = _action(request)
    return status_code, code, f"{action} — {detail}" if action else detail
