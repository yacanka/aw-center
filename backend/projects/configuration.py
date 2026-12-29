"""Typed projections of the live project catalog."""

from rest_framework.exceptions import APIException

from orgs.models import CatalogSettings, Project, ProjectConfiguration
from orgs.project_catalog import ARTWORK_KEY


class ProjectConfigurationError(APIException):
    status_code = 503
    default_code = "PROJECT_CONFIGURATION_UNAVAILABLE"
    default_detail = "Project configuration is unavailable or invalid."


def normalize_component(value):
    return value.strip().casefold().replace("\u0307", "")


def numarator_project_formats():
    return dict(ProjectConfiguration.objects.filter(project__enabled=True).exclude(
        numarator_formats=[]
    ).values_list("project__slug", "numarator_formats"))


def dashboard_shares():
    return tuple(shared_settings().dashboard_shares)


def shared_settings():
    return CatalogSettings.objects.filter(pk=1).first() or CatalogSettings(pk=1)


def cover_rule():
    settings = shared_settings()
    rule = {name: getattr(settings, name) for name in ("match_text", "match_label", "default_label")}
    if not all(rule.values()):
        raise ProjectConfigurationError()
    return rule


def catalog_queryset():
    return Project.objects.select_related("configuration", "group", "certificate").prefetch_related(
        "module_links", "component_names",
    )


def domains(project):
    active = {link.domain for link in project.module_links.all()}
    return tuple(key for key in ("jira", "compliance", "organization") if key in active)


def selection(project):
    group = project.group
    result = {
        "order": project.order, "label": project.label or project.name,
        "group": {"key": group.key, "label": group.label} if group else None,
    }
    if ARTWORK_KEY.fullmatch(project.artwork):
        result["artwork"] = project.artwork
    return result


PROJECT_FIELDS = ("jira_component", "aliases", "dcc_label", "dcc_template_name", "mail_template_name")
CONFIGURATION_FIELDS = (
    "dcc_controller", "dcc_label", "dcc_template_name", "mail_template_name", "numarator_formats",
    "doors_module_path", "issue_check_providers",
)


def doors_defaults(project):
    config = getattr(project, "configuration", None)
    return {"default_module_path": config.doors_module_path} if config and config.doors_module_path else {}


def issue_check_providers(project):
    config = getattr(project, "configuration", None)
    return config.issue_check_providers if config else []


def integration_values(project):
    config = getattr(project, "configuration", None) or ProjectConfiguration()
    values = {name: getattr(config, name) for name in CONFIGURATION_FIELDS}
    components = list(project.component_names.all())
    values["jira_component"] = next((item.name for item in components if item.position == 0), "")
    values["aliases"] = [item.name for item in components if item.position]
    return values


def field_states(project, admin):
    fields = integration_values(project)
    return {
        key: {"status": "configured" if fields[key] else "missing",
              **({"value": fields[key]} if admin and fields[key] else {})}
        for key in PROJECT_FIELDS
    }
