"""HTTP adapter for durable Teamcenter property updates."""

import json

from django.conf import settings
from django.core.files.base import ContentFile
from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from jobs.models import Job
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser

from awcenter.api_errors import error_response
from jobs.api import job_creation_response
from jobs.services import create_job

from integrations.connections.service import ConnectionsError, require_credential
from .serializers import SetPropertiesSerializer


@api_view(["POST"])
@permission_classes([IsAdminUser])
def create_property_update_job(request):
    """Queue a validated write instead of mutating Teamcenter in the web process."""

    if not settings.TEAMCENTER_BASE_URL:
        return error_response(
            "Teamcenter is not enabled.",
            code="TEAMCENTER_NOT_CONFIGURED",
            response_status=503,
        )
    idempotency_key = str(request.headers.get("Idempotency-Key", "")).strip()
    if not idempotency_key:
        return error_response(
            "Idempotency-Key is required for external writes.",
            code="IDEMPOTENCY_KEY_REQUIRED",
            response_status=400,
        )
    serializer = SetPropertiesSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        _, version = require_credential(request.user, "teamcenter", with_version=True)
    except ConnectionsError as error:
        return error_response(error.detail, error.code, response_status=error.status)
    encoded = json.dumps(
        serializer.validated_data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    job, created = create_job(
        request.user,
        "teamcenter.set_properties",
        "Update Teamcenter properties",
        {"connection_version": version},
        ContentFile(encoded, name="teamcenter-property-update.json"),
        idempotency_key=idempotency_key,
        request_id=getattr(request, "request_id", ""),
        reconcile_on_lease_loss=True,
    )
    return job_creation_response(job, created)


@api_view(["GET"])
@permission_classes([IsAdminUser])
def review_property_update(request, job_id):
    """Recover the immutable, owner-only proposal for external reconciliation."""

    job = get_object_or_404(Job, owner=request.user, pk=job_id, kind="teamcenter.set_properties")
    try:
        with open_verified_private_file(job.input_file, job.input_sha256) as source:
            payload = json.load(source)
    except PrivateFileIntegrityError:
        detail = "The saved Teamcenter change proposal failed its integrity check."
    except FileNotFoundError:
        detail = "The saved Teamcenter change proposal is missing."
    except OSError:
        detail = "AW Center could not read the saved Teamcenter change proposal."
    except (ValueError, RecursionError):
        detail = "AW Center could not decode the saved Teamcenter change proposal."
    else:
        return Response(payload)
    return error_response(detail, "TEAMCENTER_PROPOSAL_UNAVAILABLE", response_status=409)
