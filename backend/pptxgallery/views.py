"""Owner-scoped presentation gallery and durable conversion endpoints."""

import hashlib
from pathlib import Path

from django.core.files import File
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, OuterRef, Subquery
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import ModelViewSet

from awcenter.api_errors import error_response
from awcenter.file_security import (
    IMAGE_POLICY,
    PRESENTATION_POLICY,
    calculate_upload_sha256,
    validate_request_upload,
)
from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from jobs.api import job_creation_response
from jobs.models import JobStatus
from jobs.persistence import IdempotencyConflict, find_idempotent_job, verify_idempotent_request
from jobs.services import create_job

from .cleanup import delete_after_commit
from .converters import PresentationConversionError, normalized_slide_payloads
from .models import Presentation, Slide
from .serializers import PresentationSerializer, PresentationSummarySerializer, PresentationUploadSerializer, SlideSerializer

ACTIVE_JOB_STATUSES = {
    JobStatus.AWAITING_CONFIRMATION,
    JobStatus.QUEUED,
    JobStatus.RUNNING,
    JobStatus.CANCEL_REQUESTED,
}


class PresentationViewSet(ModelViewSet):
    serializer_class = PresentationSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_serializer_class(self):
        return PresentationSummarySerializer if self.action == "list" else PresentationSerializer

    def get_queryset(self):
        queryset = (
            Presentation.objects.filter(owner=self.request.user)
            .select_related("conversion_job")
            .order_by("-created_at", "-pk")
        )
        if self.action == "list":
            thumbnails = Slide.objects.filter(presentation_id=OuterRef("pk")).exclude(thumb="")
            return queryset.annotate(
                slide_count=Count("slides"),
                cover_slide_id=Subquery(thumbnails.order_by("index").values("pk")[:1]),
            )
        return queryset.prefetch_related("slides")

    def create(self, request, *args, **kwargs):
        return self.upload(request)

    @action(detail=False, methods=["post"])
    def upload(self, request):
        upload = validate_request_upload(request, "file", PRESENTATION_POLICY)
        serializer = PresentationUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        title = serializer.validated_title()
        idempotency_key = _required_idempotency_key(request)
        existing = find_idempotent_job(request.user, "presentations.convert", idempotency_key)
        if existing:
            presentation = get_object_or_404(
                self.get_queryset(),
                pk=existing.parameters.get("presentation_id"),
            )
            if presentation.title != title:
                raise IdempotencyConflict()
            replay, created = create_job(
                request.user,
                "presentations.convert",
                f"Convert {title}",
                existing.parameters,
                upload,
                idempotency_key=idempotency_key,
                request_id=getattr(request, "request_id", ""),
            )
            return job_creation_response(replay, created)

        presentation = Presentation(
            owner=request.user,
            title=title,
            source_name=Path(upload.name).name[:180],
            source_sha256=calculate_upload_sha256(upload),
        )
        presentation.save()
        try:
            presentation.file.save(upload.name, upload, save=True)
            upload.seek(0)
            # A polling worker may claim immediately after commit. Publish the
            # job and its presentation reservation in the same transaction.
            with transaction.atomic():
                job, created = create_job(
                    request.user,
                    "presentations.convert",
                    f"Convert {title}",
                    {"presentation_id": str(presentation.id), "title": title},
                    upload,
                    idempotency_key=idempotency_key,
                    request_id=getattr(request, "request_id", ""),
                )
                presentation.conversion_job = job
                presentation.save(update_fields=["conversion_job"])
        except Exception:
            presentation.delete()
            raise
        return job_creation_response(job, created)

    @action(detail=True, methods=["post"], url_path="reconvert")
    @transaction.atomic
    def reconvert(self, request, pk=None):
        presentation = get_object_or_404(
            Presentation.objects.select_for_update(),
            pk=self.get_object().pk,
            owner=request.user,
        )
        idempotency_key = _required_idempotency_key(request)
        parameters = {"presentation_id": str(presentation.id), "title": presentation.title}
        existing = find_idempotent_job(request.user, "presentations.convert", idempotency_key)
        if existing:
            # A lost response can be retried after a later conversion has already won.
            verify_idempotent_request(existing, presentation.source_sha256, parameters)
        elif presentation.conversion_job and presentation.conversion_job.status in ACTIVE_JOB_STATUSES:
            return error_response(
                "Presentation conversion is already active.",
                "PRESENTATION_JOB_ACTIVE",
                response_status=409,
            )
        try:
            source = open_verified_private_file(
                presentation.file,
                presentation.source_sha256,
            )
        except FileNotFoundError:
            return error_response(
                "The original PPTX file is missing from storage.",
                "PRESENTATION_SOURCE_MISSING", response_status=409,
            )
        except PrivateFileIntegrityError:
            return error_response(
                "Presentation source failed integrity verification.",
                "PRESENTATION_SOURCE_INTEGRITY_FAILED",
                response_status=409,
            )
        try:
            if existing:
                return job_creation_response(existing, False)
            job, created = create_job(
                request.user,
                "presentations.convert",
                f"Convert {presentation.title}",
                parameters,
                File(source, name=presentation.source_name),
                idempotency_key=idempotency_key,
                request_id=getattr(request, "request_id", ""),
            )
        finally:
            source.close()
        if created:
            presentation.conversion_job = job
            presentation.status = "pending"
            presentation.save(update_fields=["conversion_job", "status"])
        return job_creation_response(job, created)

    @transaction.atomic
    def perform_destroy(self, instance):
        presentation = get_object_or_404(
            Presentation.objects.select_for_update(),
            pk=instance.pk, owner=self.request.user,
        )
        presentation.delete()


class SlideViewSet(ModelViewSet):
    serializer_class = SlideSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return Slide.objects.filter(presentation__owner=self.request.user).select_related(
            "presentation"
        )

    def partial_update(self, request, *args, **kwargs):
        slide = self.get_object()
        upload = validate_request_upload(request, "image", IMAGE_POLICY)
        try:
            image_bytes, thumb_bytes = normalized_slide_payloads(upload)
        except PresentationConversionError as error:
            return error_response(str(error), error.code)
        created_names = []
        try:
            with transaction.atomic():
                slide = self._lock_slide(slide)
                previous = (
                    (slide.image.name, slide.image_sha256),
                    (slide.thumb.name, slide.thumb_sha256),
                )
                slide.image.save("slide.png", ContentFile(image_bytes), save=False)
                created_names.append(slide.image.name)
                slide.thumb.save("thumb.png", ContentFile(thumb_bytes), save=False)
                created_names.append(slide.thumb.name)
                slide.image_sha256 = hashlib.sha256(image_bytes).hexdigest()
                slide.thumb_sha256 = hashlib.sha256(thumb_bytes).hexdigest()
                slide.save()
                delete_after_commit(*(item for item in previous if item[0] not in created_names))
        except Exception:
            _delete_names(created_names)
            raise
        return self.retrieve(request, *args, **kwargs)

    def _lock_slide(self, instance):
        # Conversion and presentation deletion lock the parent first. Follow
        # that order before reading image names used for replacement/deletion.
        get_object_or_404(
            Presentation.objects.select_for_update(),
            pk=instance.presentation_id, owner=self.request.user,
        )
        return get_object_or_404(
            Slide.objects.select_for_update(), pk=instance.pk,
            presentation_id=instance.presentation_id,
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        self._lock_slide(instance).delete()

    @action(detail=True, methods=["get"])
    def image(self, request, pk=None):
        slide = self.get_object()
        return _private_image_response(slide.image, slide.image_sha256, f"slide-{slide.index}.png")

    @action(detail=True, methods=["get"])
    def thumb(self, request, pk=None):
        slide = self.get_object()
        if not slide.thumb:
            return error_response(
                "Slide thumbnail is unavailable.",
                "SLIDE_THUMB_MISSING",
                response_status=404,
            )
        return _private_image_response(
            slide.thumb,
            slide.thumb_sha256,
            f"slide-{slide.index}-thumb.png",
        )


def _required_idempotency_key(request):
    key = str(request.headers.get("Idempotency-Key", "")).strip()
    if not key:
        from rest_framework.exceptions import ValidationError

        raise ValidationError({"idempotency_key": "Idempotency-Key is required."})
    return key


def _private_image_response(field_file, expected_sha256, filename):
    try:
        source = open_verified_private_file(field_file, expected_sha256)
    except FileNotFoundError:
        return error_response(
            "The requested slide image is missing from storage.", "SLIDE_IMAGE_MISSING", response_status=409,
        )
    except PrivateFileIntegrityError:
        return error_response(
            "Slide image failed integrity verification.",
            "SLIDE_INTEGRITY_FAILED",
            response_status=409,
        )
    return FileResponse(source, filename=filename, content_type="image/png")


def _delete_names(names):
    storage = Presentation._meta.get_field("file").storage
    for name in names:
        if name:
            storage.delete(name)
