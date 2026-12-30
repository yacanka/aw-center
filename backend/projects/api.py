"""Authenticated projections of the database catalog."""

from django.shortcuts import get_object_or_404
from django.utils.cache import patch_cache_control
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from orgs.access_policy import accessible_projects, authorized_project_ids, catalog_permissions, catalog_roles
from orgs.models import ROLE_PERMISSIONS, Project
from orgs.project_catalog import ROLE_FEATURE
from users.dashboard_role import is_dashboard_user

from .artwork import image_response
from .configuration import domains, field_states, issue_check_providers, selection
from .constants import ALLOWED_PROJECT_CAPABILITIES
from .tc_certificates import has_project_certificate


def _capability_filter(raw_value: str | None) -> str:
    value = (raw_value or "").strip().lower()
    if value and value not in ALLOWED_PROJECT_CAPABILITIES:
        raise ValidationError({"capability": "Use a documented project capability."})
    return value


def serialize_project(project, roles, capabilities, *, dashboard_only=False) -> dict:
    return {
        "slug": project.slug,
        "name": project.name,
        "selection": selection(project),
        "capabilities": list(capabilities),
        "roles": {
            domain: (
                roles.get((project.pk, domain))
                if feature in capabilities and (not dashboard_only or domain == "compliance")
                else None
            )
            for domain, feature in ROLE_FEATURE.items()
        },
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def project_image(request, slug):
    visible = accessible_projects(request.user).filter(
        pk__in=authorized_project_ids(request.user, "compliance", "viewer"),
    )
    return image_response(get_object_or_404(visible, slug=slug).artwork)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def project_catalog(request):
    """Return only enabled, installed and role-accessible projects."""

    capability = _capability_filter(request.query_params.get("capability"))
    dashboard_only = is_dashboard_user(request.user)
    dashboard_features = {"certification", "office", "doors", "docproof"}
    if dashboard_only and capability and capability not in dashboard_features:
        response = Response([])
        patch_cache_control(response, private=True, no_store=True)
        return response
    projects = accessible_projects(request.user)
    if dashboard_only:
        projects = projects.filter(pk__in=authorized_project_ids(request.user, "compliance", "viewer"))
    if capability:
        projects = projects.filter(module_links__domain=capability)
    projects = list(projects.select_related("group", "certificate", "configuration").prefetch_related("module_links"))
    roles = catalog_roles(request.user, projects)
    permissions = catalog_permissions(request.user, projects)
    payload = []
    for project in projects:
        modules = domains(project)
        if dashboard_only:
            modules = tuple(key for key in modules if key in dashboard_features)
        item = serialize_project(project, roles, modules, dashboard_only=dashboard_only)
        if capability in ROLE_FEATURE.values() and not any(
            item["roles"][key] for key, feature in ROLE_FEATURE.items() if feature == capability
        ):
            continue
        if not any(item["roles"].values()):
            continue
        role = item["roles"]["compliance"]
        if role and permissions.get(project.pk, set()) != set(ROLE_PERMISSIONS[role]):
            item["compliance_permissions"] = sorted(permissions.get(project.pk, ()))
        if role and "integrate" in permissions.get(project.pk, ()):
            providers = [
                provider for provider in issue_check_providers(project)
                if not dashboard_only or provider == "docproof"
            ]
            if providers:
                item["issue_check_providers"] = providers
        if role and has_project_certificate(project):
            item["has_tc_certificate"] = True
        payload.append(item)
    response = Response(payload)
    patch_cache_control(response, private=True, no_store=True)
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def project_overview(request):
    """Restrict private values and inactive projects to system administrators."""
    if is_dashboard_user(request.user):
        raise PermissionDenied()
    admin = request.user.is_superuser
    query = Project.objects.all() if admin else accessible_projects(request.user)
    projects = list(query.select_related("group", "configuration").prefetch_related("module_links", "component_names"))
    roles = catalog_roles(request.user, projects)
    items = []
    for project in projects:
        capabilities = domains(project)
        item = serialize_project(project, roles, capabilities)
        if admin or any(item["roles"].values()):
            fields = field_states(project, admin) if "jira" in capabilities else {}
            items.append({**item, "enabled": project.enabled, "configuration": fields})
    response = Response(items)
    patch_cache_control(response, private=True, no_store=True)
    return response
