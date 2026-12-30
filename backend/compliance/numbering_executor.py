"""Durable executor for Numarator-backed compliance document creation."""

import json
import re
from types import SimpleNamespace

from django.db import transaction
from rest_framework.exceptions import ValidationError

from integrations.connections.service import (
    ConnectionsError, credential_fingerprint, invalidate_credential, require_credential,
)
from integrations.numarator.client import (
    AllocationIdentity,
    NumaratorAuthenticationError,
    NumaratorClient,
    NumaratorConfigurationError,
    NumaratorConflictError,
    NumaratorNotSentError,
    NumaratorRejectedError,
    NumaratorTemporaryError,
    is_configured,
    project_format_codes,
)
from jobs.artifacts import temporary_output
from jobs.contracts import JobCancelled, JobExecutionFailure, JobExecutionResult, JobExecutionUncertain
from jobs.execution import cancellation_requested, current_execution_lease, lock_active_execution, update_progress
from orgs.access_policy import has_compliance_permission
from orgs.models import Panel, PanelAtaChapter

from .models import ComplianceDocument, CoverPage, CoverPageNumberAllocation
from .identity import identity_value
from .serializers import ComplianceDocumentSerializer
from .numbering import allocation_permission
from .numbering_formats import validate_format_context
from .status_catalog import lock_status_project

CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def execute_cover_page_number_allocation(job):
    """Allocate, bind, and consume one cover page number without duplicate writes."""

    allocation = _load_authorized_allocation(job)
    token = _bound_credential(job, allocation)
    try:
        client = NumaratorClient(token=token)
    except NumaratorConfigurationError as error:
        raise JobExecutionFailure("Numarator is not configured.", "NUMARATOR_NOT_CONFIGURED") from error
    try:
        remote = _resolve_number(job, allocation, client)
        allocation.refresh_from_db()
        if allocation.status not in {
            CoverPageNumberAllocation.Status.USE_PENDING,
            CoverPageNumberAllocation.Status.COMPLETED,
        }:
            update_progress(job.id, 55, "Saving the compliance document.")
            _bound_credential(job, allocation)
            _bind_document(job, allocation.id)
        allocation.refresh_from_db()
        _verify_local_binding(allocation)
        if remote.status == "active":
            update_progress(job.id, 80, "Confirming number usage.")
            _bound_credential(job, allocation)
            remote = client.mark_used(allocation.remote_id, expected=_allocation_identity(allocation))
        _complete_allocation(job, allocation.id, remote)
    except NumaratorTemporaryError as error:
        detail = str(error)
        if allocation.status == CoverPageNumberAllocation.Status.USE_PENDING:
            detail = f"The document is saved, but number usage was not confirmed. {detail}"
        _record_error(job, allocation.id, "NUMARATOR_TEMPORARY_FAILURE", detail)
        raise JobExecutionFailure(detail, "NUMARATOR_TEMPORARY_FAILURE", True) from error
    except NumaratorAuthenticationError as error:
        invalidate_credential(allocation.actor, "numarator", token, version=job.parameters["connection_version"])
        _record_error(job, allocation.id, "INTEGRATION_CONNECTION_REQUIRED", str(error))
        raise JobExecutionFailure(str(error), "INTEGRATION_CONNECTION_REQUIRED") from error
    except NumaratorRejectedError as error:
        _record_error(job, allocation.id, "NUMARATOR_REQUEST_REJECTED", str(error))
        raise JobExecutionFailure(str(error), "NUMARATOR_REQUEST_REJECTED") from error
    except NumaratorConflictError as error:
        _record_reconciliation(job, allocation.id, str(error))
        raise JobExecutionUncertain(
            f"{error} Confirm the Numarator allocation before continuing."
        ) from error
    finally:
        client.close()

    allocation.refresh_from_db()
    output_path = temporary_output(".json")
    output_path.write_text(
        json.dumps(
            {
                "allocation_id": str(allocation.id),
                "document_id": str(allocation.document_id),
                "cover_page_id": str(allocation.cover_page_id),
                "number": allocation.remote_number,
            },
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    return JobExecutionResult(
        output_path,
        "cover-page-number.json",
        "Cover page number created and assigned.",
        summary={
            "allocation_id": str(allocation.id),
            "document_id": str(allocation.document_id),
            "number": allocation.remote_number,
        },
    )


def _allocation_identity(allocation):
    reference = str(allocation.id)
    return AllocationIdentity(
        format_code=allocation.format_code, context_data=allocation.context_data,
        metadata={"source": "aw-center", "project": allocation.project.slug, "allocation_id": reference},
        external_reference=reference, remote_id=allocation.remote_id, number=allocation.remote_number,
    )


def _resolve_number(job, allocation, client):
    """An uncertain write can only be recovered by reading the original allocation."""
    expected = _allocation_identity(allocation)
    if (
        allocation.status == CoverPageNumberAllocation.Status.REQUESTED
        and allocation.remote_id is None and not allocation.remote_status
    ):
        remote = _generate_number(job, allocation, client, expected)
    else:
        update_progress(job.id, 15, "Checking the existing Numarator allocation.")
        remote = client.reconcile_allocation(expected)
        _bound_credential(job, allocation)
    if allocation.status in {CoverPageNumberAllocation.Status.USE_PENDING, CoverPageNumberAllocation.Status.COMPLETED}:
        if remote.status not in {"active", "used"}:
            raise NumaratorConflictError("Numarator did not confirm the existing number.")
    else:
        _record_remote_allocation(job, allocation.id, remote)
    return remote


def _generate_number(job, allocation, client, expected):
    try:
        contract = client.describe_format(allocation.format_code)
    except NumaratorConflictError as error:
        # Reading metadata cannot have allocated an external number.
        raise JobExecutionFailure(
            "Number format fields could not be loaded.", "NUMARATOR_FORMAT_UNAVAILABLE",
        ) from error
    validate_format_context(contract, allocation.context_data)
    update_progress(job.id, 15, "Requesting a cover page number.")
    _set_generation_pending(job, allocation.id, pending=True)
    try:
        return client.generate_number(
            format_code=expected.format_code, context_data=expected.context_data,
            metadata=expected.metadata, external_reference=expected.external_reference,
            idempotency_key=f"awc-cover-page:{allocation.id}",
        )
    except (NumaratorNotSentError, NumaratorRejectedError):
        _set_generation_pending(job, allocation.id, pending=False)
        raise
    except NumaratorTemporaryError as error:
        raise NumaratorConflictError("The number request may already have been processed.") from error


@transaction.atomic
def _set_generation_pending(job, allocation_id, *, pending):
    """Keep an uncertain dispatch discoverable even if the worker dies and its job later expires."""
    allocation = _lock(job, allocation_id)
    if pending:
        _bound_credential(job, allocation)
        if allocation.remote_id is not None or allocation.remote_status:
            raise NumaratorConflictError("This number request was already sent.")
    allocation.remote_status = "unknown" if pending else ""
    allocation.save(update_fields=["remote_status", "updated_at"])


def _verify_local_binding(allocation):
    if (
        not allocation.document_id or not allocation.cover_page_id
        or allocation.document.project_id != allocation.project_id
        or allocation.cover_page.project_id != allocation.project_id
        or allocation.document.cover_page_id != allocation.cover_page_id
        or allocation.cover_page.number != allocation.remote_number
    ):
        raise NumaratorConflictError("The number has no verified local document.")


def _load_authorized_allocation(job):
    try:
        allocation = CoverPageNumberAllocation.objects.select_related(
            "project", "actor", "current_job"
        ).get(pk=job.parameters.get("allocation_id"))
    except (CoverPageNumberAllocation.DoesNotExist, ValueError, TypeError) as error:
        raise JobExecutionFailure(
            "The cover page allocation input is invalid.", "NUMARATOR_ALLOCATION_INVALID"
        ) from error
    if allocation.current_job_id != job.id or allocation.actor_id != job.owner_id:
        raise JobExecutionFailure(
            "This cover page allocation attempt is stale.", "NUMARATOR_ALLOCATION_STALE"
        )
    if not _actor_can_number(allocation):
        raise JobExecutionFailure(
            "The requester can no longer number this document.", "PROJECT_ROLE_REQUIRED"
        )
    return allocation


def _actor_can_number(allocation):
    return (
        allocation.project.enabled
        and allocation.actor.is_active
        and has_compliance_permission(allocation.actor, allocation.project, "read")
        and has_compliance_permission(allocation.actor, allocation.project, "integrate")
        and has_compliance_permission(allocation.actor, allocation.project, allocation_permission(allocation))
    )


def _bound_credential(job, allocation):
    if cancellation_requested(job.id):
        raise JobCancelled()
    allocation.actor.refresh_from_db(fields=["is_active", "is_superuser"])
    if not _actor_can_number(allocation):
        raise JobExecutionFailure("The requester can no longer number this document.", "PROJECT_ROLE_REQUIRED")
    if (
        not is_configured(allocation.project.slug)
        or allocation.format_code not in project_format_codes(allocation.project.slug)
        or not allocation.credential_fingerprint.startswith("v2:")
    ):
        raise JobExecutionFailure(
            "The Numarator configuration or credential changed. Reconcile this allocation.",
            "NUMARATOR_CREDENTIAL_CHANGED",
        )
    try:
        token, version = require_credential(allocation.actor, "numarator", with_version=True)
        if credential_fingerprint(allocation.actor, "numarator", token) != allocation.credential_fingerprint:
            raise JobExecutionFailure(
                "Reconnect with the original Numarator key or reconcile this allocation.",
                "NUMARATOR_CREDENTIAL_CHANGED",
            )
        if job.parameters.get("connection_version") != version:
            raise JobExecutionFailure(
                "The Numarator connection changed. Resume this allocation to continue.",
                "NUMARATOR_CONNECTION_CHANGED",
            )
    except ConnectionsError as error:
        raise JobExecutionFailure(error.detail, error.code) from error
    return token


def _lock(job, allocation_id):
    lease = current_execution_lease(job.id)
    lock_active_execution(lease, allow_cancel_requested=True)
    # Nullable document/cover joins cannot be locked on PostgreSQL. Binding locks
    # those records explicitly; the allocation and active execution stay fenced here.
    allocation = CoverPageNumberAllocation.objects.select_for_update(of=("self",)).select_related(
        "project", "actor", "document", "cover_page"
    ).get(pk=allocation_id)
    if allocation.current_job_id != job.id or allocation.actor_id != job.owner_id:
        raise JobExecutionFailure(
            "This cover page allocation attempt is stale.", "NUMARATOR_ALLOCATION_STALE"
        )
    return allocation


@transaction.atomic
def _record_remote_allocation(job, allocation_id, generated):
    allocation = _lock(job, allocation_id)
    if generated.status != "active":
        raise NumaratorConflictError("Only an active, unused number can be assigned to a cover page.")
    if generated.format_code != allocation.format_code:
        raise NumaratorConflictError("Numarator returned a different format.")
    if (
        not generated.number
        or generated.number != generated.number.strip()
        or len(generated.number) > 32
        or CONTROL_CHARACTERS.search(generated.number)
    ):
        raise NumaratorConflictError("The generated number does not fit the cover page contract.")
    if allocation.remote_id is not None and (
        allocation.remote_id != generated.remote_id
        or allocation.remote_number != generated.number
    ):
        raise NumaratorConflictError("Numarator returned a different allocation.")
    allocation.remote_id = generated.remote_id
    allocation.remote_number = generated.number
    allocation.remote_status = generated.status
    allocation.remote_request_id = generated.request_id
    allocation.status = CoverPageNumberAllocation.Status.ALLOCATED
    allocation.error_code = ""
    allocation.error_detail = ""
    allocation.save()


@transaction.atomic
def _bind_document(job, allocation_id):
    allocation = _lock(job, allocation_id)
    if not _actor_can_number(allocation):
        raise JobExecutionFailure(
            "The requester can no longer number this document.", "PROJECT_ROLE_REQUIRED"
        )
    with lock_status_project(allocation.project):
        if allocation.document_id:
            return _bind_existing_document(allocation)
        return _bind_new_document(allocation)


def _bind_new_document(allocation):
    if CoverPage.objects.filter(
        project=allocation.project,
        number_key=identity_value(allocation.remote_number),
    ).exists():
        raise NumaratorConflictError("The generated number already exists in this project.")
    payload = _allocation_document_payload(allocation)
    payload["cover_page"] = {
        **payload.get("cover_page", {}),
        "number": allocation.remote_number,
    }
    serializer = ComplianceDocumentSerializer(
        data=payload,
        context={
            "project": allocation.project,
            "request": SimpleNamespace(user=allocation.actor),
        },
    )
    try:
        serializer.is_valid(raise_exception=True)
        document = serializer.save()
    except ValidationError as error:
        raise JobExecutionFailure(
            "The compliance document is no longer valid.",
            "COMPDOC_ALLOCATION_INPUT_INVALID",
        ) from error
    allocation.document = document
    allocation.cover_page = document.cover_page
    allocation.status = CoverPageNumberAllocation.Status.USE_PENDING
    allocation.save()
    return document


def _allocation_document_payload(allocation):
    payload = dict(allocation.document_snapshot)
    payload.pop("_creating_document", None)
    if "panel_assignments" not in payload and payload.get("panel") is not None:
        legacy_chapter = PanelAtaChapter.objects.filter(
            project=allocation.project, legacy_panel_id=payload["panel"],
        ).select_related("panel").first()
        panel = legacy_chapter.panel if legacy_chapter is not None else Panel.objects.filter(
            project=allocation.project, pk=payload["panel"],
        ).first()
        if panel is not None:
            payload.pop("panel")
            payload.pop("panel_name", None)
            payload.pop("ata", None)
            payload["panel_assignments"] = [{
                "panel": panel.pk, "name": panel.name,
                "ata_chapters": [legacy_chapter.ata] if legacy_chapter is not None else [],
            }]
    return payload


def _bind_existing_document(allocation):
    """Apply the versioned form and number to the original blank cover page."""

    document = ComplianceDocument.objects.select_for_update().get(
        pk=allocation.document_id,
        project=allocation.project,
    )
    if document.cover_page_id != allocation.cover_page_id:
        raise JobExecutionFailure(
            "The compliance document cover page changed while allocation ran.",
            "COMPDOC_ALLOCATION_STALE",
        )
    cover_page = CoverPage.objects.select_for_update().get(pk=allocation.cover_page_id)
    snapshot = allocation.document_snapshot
    if (
        document.version != snapshot.get("version")
        or cover_page.version != snapshot.get("cover_page", {}).get("version")
    ):
        raise NumaratorConflictError("The document changed while allocation ran.")
    if cover_page.compliance_documents.exclude(pk=document.pk).exists():
        raise JobExecutionFailure(
            "The unnumbered cover page is shared by more than one document.",
            "COMPDOC_COVER_PAGE_SHARED",
        )
    if cover_page.number:
        raise NumaratorConflictError("The cover page was numbered while allocation ran.")
    if CoverPage.objects.filter(
        project=allocation.project, number_key=identity_value(allocation.remote_number)
    ).exists():
        raise NumaratorConflictError("The generated number already exists in this project.")
    payload = _allocation_document_payload(allocation)
    cover_data = payload["cover_page"]
    payload["cover_page"] = {**cover_data, "number": allocation.remote_number}
    serializer = ComplianceDocumentSerializer(
        document,
        data=payload,
        partial=True,
        context={"project": allocation.project, "request": SimpleNamespace(user=allocation.actor)},
    )
    try:
        serializer.is_valid(raise_exception=True)
    except ValidationError as error:
        raise NumaratorConflictError("The document must be reviewed before assigning its number.") from error
    cover_page.number = allocation.remote_number
    cover_page.issue = cover_data.get("issue", cover_page.issue)
    cover_page.version += 1
    cover_page._history_user = allocation.actor
    cover_page.save(update_fields=["number", "issue", "version"])
    serializer.initial_data["change_reason"] = "Cover page number assigned"
    document = serializer.save(version=document.version + 1)
    allocation.status = CoverPageNumberAllocation.Status.USE_PENDING
    allocation.save(update_fields=["status", "updated_at"])
    return document


@transaction.atomic
def _complete_allocation(job, allocation_id, used):
    allocation = _lock(job, allocation_id)
    _verify_local_binding(allocation)
    if (
        used.remote_id != allocation.remote_id
        or used.number != allocation.remote_number
        or used.format_code != allocation.format_code
        or used.status != "used"
    ):
        raise NumaratorConflictError("Numarator did not confirm the expected number usage.")
    allocation.remote_status = "used"
    allocation.remote_request_id = used.request_id or allocation.remote_request_id
    allocation.status = CoverPageNumberAllocation.Status.COMPLETED
    allocation.error_code = ""
    allocation.error_detail = ""
    allocation.save()


@transaction.atomic
def _record_error(job, allocation_id, code, detail):
    allocation = _lock(job, allocation_id)
    allocation.error_code = code
    allocation.error_detail = str(detail)[:500]
    allocation.save(update_fields=["error_code", "error_detail", "updated_at"])


@transaction.atomic
def _record_reconciliation(job, allocation_id, detail):
    allocation = _lock(job, allocation_id)
    # USE_PENDING is the durable proof that binding committed. Never infer it from a matching number.
    if allocation.status != CoverPageNumberAllocation.Status.USE_PENDING:
        allocation.status = CoverPageNumberAllocation.Status.RECONCILIATION_REQUIRED
    allocation.error_code = "RECONCILIATION_REQUIRED"
    allocation.error_detail = str(detail)[:500]
    allocation.save(update_fields=["status", "error_code", "error_detail", "updated_at"])
