"""JIRA application access, resource ownership and enabled project scope."""

from django.db.models import Count, F, Q, Subquery
from rest_framework.exceptions import PermissionDenied

from orgs.access_policy import enabled_for_module
from orgs.models import ProjectRoleAssignment

from .issue_draft_models import JiraIssueDraft
from .permissions import MINUTES, PUBLISH_MINUTES, WATCHER, can_use, require_application
from .workflow_models import JiraTrackedIssue

JIRA_DOMAIN = ProjectRoleAssignment.Domain.JIRA
VIEWER = ProjectRoleAssignment.Role.VIEWER
OPERATOR = ProjectRoleAssignment.Role.OPERATOR
PUBLISHER = ProjectRoleAssignment.Role.PUBLISHER


def is_subject(user, resource):
    """Return whether a user owns or is explicitly assigned to a resource."""

    if user.is_superuser:
        return True
    if resource.owner_id == user.pk:
        return True
    return resource.assigned_users.filter(pk=user.pk).exists()


def enabled_scope(projects):
    """A tool grant never enables a disabled project or a missing JIRA module."""
    ids = {project.pk for project in projects}
    return bool(ids) and enabled_for_module(JIRA_DOMAIN).filter(pk__in=ids).count() == len(ids)


def resource_application(model):
    return {JiraTrackedIssue: WATCHER, JiraIssueDraft: MINUTES}[model]


def resource_roles(user, resource) -> tuple[str, ...]:
    """Both owner/assignment and application access are required for a record."""
    application = resource_application(type(resource))
    if not can_use(user, application) or not is_subject(user, resource):
        return ()
    if not enabled_scope(resource.projects.all()):
        return ()
    if application == MINUTES and can_use(user, PUBLISH_MINUTES):
        return (VIEWER, OPERATOR, PUBLISHER)
    return (VIEWER, OPERATOR)


def require_resource_role(user, resource, minimum_role):
    if minimum_role not in resource_roles(user, resource):
        raise PermissionDenied({
            "detail": "You do not have access to this JIRA action.",
            "code": "JIRA_APPLICATION_REQUIRED",
        })


def require_project_scope(user, projects, application):
    require_application(user, application)
    if not enabled_scope(projects):
        raise PermissionDenied({
            "detail": "Select enabled JIRA projects.",
            "code": "DCC_PROJECT_REQUIRED",
        })


def project_records_for_user(user):
    """Return subject-bound records readable across every enabled project in SQL."""

    return readable_resources(user, JiraTrackedIssue.objects.prefetch_related("projects", "assigned_users"))


def readable_resources(user, queryset):
    """Restrict JIRA resources to subjects with current access to all projects."""

    if not can_use(user, resource_application(queryset.model)):
        return queryset.none()
    if not user.is_superuser:
        queryset = queryset.filter(Q(owner=user) | Q(assigned_users=user))
    allowed_projects = enabled_for_module(JIRA_DOMAIN).values("pk")
    return queryset.annotate(
        dcc_project_count=Count("projects", distinct=True),
        dcc_allowed_project_count=Count(
            "projects",
            filter=Q(projects__in=Subquery(allowed_projects)),
            distinct=True,
        ),
    ).filter(
        dcc_project_count__gt=0,
        dcc_project_count=F("dcc_allowed_project_count"),
    )


def enabled_projects_by_ids(project_ids):
    identifiers = {str(value) for value in project_ids}
    projects = list(enabled_for_module(JIRA_DOMAIN).filter(pk__in=identifiers).order_by("pk"))
    if not identifiers or {str(project.pk) for project in projects} != identifiers:
        raise PermissionDenied(
            detail={
                "detail": "Select at least one enabled project.",
                "code": "DCC_PROJECT_REQUIRED",
            }
        )
    return projects
