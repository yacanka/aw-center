"""Owner-bound preview and approval endpoints for DOORS register exports."""

import json
from collections.abc import Mapping

from django.conf import settings
from django.core.files.base import ContentFile
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.api_errors import error_response
from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from integrations.doors.api_views import doors_worker_status, worker_unavailable_response
from jobs.api import job_creation_response
from jobs.models import Job, JobStatus
from jobs.serializers import JobSerializer
from jobs.services import create_job, find_idempotent_job, require_idempotency_key
from orgs.doors_paths import MAX_DOORS_PATH_LENGTH, validate_doors_module_path
from projects.configuration import doors_defaults

from .doors_export_access import APPLY_KIND, PREVIEW_KIND, PREVIEW_VALIDITY, approved_databases, can_export_to_doors
from .models import ComplianceDocument
from .project_scope import ProjectComplianceMixin


class DoorsMatchSerializer(serializers.Serializer):
    document_id = serializers.UUIDField()
    object_number = serializers.IntegerField(min_value=1, max_value=2147483647)


class PreviewSerializer(serializers.Serializer):
    module_path = serializers.CharField(
        max_length=MAX_DOORS_PATH_LENGTH, trim_whitespace=False, validators=[validate_doors_module_path],
    )
    matches = DoorsMatchSerializer(many=True, required=False, default=list, max_length=1000)

    def validate_matches(self, value):
        matches = {str(pair["document_id"]): pair["object_number"] for pair in value}
        if len(matches) != len(value) or len(set(matches.values())) != len(value):
            raise serializers.ValidationError("Select at most one distinct object per document.")
        return matches


class ApplySerializer(serializers.Serializer):
    preview_job_id = serializers.UUIDField()


def _parse(serializer_type, request):
    serializer = serializer_type(data=request.data)
    if not isinstance(request.data, Mapping) or set(request.data) - set(serializer.fields):
        raise ValidationError({"fields": "Unsupported request fields were provided."})
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _submit(request, project, key, kind, title, payload, source_job=None):
    upload = ContentFile(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"),
                         name="doors-export-request.json")
    job, created = create_job(
        request.user, kind, title, {"project_slug": project.slug}, upload,
        idempotency_key=key, request_id=getattr(request, "request_id", ""), source_job=source_job,
        reconcile_on_lease_loss=kind == APPLY_KIND,
    )
    return job_creation_response(job, created)


class DoorsExportAvailabilityView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        allowed = can_export_to_doors(request.user, self.project)
        defaults = doors_defaults(self.project) if allowed else {}
        reason = {}
        if allowed:
            has_target = (
                bool(approved_databases(self.project, defaults["default_module_path"]))
                if defaults.get("module_path_editable") is False
                else self.project.doors_export_targets.exists()
            )
            if not has_target:
                reason = {"unavailable_reason": "target"}
            elif not doors_worker_status()["available"]:
                reason = {"unavailable_reason": "worker"}
        return Response({"allowed": allowed, "available": allowed and not reason, **reason, **defaults},
                        headers={"Cache-Control": "private, no-store"})


class DoorsExportWriteView(ProjectComplianceMixin, APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not can_export_to_doors(request.user, self.project):
            raise PermissionDenied({"detail": "DOORS export permission is required.", "code": "COMPDOC_DOORS_PERMISSION"})


class DoorsExportPreviewView(DoorsExportWriteView):
    def post(self, request, project_slug):
        data = _parse(PreviewSerializer, request)
        matches = data["matches"]
        if matches and ComplianceDocument.objects.filter(project=self.project, pk__in=matches).count() != len(matches):
            raise ValidationError({"matches": "Choose documents from this project only."})
        databases = approved_databases(self.project, data["module_path"])
        if not databases:
            return error_response("Choose a DOORS path inside a folder allowed for this project.",
                                  "COMPDOC_DOORS_TARGET_SCOPE", response_status=403)
        key = require_idempotency_key(request.headers.get("Idempotency-Key"))
        unavailable = worker_unavailable_response()
        if unavailable is not None:
            return unavailable
        return _submit(request, self.project, key, PREVIEW_KIND, "Preview compliance DOORS export", data)


class DoorsExportApplyView(DoorsExportWriteView):
    def get(self, request, project_slug):
        """Check an uncertain submission without creating or replaying a worker job."""
        query = ApplySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        preview = get_object_or_404(
            Job, pk=query.validated_data["preview_job_id"], owner=request.user,
            kind=PREVIEW_KIND, parameters__project_slug=self.project.slug,
        )
        job = Job.objects.filter(
            source_job=preview, owner=request.user, kind=APPLY_KIND, parameters__project_slug=self.project.slug,
        ).first()
        return Response({"job": JobSerializer(job).data if job else None},
                        headers={"Cache-Control": "private, no-store"})

    def post(self, request, project_slug):
        data = _parse(ApplySerializer, request)
        require_idempotency_key(request.headers.get("Idempotency-Key"))
        preview = get_object_or_404(
            Job.objects.select_related("doors_export_review"), pk=data["preview_job_id"],
            owner=request.user, kind=PREVIEW_KIND, parameters__project_slug=self.project.slug,
        )
        # Exactly one application is allowed for each approved preview, even for
        # requests with different browser-generated idempotency keys.
        key = f"approval:{preview.pk}"
        existing = find_idempotent_job(request.user, APPLY_KIND, key)
        if existing is not None:
            return job_creation_response(existing, False)
        if preview.status != JobStatus.SUCCEEDED or not getattr(preview, "doors_export_review", None):
            return error_response("The DOORS preview is not ready.", "COMPDOC_DOORS_PREVIEW_NOT_READY", response_status=409)
        if not preview.completed_at or timezone.now() - preview.completed_at > PREVIEW_VALIDITY:
            return error_response("The DOORS preview expired. Run a new preview.",
                                  "COMPDOC_DOORS_PREVIEW_STALE", response_status=409)
        if not preview.doors_export_review.can_apply:
            return error_response("This preview has no applicable changes or contains conflicts.",
                                  "COMPDOC_DOORS_PREVIEW_BLOCKED", response_status=409)
        try:
            with open_verified_private_file(preview.output_file, preview.output_sha256) as artifact:
                content = json.loads(artifact.read(settings.DOORS_MAX_RESULT_BYTES + 1))
        except (OSError, ValueError, PrivateFileIntegrityError):
            return error_response("The DOORS preview could not be verified. Run a new preview.",
                                  "COMPDOC_DOORS_PREVIEW_STALE", response_status=409)
        path = content.get("module_path") if isinstance(content, dict) else None
        if not isinstance(path, str) or not approved_databases(self.project, path):
            return error_response("This DOORS destination is no longer allowed for the project.",
                                  "COMPDOC_DOORS_TARGET_SCOPE", response_status=403)
        unavailable = worker_unavailable_response()
        if unavailable is not None:
            return unavailable
        return _submit(request, self.project, key, APPLY_KIND, "Apply compliance DOORS export",
                       {"module_path": path, "preview_sha256": preview.output_sha256}, source_job=preview)
