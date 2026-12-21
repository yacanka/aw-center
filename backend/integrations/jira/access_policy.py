"""JIRA ownership and project-role authorization policy."""

from django.db.models import Count, F, Q, Subquery
from rest_framework.exceptions import PermissionDenied

from orgs.access_policy import (
    authorized_project_ids, common_project_roles, enabled_for_module, has_role_for_all_projects,
)
from orgs.models import ProjectRoleAssignment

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


def resource_projects(resource):
    projects = list(resource.projects.all().order_by("pk"))
    if any(not project.enabled for project in projects):
        return []
    return projects


def resource_roles(user, resource) -> tuple[str, ...]:
    """Resolve all JIRA actions from the same subject and project membership check."""
    if not user or not user.is_authenticated or not is_subject(user, resource):
        return ()
    return common_project_roles(user, resource_projects(resource), JIRA_DOMAIN)


def has_resource_role(user, resource, minimum_role):
    return minimum_role in resource_roles(user, resource)


def require_resource_role(user, resource, minimum_role):
    if not has_resource_role(user, resource, minimum_role):
        raise PermissionDenied(
            detail={
                "detail": "You do not have the required JIRA project role.",
                "code": "DCC_PROJECT_ROLE_REQUIRED",
            }
        )


def require_projects_role(user, projects, minimum_role):
    if not has_role_for_all_projects(user, projects, JIRA_DOMAIN, minimum_role):
        raise PermissionDenied(
            detail={
                "detail": "You do not have the required JIRA project role.",
                "code": "DCC_PROJECT_ROLE_REQUIRED",
            }
        )


def project_records_for_user(user):
    """Return subject-bound records readable across every enabled project in SQL."""

    return readable_resources(user, JiraTrackedIssue.objects.prefetch_related("projects", "assigned_users"))


def readable_resources(user, queryset):
    """Restrict JIRA resources to subjects with current access to all projects."""

    if not user.is_superuser:
        queryset = queryset.filter(Q(owner=user) | Q(assigned_users=user))
    allowed_projects = authorized_project_ids(user, JIRA_DOMAIN, VIEWER)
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


from .workflow_models import JiraTrackedIssue  # noqa: E402
