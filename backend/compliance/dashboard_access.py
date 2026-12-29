"""Project authorization for integrations reachable from Certification Dashboard."""

from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from orgs.access_policy import authorized_compliance_project_ids, authorized_project_ids
from orgs.models import Project, ProjectRoleAssignment
from projects.configuration import issue_check_providers

from .models import ComplianceDocument, DoorsImportMapping


DASHBOARD_DOORS_MODULE_KEY = "dashboard_doors_module"


def dashboard_projects(user, minimum_role):
    """Scope integration access to enabled projects supporting Compliance Documents."""

    compliance = ProjectRoleAssignment.Domain.COMPLIANCE
    return Project.objects.filter(
        pk__in=authorized_project_ids(user, compliance, minimum_role),
    )


def integration_projects(user, *, writing=False):
    """A scoped write can target new documents, existing documents or both."""
    projects = Project.objects.filter(
        pk__in=authorized_compliance_project_ids(user, "integrate"),
    )
    if writing:
        projects = projects.filter(pk__in=authorized_compliance_project_ids(user, "read")).filter(
            Q(pk__in=authorized_compliance_project_ids(user, "add"))
            | Q(pk__in=authorized_compliance_project_ids(user, "edit"))
        )
    return projects


def require_write_integration(user, project):
    if not integration_projects(user, writing=True).filter(pk=project.pk).exists():
        raise PermissionDenied({
            "detail": "This operation requires integration and document write access.",
            "code": "PROJECT_ROLE_REQUIRED",
        })


def dashboard_doors_modules(user):
    """Only previously mapped project modules may use the shared DOORS worker."""

    return DoorsImportMapping.objects.filter(
        project__in=integration_projects(user, writing=True),
    )


def dashboard_can_search_document(user, raw_number, document_number, project_slug=None, *, provider):
    """Scope manual document and cover checks to projects with integration access."""

    if not document_number or len(document_number) > 64:
        return False
    projects = integration_projects(user)
    if project_slug is not None:
        projects = projects.filter(slug=project_slug)
        project = projects.select_related("configuration").first()
        if project is None or provider not in issue_check_providers(project):
            return False
    return ComplianceDocument.objects.filter(project__in=projects).filter(
        Q(document_no__iexact=raw_number) | Q(document_no__iexact=document_number)
        | Q(document_no__istartswith=f"{document_number}/")
        | Q(cover_page__number__iexact=raw_number) | Q(cover_page__number__iexact=document_number)
        | Q(cover_page__number__istartswith=f"{document_number}/")
    ).exists()
