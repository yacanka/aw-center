"""Authenticated project catalog joined from business and technical sources."""

from django.utils.cache import patch_cache_control
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.private_configuration import private_path_allowed
from orgs.access_policy import accessible_projects, authorized_project_ids, catalog_roles
from orgs.models import Project, ProjectRoleAssignment
from orgs.project_catalog import PROJECT_SELECTION
from users.dashboard_role import is_dashboard_user

from .configuration import inspect_project_fields, load_tc_certificate_configuration
from .constants import ALLOWED_PROJECT_CAPABILITIES
from .registry import PROJECT_DEFINITIONS, get_project_definitions_by_capability
from .tc_certificates import has_tc_certificate


def _capability_filter(raw_value: str | None) -> str:
    value = (raw_value or "").strip().lower()
    if value and value not in ALLOWED_PROJECT_CAPABILITIES:
        raise ValidationError({"capability": "Use a documented project capability."})
    return value


def serialize_project(project, roles, capabilities) -> dict:
    return {
        "slug": project.slug,
        "name": project.name,
        "selection": PROJECT_SELECTION[project.slug],
        "capabilities": list(capabilities),
        "roles": {
            domain: (
                roles.get((project.pk, domain))
                if domain in capabilities
                else None
            )
            for domain in (
                ProjectRoleAssignment.Domain.COMPLIANCE,
                ProjectRoleAssignment.Domain.ORGANIZATION,
                ProjectRoleAssignment.Domain.JIRA,
            )
        },
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def project_catalog(request):
    """Return only enabled, installed and role-accessible projects."""

    capability = _capability_filter(request.query_params.get("capability"))
    dashboard_only = is_dashboard_user(request.user)
    if dashboard_only and capability and capability != ProjectRoleAssignment.Domain.COMPLIANCE:
        return Response([])
    projects = accessible_projects(request.user).filter(
        slug__in=PROJECT_SELECTION
    ).order_by("name", "slug")
    if dashboard_only:
        capability = ProjectRoleAssignment.Domain.COMPLIANCE
        projects = projects.filter(pk__in=authorized_project_ids(
            request.user, capability, ProjectRoleAssignment.Role.VIEWER,
        ))
    payload = []
    roles = catalog_roles(request.user, list(projects))
    certificates = load_tc_certificate_configuration() if any(domain == "compliance" for _, domain in roles) else {}
    for project in projects:
        definition = PROJECT_DEFINITIONS[project.slug]
        if capability and capability not in definition.capabilities:
            continue
        capabilities = (capability,) if dashboard_only else definition.capabilities
        item = serialize_project(project, roles, capabilities)
        if item["roles"]["compliance"] and has_tc_certificate(
            certificates.get(project.slug), path_allowed=private_path_allowed,
        ):
            item["has_tc_certificate"] = True
        payload.append(item)
    response = Response(payload)
    patch_cache_control(response, private=True, no_store=True)
    return response


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def project_overview(request):
    """Project inventory with an explicit reload of the private file on POST."""
    if is_dashboard_user(request.user):
        raise PermissionDenied()
    admin = request.user.is_superuser
    projects = Project.objects.all() if admin else accessible_projects(request.user)
    projects = projects.filter(slug__in=PROJECT_SELECTION).order_by("name", "slug")
    items = []
    roles = catalog_roles(request.user, list(projects))
    for project in projects:
        capabilities = PROJECT_DEFINITIONS[project.slug].capabilities
        item = serialize_project(project, roles, capabilities)
        if admin or any(item["roles"].values()):
            items.append({**item, "enabled": project.enabled})
    fields = {}
    configuration_error = None
    refresh = request.method == "POST"
    if refresh or any("jira" in item["capabilities"] for item in items):
        fields, configuration_error = inspect_project_fields(
            [project.slug for project in get_project_definitions_by_capability("jira")],
            include_values=admin,
            refresh=refresh,
        )
    for item in items:
        item["configuration"] = fields.get(item["slug"], {})
        if admin and configuration_error and "jira" in item["capabilities"]:
            item["configuration_error"] = configuration_error
    response = Response(items)
    patch_cache_control(response, private=True, no_store=True)
    return response
