"""Transaction-bound commands for compliance-document mutations."""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from .models import ComplianceDocument, DocumentStatus, WorkflowEvent
from .panel_assignments import document_panel_data
from .status_catalog import lock_status_project


class VersionConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "VERSION_CONFLICT"
    default_detail = "This compliance document changed after you opened it."


def _lock_document(project, document_id):
    return get_object_or_404(
        ComplianceDocument.objects.select_for_update(),
        project=project,
        pk=document_id,
    )


def _require_version(document, expected_version):
    if document.version != expected_version:
        raise VersionConflict()


def update_document(*, project, document_id, expected_version, serializer):
    # Shared cover revisions touch sibling documents: serialize before taking
    # the first document lock, as imports and document creation already do.
    with lock_status_project(project):
        document = _lock_document(project, document_id)
        _require_version(document, expected_version)
        if not _serializer_changes_document(document, serializer.validated_data):
            return document
        serializer.instance = document
        return serializer.save(version=document.version + 1)


def _serializer_changes_document(document, values):
    panel_state = document_panel_data(document) if "panel_assignments" in values else {}
    for field, value in values.items():
        if field in panel_state:
            if panel_state[field] != value:
                return True
            continue
        if field == "cover_page":
            if (
                document.cover_page.number != str(value.get("number", "")).strip()
                or (
                    "issue" in value
                    and (document.cover_page.issue or "") != (value.get("issue") or "")
                )
            ):
                return True
            continue
        if hasattr(value, "pk"):
            if value.pk is None or getattr(document, f"{field}_id") != value.pk:
                return True
        elif getattr(document, field) != value:
            return True
    return False


def transition_document(**kwargs):
    with lock_status_project(kwargs["project"]):
        return _transition_document(**kwargs)


def _transition_document(
    *,
    project,
    document_id,
    expected_version,
    new_status,
    effective_date,
    reason,
    user,
    source=WorkflowEvent.Source.MANUAL,
):
    document = _lock_document(project, document_id)
    _require_version(document, expected_version)
    if not DocumentStatus.objects.filter(project=project, value=new_status).exists():
        raise ValidationError({"status": "Select a supported workflow status."})
    if new_status == document.status:
        raise ValidationError({"status": "Select a status different from the current status."})

    latest_event = WorkflowEvent.objects.filter(document=document).order_by("-sequence").first()
    sequence = (latest_event.sequence if latest_event else 0) + 1
    if latest_event and effective_date < latest_event.effective_date:
        raise ValidationError(
            {"effective_date": "The effective date cannot precede the latest transition."}
        )
    event = WorkflowEvent.objects.create(
        document=document,
        sequence=sequence,
        previous_status=document.status,
        status=new_status,
        effective_date=effective_date,
        reason=reason,
        source=source,
        actor=user,
        actor_username=user.get_username(),
    )

    document.status = new_status
    document.version += 1
    document._history_user = user
    document._change_reason = reason[:100]
    document.save(
        update_fields=[
            "status",
            "version",
            "updated_at",
        ]
    )
    return document, event
