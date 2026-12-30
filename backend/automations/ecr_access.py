"""Owner and project-role policy for ECR workflows."""

from django.db.models import Count, Q, Subquery
from rest_framework.exceptions import PermissionDenied

from orgs.access_policy import authorized_project_ids, common_project_roles, has_role_for_all_projects
from orgs.models import ProjectRoleAssignment

JIRA_DOMAIN = ProjectRoleAssignment.Domain.JIRA
VIEWER = ProjectRoleAssignment.Role.VIEWER
OPERATOR = ProjectRoleAssignment.Role.OPERATOR
PUBLISHER = ProjectRoleAssignment.Role.PUBLISHER


def ecr_roles(user, workflow, *, grants=None) -> tuple[str, ...]:
    """Only list serialization supplies page grants. Transitions reread projects and roles."""
    if not user or not user.is_authenticated:
        return ()
    if not user.is_superuser and workflow.owner_id != user.pk:
        return ()
    projects = list(workflow.projects.all() if grants is not None else workflow.projects.order_by("slug"))
    if len(projects) != 1 or not projects[0].enabled:
        return ()
    return common_project_roles(user, projects, JIRA_DOMAIN, grants=grants)


def has_ecr_role(user, workflow, minimum_role) -> bool:
    return minimum_role in ecr_roles(user, workflow)


def require_ecr_preview_role(user) -> None:
    """Authorize parsing one's own upload before any project has been selected."""

    if not authorized_project_ids(user, JIRA_DOMAIN, OPERATOR).exists():
        raise PermissionDenied(
            detail={
                "detail": "An enabled project with the JIRA operator role is required.",
                "code": "DCC_PROJECT_ROLE_REQUIRED",
            }
        )


def require_ecr_role(user, workflow, minimum_role) -> None:
    """Reject an ECR transition without disclosing project internals."""

    if not has_ecr_role(user, workflow, minimum_role):
        raise PermissionDenied(
            detail={
                "detail": "You do not have the required JIRA project role.",
                "code": "DCC_PROJECT_ROLE_REQUIRED",
            }
        )


def require_ecr_projects_role(user, projects, minimum_role) -> None:
    """Authorize creation against one selected project."""

    if len(projects) != 1 or not has_role_for_all_projects(user, projects, JIRA_DOMAIN, minimum_role):
        raise PermissionDenied(
            detail={
                "detail": "You do not have the required JIRA project role.",
                "code": "DCC_PROJECT_ROLE_REQUIRED",
            }
        )


def readable_ecr_workflows(user, queryset):
    """Return owned workflows with one readable project in SQL."""

    owned = queryset.filter(owner=user)
    allowed_projects = authorized_project_ids(user, JIRA_DOMAIN, VIEWER)
    return (
        owned.annotate(
            ecr_project_count=Count("projects", distinct=True),
            ecr_allowed_project_count=Count(
                "projects",
                filter=Q(projects__in=Subquery(allowed_projects)),
                distinct=True,
            ),
        )
        .filter(
            ecr_project_count=1,
            ecr_allowed_project_count=1,
        )
    )
