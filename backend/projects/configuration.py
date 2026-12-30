"""Typed projections of the live project catalog."""

from rest_framework.exceptions import APIException

from orgs.models import CatalogSettings, Project, ProjectConfiguration
from orgs.project_catalog import ARTWORK_KEY, PROJECT_FEATURES

from .constants import ISSUE_CHECK_PROVIDERS


class ProjectConfigurationError(APIException):
    status_code = 503
    default_code = "PROJECT_CONFIGURATION_UNAVAILABLE"
    default_detail = "Project configuration is unavailable or invalid."


def normalize_component(value):
    return value.strip().casefold().replace("\u0307", "")


def numarator_project_formats():
    return dict(ProjectConfiguration.objects.filter(
        project__enabled=True, project__module_links__domain="numarator",
    ).exclude(numarator_formats=[]).values_list("project__slug", "numarator_formats"))


def shared_settings():
    return CatalogSettings.objects.filter(pk=1).first() or CatalogSettings(pk=1)


def cover_rule():
    settings = shared_settings()
    rule = {name: getattr(settings, name) for name in ("match_text", "match_label", "default_label")}
    if not all(rule.values()):
        raise ProjectConfigurationError()
    return rule


def catalog_queryset():
    return Project.objects.select_related("configuration", "group", "certificate", "cover_template").prefetch_related(
        "module_links", "component_names",
    )


def domains(project):
    active = {link.domain for link in project.module_links.all()}
    return tuple(key for key in PROJECT_FEATURES if key in active)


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
    "doors_module_path", "doors_module_path_editable",
)


def doors_defaults(project):
    config = getattr(project, "configuration", None)
    if not config or not config.doors_module_path:
        return {}
    defaults = {"default_module_path": config.doors_module_path}
    if not config.doors_module_path_editable:
        defaults["module_path_editable"] = False
    return defaults


def doors_path_allowed(project, path):
    """A locked default restricts Compliance transfers, including previously queued jobs."""
    config = getattr(project, "configuration", None)
    return not config or not config.doors_module_path or config.doors_module_path_editable or path == config.doors_module_path


def issue_check_providers(project):
    features = domains(project)
    if not project.enabled or "certification" not in features:
        return []
    return [key for key in ISSUE_CHECK_PROVIDERS if key in features]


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
