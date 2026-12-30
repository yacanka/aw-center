"""Read Numarator input contracts through the credential-bearing local worker."""

import json

from django.core.files.base import ContentFile
from django.db import transaction
from rest_framework import serializers

from integrations.connections.service import (
    ConnectionsError, credential_fingerprint, invalidate_credential, require_credential,
)
from integrations.numarator.client import (
    NumaratorAuthenticationError, NumaratorClient, NumaratorError, NumaratorTemporaryError,
    is_configured, project_format_codes,
)
from jobs.artifacts import temporary_output
from jobs.contracts import JobExecutionFailure, JobExecutionResult
from jobs.execution import update_progress
from jobs.services import create_job

from .dashboard_access import integration_projects
from .numbering import NumaratorUnavailable, fence_numbering_connection


@transaction.atomic
def create_numbering_format_job(*, project, actor, format_code, operation_id, request_id=""):
    if not is_configured(project.slug):
        raise NumaratorUnavailable()
    if format_code not in project_format_codes(project.slug):
        raise serializers.ValidationError({"format_code": "Select an allowed format."})
    fingerprint, connection_version = fence_numbering_connection(actor)
    parameters = {
        "project_slug": project.slug,
        "format_code": format_code,
        "credential_fingerprint": fingerprint,
        "connection_version": connection_version,
    }
    job, _created = create_job(
        owner=actor,
        kind="compliance.describe_numbering_format",
        title=f"Read number format · {project.slug}"[:160],
        parameters=parameters,
        uploaded_file=ContentFile(json.dumps(parameters).encode(), name="number-format.json"),
        idempotency_key=f"numarator-format:{operation_id}",
        request_id=request_id,
    )
    return job


def execute_numbering_format_description(job):
    parameters = job.parameters
    job.owner.refresh_from_db(fields=["is_active", "is_superuser"])
    projects = integration_projects(job.owner, writing=True)
    project = projects.filter(slug=parameters.get("project_slug")).first()
    if not project:
        raise JobExecutionFailure("Project access is required.", "PROJECT_ROLE_REQUIRED")
    format_code = parameters.get("format_code")
    if (
        not is_configured(project.slug)
        or format_code not in project_format_codes(project.slug)
    ):
        raise JobExecutionFailure("Numarator configuration changed.", "NUMARATOR_NOT_CONFIGURED")
    update_progress(job.id, 10, "Loading number format fields.")
    try:
        token, version = require_credential(job.owner, "numarator", with_version=True)
        if (
            parameters.get("connection_version") != version
            or parameters.get("credential_fingerprint") != credential_fingerprint(job.owner, "numarator", token)
        ):
            raise JobExecutionFailure("The Numarator key changed.", "NUMARATOR_CREDENTIAL_CHANGED")
    except ConnectionsError as error:
        raise JobExecutionFailure(error.detail, error.code) from error
    client = None
    try:
        client = NumaratorClient(token=token)
        contract = client.describe_format(format_code)
    except NumaratorAuthenticationError as error:
        invalidate_credential(job.owner, "numarator", token, version=version)
        raise JobExecutionFailure(str(error), "INTEGRATION_CONNECTION_REQUIRED") from error
    except NumaratorError as error:
        raise JobExecutionFailure(
            f"Number format fields could not be loaded from Numarator. {error}",
            "NUMARATOR_FORMAT_UNAVAILABLE", isinstance(error, NumaratorTemporaryError),
        ) from error
    finally:
        if client is not None:
            client.close()
    job.owner.refresh_from_db(fields=["is_active", "is_superuser"])
    if not integration_projects(job.owner, writing=True).filter(pk=project.pk).exists():
        raise JobExecutionFailure("Project access is required.", "PROJECT_ROLE_REQUIRED")
    update_progress(job.id, 90, "Number format fields loaded.")
    output = temporary_output(".json")
    output.write_text(json.dumps({"schema_version": 1, **contract}), encoding="utf-8")
    return JobExecutionResult(output, "number-format.json", "Number format fields loaded.")


def validate_format_context(contract, values):
    """Reject missing/oversized fields before requesting an external number."""
    for field in contract["fields"]:
        value = values.get(field["key"])
        if field["required"] and (value is None or not str(value).strip()):
            raise JobExecutionFailure(
                "Complete the required number format fields.", "NUMARATOR_CONTEXT_INVALID",
            )
        if field.get("type") == "select" and value not in {item["code"] for item in field["options"]}:
            raise JobExecutionFailure(
                "Select a valid number format option.", "NUMARATOR_CONTEXT_INVALID",
            )
        if value is not None and len(str(value)) > field["max_length"]:
            raise JobExecutionFailure(
                "A number format value exceeds its allowed length.", "NUMARATOR_CONTEXT_INVALID",
            )
