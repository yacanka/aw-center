"""Project and target authorization for Compliance-to-DOORS jobs."""

from datetime import timedelta

from orgs.access_policy import authorized_project_ids, has_project_role, project_has_features
from orgs.models import DoorsExportTarget, Project, ProjectRoleAssignment
from projects.configuration import doors_path_allowed
from users.dashboard_role import is_dashboard_user


PREVIEW_KIND = "compliance.preview_doors_export"
APPLY_KIND = "compliance.apply_doors_export"
DOORS_EXPORT_KINDS = (PREVIEW_KIND, APPLY_KIND)
EXPORT_PERMISSION = "compliance.export_to_doors"
PREVIEW_VALIDITY = timedelta(minutes=20)


def has_doors_export_permission(actor):
    return actor.is_authenticated and actor.is_active and not is_dashboard_user(actor) and actor.has_perm(
        EXPORT_PERMISSION
    )


def can_export_to_doors(actor, project):
    return has_doors_export_permission(actor) and project_has_features(project, "doors") and has_project_role(
        actor, project, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.VIEWER,
    )


def doors_export_project_slugs(actor):
    ids = authorized_project_ids(
        actor, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.VIEWER,
    )
    return Project.objects.filter(pk__in=ids, module_links__domain="doors").values("slug")


def approved_databases(project, path):
    """Find exact folder ancestors and reject destinations shared by different projects."""
    if not doors_path_allowed(project, path):
        return ()
    folders = [path[:index] for index, char in enumerate(path) if index and char == "/"]
    scopes = DoorsExportTarget.objects.filter(folder_path__in=folders).values_list(
        "database_id", "project_id", "folder_path",
    )
    allowed = set()
    other_projects = set()
    for database_id, project_id, folder_path in scopes:
        if folder_path not in folders:  # Keep path identity independent of database collation.
            continue
        if project_id == project.pk:
            allowed.add(database_id)
        else:
            other_projects.add(database_id)
    return tuple(sorted(allowed - other_projects))
