"""Project-scoped status options and the fence shared by assignments and deletion."""
import re
from contextlib import contextmanager

from django.db import transaction
from django.db.models import Count, F
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.serializers import ChoiceField

from orgs.models import Project
from .models import ComplianceDocument, DocumentStatus
from .quality import fixed_stage


DEFAULT_STATUS_LABELS = {"to_be_issued": "In Design", "airworthiness_review": "Aw Review"}


def display_status_label(value, label):
    """Present renamed defaults while retaining persisted codes and catalog data."""
    legacy = {"to_be_issued": "to be issued", "airworthiness_review": "airworthiness review"}
    return DEFAULT_STATUS_LABELS.get(value, label) if label.casefold() == legacy.get(value) else label


class StatusConflict(APIException):
    status_code = 409
    default_code = "COMPLIANCE_STATUS_CONFLICT"
    default_detail = "This status is in use or already exists."


def normalize_status(value):
    """Use the legacy import spelling, without restricting project vocabulary."""
    if value is None or isinstance(value, str) and not value.strip():
        return "unknown", "Unknown"
    if not isinstance(value, str) or re.search(r"[\x00-\x1f\x7f]", value):
        raise ValidationError({"status": "Use a single-line status name."})
    label = re.sub(r"\s+", " ", value.strip())
    code = re.sub(r"\s+", "_", label.casefold().replace(".", ""))
    if not code or len(code) > 128 or len(label) > 128:
        raise ValidationError({"status": "Use a status name with at most 128 characters."})
    if code == "delayed":
        raise ValidationError({"status": "Delayed is calculated, not an assignable status."})
    return code, "Unknown" if code == "unknown" else label


@contextmanager
def lock_status_project(project):
    """UPDATE first also serializes SQLite, where FOR UPDATE is ineffective.

    Acquire before document locks, on every catalog/assignment write path.
    This is a no-op on project data and does not produce business history.
    """
    with transaction.atomic():
        Project.objects.filter(pk=project.pk).update(enabled=F("enabled"))
        yield


def ensure_status(project, value, label):
    return DocumentStatus.objects.get_or_create(
        project=project, value=value, defaults={"label": label},
    )[0]


def status_options(project):
    counts = dict(ComplianceDocument.objects.filter(project=project).values("status").annotate(
        total=Count("id")
    ).values_list("status", "total"))
    return [status_payload(item, counts.get(item.value, 0)) for item in
            DocumentStatus.objects.filter(project=project).order_by("label", "value")]


def status_payload(item, count=0):
    return {"id": str(item.pk), "value": item.value, "label": display_status_label(item.value, item.label),
            "publication_stage": fixed_stage(item.value) or item.publication_stage or "unknown",
            "stage_locked": fixed_stage(item.value) is not None,
            "usage_count": count, "can_delete": item.value != "unknown" and count == 0}


def update_publication_stage(project, status_id, data):
    """Only custom statuses are editable. Check the observed value under the catalog lock."""
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Expected an object."})
    field = ChoiceField(
        choices=("pre", "post", "unknown")
    )
    previous = field.run_validation(data.get("previous_stage"))
    requested = field.run_validation(data.get("publication_stage"))
    with lock_status_project(project):
        item = get_object_or_404(DocumentStatus, project=project, pk=status_id)
        if fixed_stage(item.value) is not None:
            raise ValidationError({"publication_stage": "This stage is fixed."})
        if (item.publication_stage or "unknown") != previous:
            raise StatusConflict("The publication stage changed. Reload and try again.")
        item.publication_stage = requested
        item.save(update_fields=["publication_stage"])
        count = ComplianceDocument.objects.filter(project=project, status=item.value).count()
        return status_payload(item, count)


def create_status(project, label):
    if not isinstance(label, str) or not label.strip():
        raise ValidationError({"label": "A status name is required."})
    value, label = normalize_status(label)
    with lock_status_project(project):
        if DocumentStatus.objects.filter(project=project, value=value).exists():
            raise StatusConflict("This project already has that status.")
        return DocumentStatus.objects.create(project=project, value=value, label=label)


def delete_status(project, status_id):
    with lock_status_project(project):
        item = get_object_or_404(DocumentStatus, project=project, pk=status_id)
        if item.value == "unknown" or ComplianceDocument.objects.filter(project=project, status=item.value).exists():
            raise StatusConflict("Default or currently used statuses cannot be deleted.")
        item.delete()
