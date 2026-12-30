"""Durable, worker-backed HTTP adapters for IBM Rational DOORS operations."""

import json
from collections.abc import Mapping

from django.core.files.base import ContentFile
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from automations.catalog import JSON_OPERATION_POLICY
from awcenter.api_errors import error_response
from compliance.dashboard_access import DASHBOARD_DOORS_MODULE_KEY, dashboard_doors_modules, doors_import_projects
from jobs.api import job_creation_response
from jobs.services import create_job
from projects.configuration import doors_path_allowed
from users.dashboard_role import is_dashboard_user

from .serializers import (
    BaselineComparisonSerializer,
    ModuleSerializer,
    ModuleExportSerializer,
    ObjectCreateSerializer,
    ObjectDetailSerializer,
    ObjectListSerializer,
    ObjectSearchSerializer,
    ObjectUpdateSerializer,
    RequirementLinkSerializer,
)
from .services import integration_status


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def status_view(request):
    """Expose only the fail-closed local worker capability state."""

    status = doors_worker_status()
    return Response(status)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_module_quality_job(request):
    """Queue a read-only, explainable ATA chapter/panel consistency check."""
    return enqueue_job(
        request, ModuleSerializer, "doors.check_module_quality",
        "DOORS Agent: ATA chapter / panel quality check",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_module_check_job(request):
    """Queue one module accessibility check for the Windows DOORS worker."""

    return enqueue_read_job(
        request,
        ModuleSerializer,
        "check_module",
        "Check DOORS module",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_module_attributes_job(request):
    """Queue attribute-name discovery without reading object values."""
    return enqueue_read_job(
        request, ModuleSerializer, "list_attributes", "Load DOORS module attributes",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_object_list_job(request):
    """Queue one bounded DOORS object listing operation."""

    return enqueue_read_job(
        request,
        ObjectListSerializer,
        "list_objects",
        "List DOORS objects",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_object_search_job(request):
    return enqueue_read_job(
        request, ObjectSearchSerializer, "search_objects", "Search DOORS objects",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_baseline_list_job(request):
    return enqueue_read_job(
        request, ModuleSerializer, "list_baselines", "List DOORS baselines",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_baseline_compare_job(request):
    return enqueue_read_job(
        request, BaselineComparisonSerializer, "compare_baselines", "Compare DOORS baselines",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_module_export_job(request):
    """Queue one bounded module export for the compliance import linker."""

    return enqueue_read_job(
        request,
        ModuleExportSerializer,
        "export_module",
        "Export DOORS module for compliance import",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_object_detail_job(request):
    """Queue one bounded DOORS object detail operation."""

    return enqueue_read_job(
        request,
        ObjectDetailSerializer,
        "get_object",
        "Read DOORS object",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_discipline_check_job(request):
    """Queue one applicable-discipline calculation for a DOORS module."""

    return enqueue_read_job(
        request,
        ModuleSerializer,
        "check_applicable_disciplines",
        "Check DOORS disciplines",
    )


@api_view(["POST"])
@permission_classes([IsAdminUser])
def create_object_update_job(request):
    """Queue one validated external write; the HTTP request never runs COM."""

    return enqueue_job(
        request,
        ObjectUpdateSerializer,
        "doors.update_object",
        "Update DOORS object",
    )


@api_view(["POST"])
@permission_classes([IsAdminUser])
def create_object_create_job(request):
    """Queue one validated object creation for approval-aware job tracking."""

    return enqueue_job(
        request,
        ObjectCreateSerializer,
        "doors.create_object",
        "Create DOORS object",
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_requirement_link_job(request):
    """Queue a preview or administrator-only Requirement PoC link operation."""

    serializer = RequirementLinkSerializer(data=request.data)
    if not isinstance(request.data, Mapping) or set(request.data) - set(serializer.fields):
        raise ValidationError({"fields": "Unsupported request fields were provided."})
    serializer.is_valid(raise_exception=True)
    values = dict(serializer.validated_data)
    if values["activeness"] and not request.user.is_staff:
        return error_response(
            "Administrator access is required to create DOORS links.",
            code="DOORS_LINK_PERMISSION_REQUIRED",
            response_status=403,
        )
    return enqueue_validated_job(
        request,
        values,
        "doors.link_requirements",
        "Link DOORS PoC requirements" if values["activeness"] else "Preview DOORS PoC links",
        reconcile_on_lease_loss=values["activeness"],
    )


def enqueue_read_job(request, serializer_class, operation, title):
    """Serialize an allowlisted read operation into a private input artifact."""

    return enqueue_job(
        request,
        serializer_class,
        "doors.run_dxl",
        title,
        operation=operation,
    )


def enqueue_job(request, serializer_class, kind, title, operation=None):
    """Create or replay one owner-scoped Windows automation job."""

    serializer = serializer_class(data=request.data)
    if not isinstance(request.data, Mapping) or set(request.data) - set(serializer.fields):
        raise ValidationError({"fields": "Unsupported request fields were provided."})
    serializer.is_valid(raise_exception=True)
    payload = dict(serializer.validated_data)
    if operation:
        payload["operation"] = operation
    parameters = {}
    project_slug = payload.pop("project_slug", None) if operation == "export_module" else None
    if operation == "export_module" and is_dashboard_user(request.user):
        module_path = payload["module_path"]
        modules = dashboard_doors_modules(request.user).filter(module_path=module_path)
        if project_slug is not None:
            modules = modules.filter(project__slug=project_slug)
        matches = list(modules.values_list("project__slug", flat=True).distinct()[:2])
        if len(matches) != 1:
            return error_response(
                "Choose a DOORS module mapped to one authorized project.",
                code="PROJECT_ROLE_REQUIRED",
                response_status=403,
            )
        project_slug = matches[0]
        parameters[DASHBOARD_DOORS_MODULE_KEY] = module_path
    if project_slug is not None:
        project = doors_import_projects(request.user).filter(slug=project_slug).first()
        if not project:
            return error_response("DOORS import is unavailable.", "PROJECT_ROLE_REQUIRED", response_status=403)
        if not doors_path_allowed(project, payload["module_path"]):
            return error_response("Use the default DOORS module for this project.",
                                  "COMPDOC_DOORS_PATH_LOCKED", response_status=403)
        parameters["project_slug"] = project_slug
    return enqueue_validated_job(request, payload, kind, title, parameters=parameters)


def enqueue_validated_job(
    request, payload, kind, title, *, parameters=None, reconcile_on_lease_loss=False
):
    """Persist an already validated JSON automation payload."""

    unavailable = worker_unavailable_response()
    if unavailable:
        return unavailable
    idempotency_key = str(request.headers.get("Idempotency-Key", "")).strip()
    if not idempotency_key:
        return error_response(
            "Idempotency-Key is required for automation jobs.",
            code="IDEMPOTENCY_KEY_REQUIRED",
            response_status=400,
        )
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(encoded) > JSON_OPERATION_POLICY.maximum_bytes:
        return error_response(
            "The DOORS operation payload exceeds the safety limit.",
            code="DOORS_OPERATION_PAYLOAD_LIMIT",
            response_status=400,
        )
    upload = ContentFile(encoded, name="doors-operation.json")
    job, created = create_job(
        request.user,
        kind,
        title,
        parameters or {},
        upload,
        idempotency_key=idempotency_key,
        request_id=getattr(request, "request_id", ""),
        reconcile_on_lease_loss=(
            reconcile_on_lease_loss
            or kind in {"doors.update_object", "doors.create_object"}
        ),
    )
    return job_creation_response(job, created)


def worker_unavailable_response():
    """Fail closed instead of building an unclaimable external-write backlog."""

    if doors_worker_status()["available"]:
        return None
    return error_response(
        "The DOORS worker is unavailable.",
        code="DOORS_WORKER_UNAVAILABLE",
        response_status=503,
    )


def doors_worker_status():
    """Combine the integration feature flag with live worker readiness."""

    status = integration_status()
    return {
        "configured": status["configured"],
        "available": status["available"],
        "active_workers": status["active_workers"],
        "transport": status["transport"],
    }
