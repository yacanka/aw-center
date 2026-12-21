"""Read project definitions on demand. Never populate a process-level slug list."""

from .types import ProjectDefinition

GOKBEY_DCC_CONTROLLER = "gokbey_dcc"


class UnknownProjectDefinitionError(LookupError):
    """Raised when a required project definition is absent."""


def _definition(project, *, private=False):
    from .configuration import domains, integration_values

    modules = domains(project)
    fields = integration_values(project)
    return ProjectDefinition(
        slug=project.slug, capabilities=modules, version=project.version,
        dcc_controller=fields["dcc_controller"] or None,
        **({key: fields[key] or None for key in (
            "jira_component", "dcc_label", "dcc_template_name", "mail_template_name",
        )} if private and "jira" in modules else {}),
    )


def _project(slug):
    from .configuration import catalog_queryset

    project = catalog_queryset().filter(slug=slug.strip().lower()).first()
    if project is None:
        raise UnknownProjectDefinitionError("Unknown project.")
    return project


def get_project_definition(slug):
    return _definition(_project(slug))


def get_project_definitions_by_capability(capability):
    from .configuration import catalog_queryset

    return tuple(_definition(project) for project in catalog_queryset().filter(
        module_links__domain=capability.strip().lower(),
    ))


def get_project_integration_definition(slug):
    return _definition(_project(slug), private=True)


def find_project_by_jira_component(jira_component):
    return find_projects_by_jira_components((jira_component,))[0]


def find_projects_by_jira_components(components):
    """Resolve all names together. The database enforces one owner per normalized name."""
    from .configuration import catalog_queryset, integration_values, normalize_component

    names = tuple(normalize_component(value) for value in components)
    projects = catalog_queryset().filter(
        component_names__normalized__in=set(names) - {""},
    ).distinct()
    index = {}
    for project in projects:
        definition = _definition(project, private=True)
        fields = integration_values(project)
        for value in [fields["jira_component"], *fields["aliases"]]:
            if value:
                index[normalize_component(value)] = definition
    return tuple(index.get(name) for name in names)
