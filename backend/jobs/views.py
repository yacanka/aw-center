from datetime import timedelta

from django.conf import settings
from uuid import UUID

from django.db.models import Count, Max, Min, Q
from rest_framework import serializers
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.utils import timezone

from awcenter.api_errors import error_response
from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from awcenter.job_links import job_links, jobs_needing_attention, visible_owned_jobs
from awcenter.job_executors import queue_job_kinds
from .models import Job, JobStatus, WorkerHeartbeat
from .serializers import JobDetailSerializer, JobSerializer
from .services import request_cancellation


def owned_jobs(request):
    """Return jobs visible to the authenticated caller."""

    return visible_owned_jobs(request.user, Job.objects)


class JobFilters(serializers.Serializer):
    attention = serializers.BooleanField(required=False)
    status = serializers.CharField(max_length=200, required=False)
    kind = serializers.CharField(max_length=64, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    reference = serializers.CharField(max_length=64, required=False)
    ordering = serializers.ChoiceField(choices=["-completed_at", "-created_at"], default="-created_at")

    def validate_status(self, value):
        statuses = value.split(",")
        if not set(statuses).issubset(JobStatus.values):
            choices = ", ".join(JobStatus.values)
            raise serializers.ValidationError(f"Use one or more comma-separated job statuses ({choices}).")
        return statuses


def filter_jobs(queryset, filters):
    if "status" in filters:
        queryset = queryset.filter(status__in=filters["status"])
    if "kind" in filters:
        queryset = queryset.filter(kind=filters["kind"])
    for key, lookup in (("date_from", "created_at__date__gte"), ("date_to", "created_at__date__lte")):
        if key in filters:
            queryset = queryset.filter(**{lookup: filters[key]})
    if "reference" in filters:
        value = filters["reference"]
        match = Q(request_id=value)
        try:
            match |= Q(id=UUID(value))
        except ValueError:
            pass
        queryset = queryset.filter(match)
    return queryset.order_by(filters["ordering"], "-id")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def job_list(request):
    """List caller-owned jobs using the configured pagination contract."""

    filters = JobFilters(data=request.query_params)
    filters.is_valid(raise_exception=True)
    queryset = filter_jobs(owned_jobs(request), filters.validated_data)
    if filters.validated_data.get("attention"):
        queryset = jobs_needing_attention(request.user, queryset)
    from awcenter.pagination import StandardResultsSetPagination
    paginator = StandardResultsSetPagination()
    page = paginator.paginate_queryset(queryset, request)
    return paginator.get_paginated_response(JobSerializer(page, many=True, context={"job_links": job_links(request.user, page)}).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def job_detail(request, job_id):
    """Return one owned job and its audit history."""

    job = get_object_or_404(owned_jobs(request), pk=job_id)
    return Response(JobDetailSerializer(job, context={"job_links": job_links(request.user, [job])}).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def cancel_job(request, job_id):
    """Cancel or cooperatively request cancellation of an owned job."""

    job = get_object_or_404(owned_jobs(request), pk=job_id)
    updated = request_cancellation(job)
    return Response(JobSerializer(updated).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def download_job_output(request, job_id):
    """Stream the completed output artifact to its owner."""

    job = get_object_or_404(owned_jobs(request), pk=job_id)
    if job.status != JobStatus.SUCCEEDED:
        return error_response(
            f"This job has no downloadable result. Its status is {job.get_status_display().lower()}.",
            "JOB_OUTPUT_NOT_READY",
            response_status=404,
        )
    if not job.output_file:
        return error_response(
            "This completed job has no saved output file.",
            "JOB_OUTPUT_MISSING",
            response_status=404,
        )
    try:
        output = open_verified_private_file(job.output_file, job.output_sha256)
    except FileNotFoundError:
        return error_response(
            "The saved output file for this job is missing.",
            "JOB_OUTPUT_MISSING",
            response_status=409,
        )
    except PermissionError:
        return error_response(
            "AW Center lacks permission to read the saved job output.",
            "JOB_OUTPUT_READ_FAILED",
            response_status=409,
        )
    except OSError:
        return error_response(
            "AW Center could not read the saved job output from storage.",
            "JOB_OUTPUT_READ_FAILED",
            response_status=409,
        )
    except PrivateFileIntegrityError:
        return error_response(
            "Download blocked because the saved file could not be verified against the original result.",
            "JOB_OUTPUT_INTEGRITY_FAILED",
            response_status=409,
        )
    return FileResponse(output, as_attachment=True, filename=job.output_name)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def job_system_status(request):
    """Return worker availability and owner-scoped queue counts."""

    stale_seconds = max(5, int(settings.JOB_WORKER_STALE_SECONDS))
    active_since = timezone.now() - timedelta(seconds=stale_seconds)
    active_workers = WorkerHeartbeat.objects.filter(
        heartbeat_at__gte=active_since
    ).exclude(worker_id__startswith="doors:").count()
    owned = owned_jobs(request)
    counts = owned.values("status").annotate(total=Count("id"))
    queues = {}
    if request.user.is_staff:
        for queue, kinds in queue_job_kinds().items():
            queues[queue] = Job.objects.filter(kind__in=kinds).aggregate(
                oldest_queued_at=Min("created_at", filter=Q(status=JobStatus.QUEUED)),
                last_completed_at=Max("completed_at"),
            )
    return Response({
        **({"queues": queues} if request.user.is_staff else {}),
        "available": active_workers > 0,
        "active_workers": active_workers,
        "counts": {item["status"]: item["total"] for item in counts},
        "attention_count": jobs_needing_attention(request.user, owned).count(),
    })
