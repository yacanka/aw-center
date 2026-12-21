"""Validation of owner-scoped Numarator keys by the local worker."""

import json

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q

from integrations.connections.service import ConnectionsError, finish_validation, pending_credential
from jobs.artifacts import temporary_output
from jobs.contracts import JobExecutionFailure, JobExecutionResult
from jobs.execution import current_execution_lease, lock_active_execution, update_progress
from jobs.models import Job, JobStatus
from jobs.services import create_job, request_cancellation
from orgs.access_policy import authorized_project_ids
from orgs.models import Project, ProjectRoleAssignment
from projects import configuration as project_configuration

from .client import (
    NumaratorAuthenticationError,
    NumaratorClient,
    NumaratorError,
    NumaratorRejectedError,
)


VALIDATION_KIND = "integrations.validate_numarator_connection"
PROVIDER = "numarator"


def enqueue_validation(owner, version):
    """Queue a read-only check without including the API key in job inputs."""
    parameters = {"connection_version": version}
    job, _created = create_job(
        owner=owner,
        kind=VALIDATION_KIND,
        title="Check Numarator connection",
        parameters=parameters,
        uploaded_file=ContentFile(json.dumps(parameters).encode(), name="numarator-connection.json"),
        idempotency_key=f"numarator-connect:{version}",
    )
    return job


def open_allocations(owner, fingerprint):
    """Count unfinished allocations affected by disconnecting this specific key."""
    from compliance.models import CoverPageNumberAllocation

    return CoverPageNumberAllocation.objects.filter(
        actor=owner, credential_fingerprint=fingerprint,
    ).exclude(status=CoverPageNumberAllocation.Status.COMPLETED).count()


def stop_queued_work(owner, fingerprint):
    """Cancel unsent work while the caller holds the connection write fence."""
    from compliance.models import CoverPageNumberAllocation

    allocations = CoverPageNumberAllocation.objects.filter(
        actor=owner, credential_fingerprint=fingerprint,
    ).values("current_job_id")
    jobs = Job.objects.select_for_update().filter(owner=owner, status=JobStatus.QUEUED).filter(
        Q(pk__in=allocations, kind="compliance.allocate_cover_page_number")
        | Q(kind="compliance.describe_numbering_format", parameters__credential_fingerprint=fingerprint)
    )
    for job in jobs:
        request_cancellation(job)


def _allowed_formats(owner):
    if not settings.NUMARATOR_BASE_URL:
        return []
    project_ids = authorized_project_ids(
        owner, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.EDITOR,
    )
    slugs = Project.objects.filter(pk__in=project_ids).values_list("slug", flat=True)
    formats = project_configuration.numarator_project_formats()
    return sorted({code for slug in slugs for code in formats.get(slug, ())})


def _can_read_format(client, formats):
    for code in formats:
        try:
            client.describe_format(code)
        except NumaratorAuthenticationError:
            raise
        except NumaratorRejectedError:
            # A personal key may be limited to a subset of otherwise permitted projects.
            continue
        return True
    return False


@transaction.atomic
def _finish(job, version, valid):
    lock_active_execution(current_execution_lease(job.id))
    return finish_validation(job.owner, PROVIDER, version, valid)


def validate_numarator_connection(job):
    """Check access to at least one allowed format under the active validation lease."""
    version = job.parameters.get("connection_version")
    if type(version) is not int or version < 1:
        raise JobExecutionFailure("Invalid Numarator validation request.", "NUMARATOR_VALIDATION_INVALID")
    update_progress(job.id, 15, "Checking access to allowed Numarator formats.")
    try:
        token = pending_credential(job.owner, PROVIDER, version)
        client = NumaratorClient(token=token)
        try:
            valid = _can_read_format(client, _allowed_formats(job.owner))
        finally:
            client.close()
    except ConnectionsError as error:
        _finish(job, version, False)
        raise JobExecutionFailure(error.detail, error.code) from error
    except NumaratorError as error:
        _finish(job, version, False)
        raise JobExecutionFailure(
            str(error), "NUMARATOR_CONNECTION_VALIDATION_FAILED",
        ) from error
    if not _finish(job, version, valid):
        raise JobExecutionFailure("The Numarator connection changed.", "INTEGRATION_CONNECTION_CHANGED")
    if not valid:
        raise JobExecutionFailure(
            "This key cannot read a Numarator format for a project you can edit.",
            "NUMARATOR_FORMAT_ACCESS_REQUIRED",
        )
    output = temporary_output(".json")
    output.write_text('{"connected":true}', encoding="utf-8")
    return JobExecutionResult(output, "numarator-connection.json", "Numarator connection verified.")
