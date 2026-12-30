"""Durable orchestration for Numarator-backed cover page creation."""

import hashlib
import json
from datetime import date

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied

from integrations.connections.service import ConnectionsError, credential_fingerprint, fence_credential
from integrations.numarator.client import (
    is_configured, project_format_code, project_format_codes,
)
from jobs.models import JobStatus
from jobs.serializers import JobSerializer
from jobs.services import create_job
from orgs.access_policy import require_compliance_permission
from orgs.models import Panel

from .reset_guard import reset_sensitive_write
from .models import CoverPageNumberAllocation
from .panel_assignments import document_panel_data, normalize_document_ata
from .serializers import ComplianceDocumentSerializer, validate_document_identity
from .services import VersionConflict


class NumaratorUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "NUMARATOR_NOT_CONFIGURED"
    default_detail = "Numarator is not configured for this project."


class AllocationConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "NUMARATOR_ALLOCATION_CONFLICT"
    default_detail = "This allocation request was already used with different input."


class NumaratorCredentialChanged(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "NUMARATOR_CREDENTIAL_CHANGED"
    default_detail = "Reconnect with the original Numarator key or reconcile this allocation."


def fence_numbering_connection(actor):
    """Serialize admission of numbering work with user disconnect on both databases."""
    try:
        credential, version = fence_credential(actor, "numarator", with_version=True)
        return credential_fingerprint(actor, "numarator", credential), version
    except ConnectionsError as error:
        exception = APIException(error.detail, code=error.code)
        exception.status_code = error.status
        raise exception from error


def _check_allocation_credential(allocation, fingerprint):
    if (
        allocation.status != CoverPageNumberAllocation.Status.COMPLETED
        and allocation.credential_fingerprint != fingerprint
    ):
        raise NumaratorCredentialChanged()


def allocation_permission(allocation):
    """Keep the original operation after a new document is bound and a worker resumes."""
    if allocation.document_snapshot.get("_creating_document", allocation.document_id is None):
        return "add"
    return "edit"


class CoverPageAllocationRequestSerializer(serializers.Serializer):
    client_operation_id = serializers.UUIDField()
    document = serializers.JSONField()
    document_id = serializers.UUIDField(required=False)
    format_code = serializers.CharField(max_length=100, required=False)
    context_data = serializers.JSONField(required=False)
    ata_chapter = serializers.CharField(max_length=128, required=False)

    def validate_context_data(self, value):
        if not isinstance(value, dict) or any(
            not isinstance(key, str) or not key or len(key) > 200
            or type(item) not in (str, int, float, bool)
            for key, item in value.items()
        ):
            raise serializers.ValidationError("Use named text, number or boolean values.")
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (ValueError, TypeError) as error:
            raise serializers.ValidationError("Use valid JSON values.") from error
        if len(encoded) > 8192:
            raise serializers.ValidationError("Format values cannot exceed 8 KiB.")
        return value

    def validate_document(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Use a document object.")
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > 32 * 1024:
            raise serializers.ValidationError("The document payload is too large.")
        cover_page = value.get("cover_page")
        if not isinstance(cover_page, dict):
            raise serializers.ValidationError({"cover_page": "Use a cover page object."})
        candidate = json.loads(encoded)
        candidate["cover_page"] = {**cover_page, "number": ""}
        document_serializer = ComplianceDocumentSerializer(
            data=candidate,
            context={**self.context, "numbering_draft": True},
        )
        document_serializer.is_valid(raise_exception=True)
        snapshot = _json_snapshot(document_serializer.validated_data)
        if "version" in value:
            snapshot["version"] = serializers.IntegerField(min_value=1).run_validation(
                value["version"]
            )
        return snapshot

    def validate(self, attrs):
        project = self.context["project"]
        if not is_configured(project.slug):
            raise NumaratorUnavailable()
        format_code = attrs.get("format_code", project_format_code(project.slug))
        if format_code not in project_format_codes(project.slug):
            raise serializers.ValidationError(
                {"format_code": "Select an allowed cover page format for this project."}
            )
        attrs["format_code"] = format_code
        attrs["request_document"] = self.initial_data["document"]
        document_id = attrs.get("document_id")
        document = None
        if document_id is not None:
            document = project.compliance_documents.select_related("cover_page").filter(pk=document_id).first()
            if document is None:
                raise serializers.ValidationError({"document_id": "Document not found."})
            attrs["existing_document"] = document
        # A successful replay must survive the original document becoming numbered.
        if CoverPageNumberAllocation.objects.filter(
            project=project,
            actor=self.context["request"].user,
            client_operation_id=attrs["client_operation_id"],
        ).exists():
            return attrs
        validate_document_identity(project, attrs["document"], document)
        if document is None:
            return attrs
        if document.cover_page.number:
            raise serializers.ValidationError(
                {"document_id": "The document already has a cover page number."}
            )
        if document.cover_page.compliance_documents.exclude(pk=document.pk).exists():
            raise serializers.ValidationError(
                {"document_id": "The unnumbered cover page is shared by multiple documents."}
            )
        snapshot = attrs["document"]
        if snapshot.get("version", document.version) != document.version:
            raise VersionConflict()
        if snapshot["cover_page"].get("version", document.cover_page.version) != document.cover_page.version:
            raise VersionConflict("The cover page changed after you opened it.")
        return attrs


@reset_sensitive_write
@transaction.atomic
def create_allocation(
    *,
    project,
    actor,
    client_operation_id,
    document,
    request_document=None,
    document_id=None,
    existing_document=None,
    format_code=None,
    context_data=None,
    ata_chapter=None,
    request_id="",
):
    """Persist one idempotent allocation intent and ensure it has a durable job."""

    require_compliance_permission(actor, project, "integrate")
    require_compliance_permission(actor, project, "edit" if existing_document is not None else "add")
    if not is_configured(project.slug):
        raise NumaratorUnavailable()
    fingerprint, connection_version = fence_numbering_connection(actor)
    format_code = format_code or project_format_code(project.slug)
    if format_code not in project_format_codes(project.slug):
        raise serializers.ValidationError({"format_code": "Select an allowed format."})
    # Legacy callers omitted context entirely; explicit input follows the format contract.
    context_data = {"project": project.slug} if context_data is None else dict(context_data)
    canonical_request = {
        # The editable request stays the same even when a catalog entry is
        # created or its first chapter changes. Freeze the resolved form below.
        "document": document if request_document is None else request_document,
        "document_id": str(existing_document.pk) if existing_document else None,
        "format_code": format_code,
        "context_data": context_data,
    }
    if ata_chapter is not None:
        ata_chapter = normalize_document_ata(ata_chapter)
        canonical_request["ata_chapter"] = ata_chapter
    request_hash = _request_fingerprint(canonical_request)
    try:
        with transaction.atomic():
            snapshot = {**document, "_creating_document": existing_document is None}
            if existing_document is not None:
                # The target may have been deleted after serializer validation.
                if not project.compliance_documents.select_for_update().filter(pk=existing_document.pk).exists():
                    raise VersionConflict("The document no longer exists.")
                snapshot.setdefault("version", existing_document.version)
                snapshot["cover_page"] = dict(snapshot["cover_page"])
                snapshot["cover_page"].setdefault("version", existing_document.cover_page.version)
            allocation = CoverPageNumberAllocation.objects.create(
                project=project,
                actor=actor,
                client_operation_id=client_operation_id,
                request_hash=request_hash,
                document_snapshot=snapshot,
                format_code=format_code,
                context_data=_document_numbering_context(
                    context_data, snapshot, project, existing_document, ata_chapter=ata_chapter,
                ),
                credential_fingerprint=fingerprint,
                document=existing_document,
                cover_page=existing_document.cover_page if existing_document else None,
            )
    except IntegrityError:
        allocation = CoverPageNumberAllocation.objects.filter(
            project=project,
            actor=actor,
            client_operation_id=client_operation_id,
        ).first()
        if allocation is None:
            raise AllocationConflict()
        if allocation.request_hash != request_hash:
            can_replay_legacy = (
                request_document is not None and "panel_assignments" not in request_document and ata_chapter is None
            )
            if not can_replay_legacy or allocation.request_hash != _legacy_document_fingerprint(
                canonical_request, document, request_document,
            ):
                raise AllocationConflict()
    _check_allocation_credential(allocation, fingerprint)
    ensure_allocation_job(allocation, connection_version=connection_version, request_id=request_id)
    allocation.refresh_from_db()
    return allocation


def _request_fingerprint(value):
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()


def _legacy_document_fingerprint(request, snapshot, submitted):
    """Accept already-frozen scalar-panel requests after upgrading the catalog."""
    document = {
        key: value for key, value in snapshot.items()
        if key not in ("panel_assignments", "unassigned_ata_chapters")
    }
    if "panel" in submitted or submitted.get("panel_name"):
        panel = submitted.get("panel") or None
        document["panel"] = int(panel) if panel is not None else None
        if panel is None and submitted.get("panel_name"):
            document["panel_name"] = submitted["panel_name"].strip()
    return _request_fingerprint({**request, "document": document})


def _document_numbering_context(values, snapshot, project, existing_document, *, ata_chapter=None):
    """Resolve reserved format keys at enqueue time so retries keep their values."""
    context = dict(values)
    if "ata" in context:
        if "panel_assignments" in snapshot:
            assignments = snapshot["panel_assignments"]
        elif "panel" in snapshot:
            legacy = Panel.objects.filter(project=project, pk=snapshot["panel"]).values_list("ata", flat=True).first()
            assignments = [{"ata_chapters": [legacy] if legacy else []}]
        else:
            assignments = document_panel_data(existing_document)["panel_assignments"]
        chapters = {code for assignment in assignments for code in assignment["ata_chapters"]}
        if ata_chapter is not None and ata_chapter not in chapters:
            raise serializers.ValidationError({"ata_chapter": "Select an ATA chapter assigned to this document."})
        if len(chapters) > 1 and ata_chapter is None:
            raise serializers.ValidationError({"ata_chapter": "Select an ATA chapter for this number."})
        context["ata"] = (ata_chapter or next(iter(chapters), "")).replace("-", "")
    if "moc" in context:
        context["moc"] = snapshot.get(
            "moc", existing_document.moc if existing_document else None,
        ) or ""
    for key in ("ata", "moc"):
        if key in context and not context[key]:
            del context[key]
    return context


@reset_sensitive_write
def resume_allocation(*, allocation, actor, expected_version, request_id=""):
    """Queue another attempt for a failed allocation without changing remote identity."""

    with transaction.atomic():
        if allocation.actor_id != actor.pk:
            raise PermissionDenied("Only the requester can resume this Numarator allocation.")
        fingerprint, connection_version = fence_numbering_connection(actor)
        locked = CoverPageNumberAllocation.objects.select_for_update().get(pk=allocation.pk)
        require_compliance_permission(actor, locked.project, "integrate")
        require_compliance_permission(actor, locked.project, allocation_permission(locked))
        if locked.version != expected_version:
            raise VersionConflict("The allocation changed after you opened it.")
        if locked.status == CoverPageNumberAllocation.Status.COMPLETED:
            return locked
        _check_allocation_credential(locked, fingerprint)
        if locked.current_job_id and locked.current_job.status in {
            JobStatus.QUEUED,
            JobStatus.RUNNING,
            JobStatus.CANCEL_REQUESTED,
        }:
            return locked
        # Lease loss can fence the worker after the remote commit but before its first local save.
        if (
            locked.status == CoverPageNumberAllocation.Status.REQUESTED
            and locked.current_job_id and locked.current_job.status == JobStatus.RECONCILIATION_REQUIRED
        ):
            locked.status = CoverPageNumberAllocation.Status.RECONCILIATION_REQUIRED
        locked.version += 1
        locked.current_job = None
        locked.error_code = ""
        locked.error_detail = ""
        locked.save(
            update_fields=["version", "current_job", "status", "error_code", "error_detail", "updated_at"]
        )
        ensure_allocation_job(locked, connection_version=connection_version, request_id=request_id)
    locked.refresh_from_db()
    return locked


@reset_sensitive_write
def ensure_allocation_job(allocation, *, connection_version, request_id=""):
    """Create the allocation's current durable job if one is not already linked."""

    with transaction.atomic():
        locked = CoverPageNumberAllocation.objects.select_for_update().get(pk=allocation.pk)
        if (
            locked.current_job_id
            or locked.status == CoverPageNumberAllocation.Status.COMPLETED
        ):
            return locked.current_job
        payload = json.dumps(
            {"schema_version": 1, "allocation_id": str(locked.id)},
            separators=(",", ":"),
        ).encode("utf-8")
        job, _created = create_job(
            owner=locked.actor,
            kind="compliance.allocate_cover_page_number",
            title=f"Create cover page number · {locked.project.slug}"[:160],
            parameters={"allocation_id": str(locked.id), "connection_version": connection_version},
            uploaded_file=ContentFile(payload, name="cover-page-number.json"),
            idempotency_key=f"numarator:{locked.id}:v{locked.version}",
            request_id=request_id,
            reconcile_on_lease_loss=True,
        )
        locked.current_job = job
        locked.save(update_fields=["current_job", "updated_at"])
        return job


def allocation_payload(allocation, request=None):
    """Serialize safe allocation state with its current job and created document."""

    document = None
    if allocation.document_id:
        document = ComplianceDocumentSerializer(
            allocation.document,
            context={"request": request, "project": allocation.project},
        ).data
    return {
        "id": str(allocation.id),
        "can_resume": bool(request and request.user.pk == allocation.actor_id),
        "version": allocation.version,
        "status": allocation.status,
        "number": allocation.remote_number,
        "format_code": allocation.format_code,
        "context_data": allocation.context_data,
        "error_code": allocation.error_code,
        "error_detail": allocation.error_detail,
        "job": JobSerializer(allocation.current_job).data if allocation.current_job_id else None,
        "document": document,
        "created_at": allocation.created_at,
        "updated_at": allocation.updated_at,
    }


def _json_snapshot(validated_data):
    snapshot = {}
    for field, value in validated_data.items():
        if field == "panel":
            snapshot[field] = value.pk if value is not None else None
            if value is not None and value.pk is None:
                snapshot["panel_name"] = value.name
        elif field == "cover_page":
            snapshot[field] = {
                **({"issue": value["issue"]} if "issue" in value else {}),
                **({"version": value["version"]} if "version" in value else {}),
            }
        elif hasattr(value, "pk"):
            snapshot[field] = value.pk
        elif isinstance(value, date):
            snapshot[field] = value.isoformat()
        else:
            snapshot[field] = value
    return snapshot
