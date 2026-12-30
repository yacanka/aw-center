"""Enabled compliance projects and live project-role authorization for reports."""

from rest_framework.exceptions import PermissionDenied, ValidationError

from orgs.access_policy import authorized_project_ids, enabled_for_module
from orgs.models import Project, ProjectRoleAssignment


def reporting_projects():
    """Resolve technical capabilities to business-owned names and enabled state."""
    return enabled_for_module(ProjectRoleAssignment.Domain.COMPLIANCE)


def visible_projects(user):
    return Project.objects.filter(pk__in=authorized_project_ids(
        user, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.VIEWER,
    ))


def project_options(user):
    return [{"slug": item.slug, "display_name": item.name} for item in visible_projects(user)]


def authorized_project(user, slugs):
    """Validate both live requests and immutable snapshot metadata before reading data."""
    if not isinstance(slugs, list) or len(slugs) != 1 or not isinstance(slugs[0], str) or "," in slugs[0]:
        raise ValidationError({"project_slugs": "Choose exactly one project."})
    project = reporting_projects().filter(slug=slugs[0]).first()
    if project is None:
        raise ValidationError({"project_slugs": "Unknown or disabled reporting project."})
    if not visible_projects(user).filter(pk=project.pk).exists():
        raise PermissionDenied("Project view permission is required for the selected project.")
    return project
