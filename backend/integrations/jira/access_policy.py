"""JIRA application access, resource ownership and enabled project scope."""

from django.db.models import Count, Q, Subquery
from rest_framework.exceptions import PermissionDenied

from jobs.contracts import JobExecutionFailure
from orgs.access_policy import enabled_for_module
from orgs.models import ProjectRoleAssignment

from .issue_draft_models import JiraIssueDraft
from .permissions import DCC, DOCUMENTS, MINUTES, PUBLISH_MINUTES, WATCHER, can_use, require_application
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


def jira_projects(*, office=False):
    projects = enabled_for_module(JIRA_DOMAIN)
    return projects.filter(module_links__domain="office") if office else projects


def enabled_scope(projects, *, office=False):
    """A tool grant never enables a disabled project or a missing JIRA module."""
    ids = {project.pk for project in projects}
    return len(ids) == 1 and jira_projects(office=office).filter(pk__in=ids).exists()


def resource_application(model):
    return {JiraTrackedIssue: WATCHER, JiraIssueDraft: MINUTES}[model]


def resource_roles(user, resource) -> tuple[str, ...]:
    """Both owner/assignment and application access are required for a record."""
    application = resource_application(type(resource))
    if not can_use(user, application) or not is_subject(user, resource):
        return ()
    if not enabled_scope(resource.projects.all(), office=application == MINUTES):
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
    if not enabled_scope(projects, office=application in {MINUTES, DCC, DOCUMENTS}):
        raise PermissionDenied({
            "detail": "Select exactly one enabled JIRA project.",
            "code": "DCC_PROJECT_REQUIRED",
        })


def project_records_for_user(user):
    """Return subject-bound records readable for a single enabled project in SQL."""

    return readable_resources(user, JiraTrackedIssue.objects.prefetch_related("projects", "assigned_users"))


def readable_resources(user, queryset):
    """Restrict JIRA resources to subjects with access to the single attached project."""

    if not can_use(user, resource_application(queryset.model)):
        return queryset.none()
    if not user.is_superuser:
        queryset = queryset.filter(Q(owner=user) | Q(assigned_users=user))
    allowed_projects = jira_projects(office=queryset.model == JiraIssueDraft).values("pk")
    return queryset.annotate(
        dcc_project_count=Count("projects", distinct=True),
        dcc_allowed_project_count=Count(
            "projects",
            filter=Q(projects__in=Subquery(allowed_projects)),
            distinct=True,
        ),
    ).filter(
        dcc_project_count=1,
        dcc_allowed_project_count=1,
    )


def enabled_projects_by_ids(project_ids):
    if not isinstance(project_ids, (list, tuple)) or len(project_ids) != 1 or type(project_ids[0]) is not int:
        raise PermissionDenied({"detail": "A single project is required.", "code": "DCC_PROJECT_REQUIRED"})
    projects = list(jira_projects().filter(pk=project_ids[0]))
    if not projects:
        raise PermissionDenied(
            detail={
                "detail": "Select exactly one enabled project.",
                "code": "DCC_PROJECT_REQUIRED",
            }
        )
    return projects


def require_job_access(job, permission):
    """Check the single-project job scope before reading a private artifact."""
    if not can_use(job.owner, permission):
        raise JobExecutionFailure("JIRA application access is no longer available.", "JIRA_APPLICATION_REQUIRED")
    try:
        projects = enabled_projects_by_ids(job.parameters.get("project_ids"))
        require_project_scope(job.owner, projects, permission)
    except PermissionDenied as error:
        raise JobExecutionFailure(
            "The project no longer allows this operation.", "PROJECT_FEATURE_DISABLED",
        ) from error
    return projects[0]
