"""Single decision point for project-scoped domain authorization."""

from collections.abc import Iterable

from django.db.models import Q, Value
from rest_framework.exceptions import PermissionDenied

from .project_catalog import ROLE_FEATURE
from .models import COMPLIANCE_PERMISSIONS, Project, ProjectRoleAssignment, ResponsibleAssignment


ROLE_ORDER = {
    ProjectRoleAssignment.Domain.COMPLIANCE: ("viewer", "editor", "manager"),
    ProjectRoleAssignment.Domain.ORGANIZATION: ("viewer", "manager"),
    ProjectRoleAssignment.Domain.JIRA: ("viewer", "operator", "publisher"),
}


def enabled_for_module(domain):
    """Map a role domain to its feature without widening the role itself."""
    return Project.objects.filter(enabled=True, module_links__domain=ROLE_FEATURE.get(domain, domain))


def project_has_features(project, *features):
    """Read current feature state even when a worker holds a stale project instance."""
    scope = Project.objects.filter(pk=project.pk, enabled=True)
    for feature in set(features):
        scope = scope.filter(module_links__domain=feature)
    return scope.exists()


def require_project_features(project, *features):
    if not project_has_features(project, *features):
        raise PermissionDenied(detail={
            "detail": "This feature is disabled for the project.",
            "code": "PROJECT_FEATURE_DISABLED",
        })


def _enabled_grant():
    condition = Q()
    for domain, feature in ROLE_FEATURE.items():
        condition |= Q(domain=domain, project__module_links__domain=feature)
    return condition


def _active(user):
    return bool(user and user.is_authenticated and user.is_active)


def _automatic(user):
    return ResponsibleAssignment.objects.filter(
        person__user=user, project__enabled=True, project__module_links__domain="certification",
    ).order_by()


def authorized_compliance_project_ids(user, permission):
    """Return a lazy scope for a single operation, including derived read access."""
    projects = enabled_for_module("compliance").order_by()
    if not _active(user) or permission not in COMPLIANCE_PERMISSIONS:
        return projects.none().values_list("pk", flat=True)
    if not user.is_superuser:
        grants = ProjectRoleAssignment.objects.filter(
            Q(user=user) | Q(group__user=user), domain="compliance", **{f"can_{permission}": True},
        ).order_by()
        permitted = Q(pk__in=grants.values("project_id"))
        if permission == "read":
            permitted |= Q(pk__in=_automatic(user).values("project_id"))
        projects = projects.filter(permitted)
    return projects.values_list("pk", flat=True)


def has_compliance_permission(user, project, permission):
    return authorized_compliance_project_ids(user, permission).filter(pk=project.pk).exists()


def require_compliance_permission(user, project, permission):
    if not has_compliance_permission(user, project, permission):
        raise PermissionDenied(detail={
            "detail": "You do not have the required project permission.",
            "code": "PROJECT_ROLE_REQUIRED",
        })


def catalog_permissions(user, projects):
    """Combine direct, inherited and automatic permissions in bounded queries."""
    if not _active(user):
        return {}
    ids = [p.pk for p in projects if p.enabled]
    if user.is_superuser:
        enabled = enabled_for_module("compliance").filter(pk__in=ids)
        return {pk: set(COMPLIANCE_PERMISSIONS) for pk in enabled.values_list("pk", flat=True)}
    result = {}
    for grant in ProjectRoleAssignment.objects.filter(
        Q(user=user) | Q(group__user=user), project_id__in=ids, domain="compliance",
        project__module_links__domain="certification",
    ).order_by():
        result.setdefault(grant.project_id, set()).update(grant.permissions)
    for pk in _automatic(user).filter(project_id__in=ids).values_list("project_id", flat=True).distinct():
        result.setdefault(pk, set()).add("read")
    return result


def role_rank(domain: str, role: str | None) -> int:
    """Return a comparable rank, or -1 for an absent/invalid role."""

    try:
        return ROLE_ORDER[domain].index(role)
    except (KeyError, ValueError):
        return -1


def effective_role(user, project: Project, domain: str) -> str | None:
    """Resolve the strongest direct or group role for a project domain."""

    if not _active(user):
        return None
    if domain not in ROLE_ORDER or not enabled_for_module(domain).filter(pk=project.pk).exists():
        return None
    if user.is_superuser:
        return ROLE_ORDER[domain][-1]

    assignments = ProjectRoleAssignment.objects.filter(
        project=project,
        domain=domain,
    ).filter(Q(user=user) | Q(group__user=user))
    if domain == "compliance":
        return catalog_roles(user, [project]).get((project.pk, domain))
    roles = assignments.values_list("role", flat=True).distinct()
    return max(roles, key=lambda item: role_rank(domain, item), default=None)


def catalog_roles(user, projects):
    """Resolve direct and group grants for all catalog rows in one query."""

    roles = {}
    if not _active(user):
        return roles
    if user.is_superuser:
        from .models import ProjectCapability
        modules = ProjectCapability.objects.filter(project__in=projects, project__enabled=True)
        return {
            (pk, domain): ROLE_ORDER[domain][-1]
            for pk, feature in modules.values_list("project_id", "domain")
            for domain, required in ROLE_FEATURE.items() if required == feature
        }
    grants = ProjectRoleAssignment.objects.filter(
        _enabled_grant(), project__in=projects, project__enabled=True,
    ).filter(
        Q(user=user) | Q(group__user=user)
    ).exclude(domain="compliance", can_read=False).order_by().values_list("project_id", "domain", "role")
    automatic = _automatic(user).filter(project__in=projects).values_list(
        "project_id", Value("compliance"), Value("viewer"),
    )
    for project_id, domain, role in grants.union(automatic, all=True):
        key = (project_id, domain)
        if role_rank(domain, role) > role_rank(domain, roles.get(key)):
            roles[key] = role
    return roles


def has_project_role(user, project: Project, domain: str, minimum_role: str) -> bool:
    """Return whether a user meets the minimum role in one project/domain."""

    required = role_rank(domain, minimum_role)
    return required >= 0 and role_rank(domain, effective_role(user, project, domain)) >= required


def common_project_roles(user, projects: Iterable[Project], domain: str, *, grants=None) -> tuple[str, ...]:
    """Return the roles satisfied on every project, using one request-local grant snapshot."""
    projects = list(projects)
    if not projects or not user or not user.is_authenticated or domain not in ROLE_ORDER:
        return ()
    if grants is None:
        grants = catalog_roles(user, projects)
    # A missing grant has rank -1, so no role survives the intersection.
    lowest = min(role_rank(domain, grants.get((project.pk, domain))) for project in projects)
    return ROLE_ORDER[domain][:lowest + 1]


def has_role_for_all_projects(
    user,
    projects: Iterable[Project],
    domain: str,
    minimum_role: str,
) -> bool:
    """Require a role on every associated project to prevent cross-project leaks."""

    return minimum_role in common_project_roles(user, projects, domain)


def authorized_project_ids(user, domain: str, minimum_role: str):
    """Return enabled project IDs for which ``user`` meets one domain role."""

    if domain == "compliance" and minimum_role == "viewer":
        return authorized_compliance_project_ids(user, "read")
    enabled_projects = enabled_for_module(domain)
    if not _active(user):
        return enabled_projects.none().values_list("pk", flat=True)
    minimum_rank = role_rank(domain, minimum_role)
    if minimum_rank < 0:
        return enabled_projects.none().values_list("pk", flat=True)
    if user.is_superuser:
        return enabled_projects.values_list("pk", flat=True)

    accepted_roles = ROLE_ORDER[domain][minimum_rank:]
    return (
        ProjectRoleAssignment.objects.filter(
            project__enabled=True, project__module_links__domain=ROLE_FEATURE[domain],
            domain=domain,
            role__in=accepted_roles,
        )
        .filter(Q(user=user) | Q(group__user=user))
        .values_list("project_id", flat=True)
        .distinct()
    )


def require_project_role(user, project: Project, domain: str, minimum_role: str) -> None:
    """Raise the shared permission error when a project role is insufficient."""

    if not has_project_role(user, project, domain, minimum_role):
        raise PermissionDenied(
            detail={
                "detail": "You do not have the required project role.",
                "code": "PROJECT_ROLE_REQUIRED",
            }
        )


def accessible_projects(user):
    """Return enabled projects for which the user has any effective domain role."""

    projects = Project.objects.filter(enabled=True)
    if not _active(user):
        return projects.none()
    if user.is_superuser:
        return projects
    grants = ProjectRoleAssignment.objects.filter(
        Q(user=user) | Q(group__user=user), _enabled_grant(),
    ).exclude(domain="compliance", can_read=False)
    return projects.filter(
        Q(pk__in=grants.values("project_id")) | Q(pk__in=_automatic(user).values("project_id")),
    )
