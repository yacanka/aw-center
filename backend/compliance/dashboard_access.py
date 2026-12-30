"""Project authorization for integrations reachable from Certification Dashboard."""

from django.db.models import F, Q, Value
from django.db.models.functions import Concat, StrIndex, Substr, Trim
from rest_framework.exceptions import APIException, PermissionDenied

from orgs.access_policy import authorized_compliance_project_ids, authorized_project_ids
from orgs.models import Project, ProjectRoleAssignment

from .identity import identity_value
from .models import ComplianceDocument, DoorsImportMapping, RevisionCheck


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


def doors_import_projects(user):
    return integration_projects(user, writing=True).filter(module_links__domain="doors")


def dashboard_doors_modules(user):
    """Only previously mapped project modules may use the shared DOORS worker."""

    return DoorsImportMapping.objects.filter(
        project__in=doors_import_projects(user),
    )


class AmbiguousCompany(APIException):
    status_code = 409
    default_code = "AMBIGUOUS_COMPANY"
    default_detail = "This document number belongs to multiple companies in the project."


def require_unique_document_company(project_id, provider, number):
    """Check the whole authorized project, including documents the caller does not follow.

    Covers have their own project identity. Only technical documents contribute a
    company, with a blank company kept distinct from any known company.
    """
    documents = ComplianceDocument.objects.filter(project_id=project_id).order_by()
    key = identity_value(number)
    if provider == RevisionCheck.Provider.DOCPROOF:
        key = key.partition("/")[0].strip()
        documents = documents.filter(document_no_key__startswith=key).alias(
            separator=StrIndex(Concat("document_no_key", Value("/")), Value("/")),
        ).alias(prefix=Trim(Substr("document_no_key", 1, F("separator") - 1))).filter(prefix=key)
    else:
        documents = documents.filter(document_no_key=key)
    if len(documents.values_list("company_key", flat=True).distinct()[:2]) > 1:
        raise AmbiguousCompany()


def dashboard_can_search_document(user, raw_number, document_number, project_slug, *, provider):
    """Scope manual document and cover checks to projects with integration access."""

    if not project_slug or not document_number or len(document_number) > 64:
        return False
    projects = integration_projects(user).filter(slug=project_slug, module_links__domain=provider)
    project_id = ComplianceDocument.objects.filter(project__in=projects).filter(
        Q(document_no__iexact=raw_number) | Q(document_no__iexact=document_number)
        | Q(document_no__istartswith=f"{document_number}/")
        | Q(cover_page__number__iexact=raw_number) | Q(cover_page__number__iexact=document_number)
        | Q(cover_page__number__istartswith=f"{document_number}/")
    ).order_by().values_list("project_id", flat=True).first()
    if project_id is None:
        return False
    require_unique_document_company(project_id, provider, document_number)
    return True
