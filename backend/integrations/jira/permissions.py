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
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if permission == DOCUMENTS and not (user.is_staff or user.is_superuser):
        return False
    return user.has_perm(permission)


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
