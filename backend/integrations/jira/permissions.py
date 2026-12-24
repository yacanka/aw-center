"""Application permissions shared by HTTP views and background operations."""

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

WATCHER = "integrations.use_jira_watcher"
SUBTASKS = "integrations.use_jira_subtasks"
MINUTES = "integrations.use_jira_minutes"
PUBLISH_MINUTES = "integrations.publish_jira_minutes"
DCC = "integrations.use_jira_dcc"
DOCUMENTS = "integrations.use_jira_documents"


def can_use(user, permission):
    return bool(user and user.is_authenticated and user.is_active and user.has_perm(permission))


def require_application(user, permission):
    if not can_use(user, permission):
        raise PermissionDenied({
            "detail": "You do not have access to this JIRA application.",
            "code": "JIRA_APPLICATION_REQUIRED",
        })


def application_access(*permissions):
    """Require one of the listed tools before reading input or contacting JIRA."""
    class ApplicationAccess(BasePermission):
        message = "You do not have access to this JIRA application."
        code = "JIRA_APPLICATION_REQUIRED"

        def has_permission(self, request, view):
            return any(can_use(request.user, permission) for permission in permissions)

    return ApplicationAccess


def require_job_access(job, permission):
    """Check queued work against the owner's current grants before reading input."""
    from jobs.contracts import JobExecutionFailure

    if not can_use(job.owner, permission):
        raise JobExecutionFailure("JIRA application access is no longer available.", "JIRA_APPLICATION_REQUIRED")
