"""Project-scoped permanent deletion with retained audit and numbering evidence."""

from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import APIException, NotFound, PermissionDenied

from orgs.access_policy import require_project_role
from orgs.models import ProjectRoleAssignment

from .models import (
    ComplianceDocument,
    CoverPageNumberAllocation,
    DocumentPurgeAudit,
)
from .services import VersionConflict
from .status_catalog import lock_status_project


class DocumentPurgeError(APIException):
    status_code = 409
    default_code = "COMPDOC_DELETE_CONFLICT"
    default_detail = "The compliance document is referenced by protected evidence."


def purge_document(*, project, document_id, expected_version, operator, reason):
    """Serialize deletion with edits, imports and transitions, including on SQLite."""
    if not operator.is_active:
        raise PermissionDenied()
    if expected_version < 1:
        raise DocumentPurgeError("Expected version must be positive.")
    reason = str(reason or "").strip()
    if not 3 <= len(reason) <= 255:
        raise DocumentPurgeError("Reason must contain between 3 and 255 characters.")

    with lock_status_project(project):
        require_project_role(
            operator, project, ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.MANAGER,
        )
        try:
            document = ComplianceDocument.objects.select_for_update().get(
                pk=document_id, project=project,
            )
        except ComplianceDocument.DoesNotExist as error:
            raise NotFound() from error
        if document.version != expected_version:
            raise VersionConflict()
        return _delete_document(document, operator, reason)


def _delete_document(document, operator, reason):
    document_id = document.pk
    project_id = document.project_id
    document_version = document.version
    document._history_user = operator
    document._change_reason = reason[:100]

    # An unfinished worker would treat a detached allocation as a new document.
    # Do not wait for its allocation lock while holding the project lock.
    allocations = CoverPageNumberAllocation.objects.filter(document=document)
    completed = CoverPageNumberAllocation.Status.COMPLETED
    if allocations.exclude(status=completed).exists():
        raise DocumentPurgeError(
            "Finish or reconcile the cover page number allocation before deleting this document.",
            code="COMPDOC_ALLOCATION_OPEN",
        )
    allocations.filter(status=completed).update(document=None)
    try:
        document.delete()
    except ProtectedError as error:
        raise DocumentPurgeError() from error

    return DocumentPurgeAudit.objects.create(
        document_id=document_id,
        project_id=project_id,
        document_version=document_version,
        purged_by=operator,
        purged_by_username=operator.get_username(),
        reason=reason,
    )
