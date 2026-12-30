"""Fenced Windows worker operations for previewing and applying DOORS exports."""

import json
from dataclasses import asdict

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from integrations.doors import compliance_export as adapter
from integrations.doors.exceptions import (
    DoorsConnectionError, DoorsDxlCheckError, DoorsDxlError, DoorsError, DoorsOperationError,
)
from integrations.doors.job_executor import connection_failure
from jobs.artifacts import materialize_job_input, remove_temporary_artifact, temporary_output
from jobs.contracts import JobCancelled, JobExecutionFailure, JobExecutionResult, JobExecutionUncertain
from jobs.execution import cancellation_requested, current_execution_lease, lock_active_execution, update_progress
from jobs.models import Job, JobStatus
from orgs.models import Project

from .doors_export_access import PREVIEW_KIND, PREVIEW_VALIDITY, approved_databases, can_export_to_doors
from .doors_export_plan import as_json, build_plan, export_fields, fingerprint, read_source, target_fields
from .models import DoorsExportBinding, DoorsExportReview
from .status_catalog import lock_status_project


RESULT_TYPE = "compliance_doors_export_result"
STALE = "COMPDOC_DOORS_PREVIEW_STALE"
PRE_WRITE_ERRORS = {
    "EXPORT_TARGET_STALE": ("The DOORS target changed. Generate a new preview.", STALE),
    "EXPORT_TARGET_UNAVAILABLE": ("The target module or parent folder is unavailable.", "COMPDOC_DOORS_TARGET_UNAVAILABLE"),
    "EXPORT_TARGET_INCOMPATIBLE": ("The target must be a formal module with compatible attributes.", "COMPDOC_DOORS_SCHEMA_CONFLICT"),
    "EXPORT_TARGET_OPEN": ("Close the target in the DOORS desktop client before applying the export.", "COMPDOC_DOORS_TARGET_OPEN"),
    "EXPORT_TARGET_LIMIT": ("The DOORS module exceeds the export safety limit.", "COMPDOC_DOORS_LIMIT"),
    "EXPORT_DELETE_BLOCKED": ("A DOORS object cannot be safely deleted. Generate a new preview.", STALE),
    "EXPORT_INPUT_LIMIT": ("The changes exceed the DOORS export safety limit.", "COMPDOC_DOORS_LIMIT"),
    "EXPORT_WRITE_DENIED": ("The DOORS desktop account cannot write to the target.", "COMPDOC_DOORS_WRITE_DENIED"),
    "EXPORT_DATABASE_MISMATCH": ("The active DOORS database is not allowed for this project.", "COMPDOC_DOORS_TARGET_SCOPE"),
}


def _fail_stale():
    raise JobExecutionFailure("The approved preview changed or expired. Generate a new preview.", STALE)


def _load_input(job):
    path = materialize_job_input(job)
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError) as error:
        raise JobExecutionFailure("The DOORS export request could not be read.", "COMPDOC_DOORS_INPUT") from error
    finally:
        remove_temporary_artifact(path)


def _authorized_project(job, path):
    project = Project.objects.filter(slug=job.parameters.get("project_slug")).first()
    if project is None or not can_export_to_doors(job.owner, project):
        raise JobExecutionFailure("DOORS export permission is required for this project.", "COMPDOC_DOORS_PERMISSION")
    databases = approved_databases(project, path)
    if not databases:
        raise JobExecutionFailure("The DOORS destination is not allowed for this project.", "COMPDOC_DOORS_TARGET_SCOPE")
    if cancellation_requested(job.pk):
        raise JobCancelled()
    return project, databases


def _snapshot(path, databases, row_limit, fields):
    try:
        target = adapter.read_target(path, fields, row_limit=row_limit, allowed_database_ids=databases)
    except DoorsConnectionError as error:
        raise connection_failure(error) from None
    except DoorsDxlError as error:
        raise JobExecutionFailure(error.public_message, error.code) from None
    except DoorsError as error:
        detail, code = PRE_WRITE_ERRORS.get(
            error.code, ("The DOORS destination could not be read.", "COMPDOC_DOORS_TARGET_UNAVAILABLE"),
        )
        raise JobExecutionFailure(detail, code) from None
    if target.database_id not in databases:
        raise JobExecutionFailure("The active DOORS database is not allowed for this project.", "COMPDOC_DOORS_TARGET_SCOPE")
    if target.exists and (not target.module_id or target.module_path != path):
        raise JobExecutionFailure("Use the exact full path of the DOORS module.", "COMPDOC_DOORS_TARGET_SCOPE")
    return target


def _row_limit():
    return max(1, min(10000, int(settings.AWCENTER_MAX_COMPDOC_EXPORT_ROWS)))


def _source_sha(source):
    return fingerprint([asdict(document) for document in source])


def _target_sha(target, fields):
    return fingerprint([asdict(target), [asdict(field) for field in fields]])


def _output(encoded, filename, message):
    if len(encoded) > settings.DOORS_MAX_RESULT_BYTES:
        raise JobExecutionFailure("The DOORS export result exceeds the safety limit.", "COMPDOC_DOORS_LIMIT")
    output = temporary_output(".json")
    try:
        output.write_bytes(encoded)
    except Exception:
        remove_temporary_artifact(output)
        raise
    return JobExecutionResult(output, filename, message)


def preview_doors_export(job):
    data = _load_input(job)
    path = data["module_path"]
    project, databases = _authorized_project(job, path)
    limit = _row_limit()
    update_progress(job.pk, 15, "Reading the compliance register.")
    with lock_status_project(project):
        source = read_source(project, limit)
    update_progress(job.pk, 45, "Reading the DOORS target.")
    fields = export_fields(project, path)
    target = _snapshot(path, databases, limit, fields)
    fields = target_fields(target, fields)
    plan = build_plan(project, path, target, source, data["matches"], fields)
    if plan.preview["can_apply"]:
        try:
            adapter.validate_apply_target(
                path, fields, target, creates=tuple(row.values for row in plan.creates),
                updates=plan.updates, deletes=plan.deletes, row_limit=limit,
            )
        except DoorsOperationError as error:
            detail, code = PRE_WRITE_ERRORS.get(error.code, ("The DOORS change plan is invalid.", "COMPDOC_DOORS_INPUT"))
            raise JobExecutionFailure(detail, code) from None
        except ValueError:
            raise JobExecutionFailure("A value is incompatible with its DOORS attribute type.",
                                      "COMPDOC_DOORS_INVALID_VALUE") from None
    result = _output(as_json(plan.preview), "doors-export-preview.json", "DOORS export preview is ready.")
    try:
        with transaction.atomic():
            lock_active_execution(current_execution_lease(job.pk))
            DoorsExportReview.objects.update_or_create(job=job, defaults={
                "source_sha256": _source_sha(source),
                "target_sha256": _target_sha(target, fields),
                "can_apply": plan.preview["can_apply"],
            })
    except Exception:
        remove_temporary_artifact(result.path)
        raise
    return result


def _approved_review(job, data):
    preview = Job.objects.filter(
        pk=job.source_job_id, kind=PREVIEW_KIND, status=JobStatus.SUCCEEDED, owner_id=job.owner_id,
        parameters__project_slug=job.parameters.get("project_slug"),
    ).select_related("doors_export_review").first()
    if (
        not preview or not preview.completed_at or timezone.now() - preview.completed_at > PREVIEW_VALIDITY
        or preview.output_sha256 != data["preview_sha256"]
    ):
        _fail_stale()
    review = getattr(preview, "doors_export_review", None)
    if review is None or not review.can_apply:
        _fail_stale()
    original = _load_input(preview)
    if original["module_path"] != data["module_path"]:
        _fail_stale()
    return review, original["matches"]


def _apply_target(path, target, plan, limit, fields):
    try:
        return adapter.apply_target(
            path, fields, target, creates=tuple(row.values for row in plan.creates),
            updates=plan.updates, deletes=plan.deletes, row_limit=limit,
        )
    except DoorsConnectionError as error:
        raise connection_failure(error) from None
    except DoorsDxlCheckError as error:
        # Only the non-executing check ran. A missing write receipt remains uncertain.
        raise JobExecutionFailure(error.public_message, error.code) from None
    except DoorsError as error:
        if isinstance(error, DoorsOperationError) and error.code in PRE_WRITE_ERRORS:
            detail, code = PRE_WRITE_ERRORS[error.code]
            raise JobExecutionFailure(detail, code) from None
        raise JobExecutionUncertain(
            "The DOORS write could not be confirmed. Inspect the target and generate a new preview before applying again."
        ) from None


def _record_bindings(job, project, target, plan, result):
    expected_updates = {value.absolute_number for value in plan.updates}
    if (
        not result.module_id or (target.exists and result.module_id != target.module_id)
        or len(result.created) != len(plan.creates) or len(set(result.created)) != len(plan.creates)
        or set(result.updated) != expected_updates or set(result.deleted) != set(plan.deletes)
    ):
        raise JobExecutionUncertain("The DOORS changes did not match the approved preview.")
    links = {document.id: number for document, number in zip(plan.creates, result.created, strict=True)}
    links.update(plan.adoptions)
    try:
        with transaction.atomic():
            lock_active_execution(current_execution_lease(job.pk), allow_cancel_requested=True)
            DoorsExportBinding.objects.bulk_create([
                DoorsExportBinding(project=project, document_id=document, module_id=result.module_id, object_number=number)
                for document, number in links.items()
            ])
    except Exception as error:
        raise JobExecutionUncertain("The DOORS write completed, but its document links could not be confirmed.") from error


def apply_doors_export(job):
    data = _load_input(job)
    path = data["module_path"]
    project, databases = _authorized_project(job, path)
    review, choices = _approved_review(job, data)
    limit = _row_limit()
    update_progress(job.pk, 15, "Checking that the approved preview is current.")
    fields = export_fields(project, path)
    target = _snapshot(path, databases, limit, fields)
    fields = target_fields(target, fields)
    if review.target_sha256 != _target_sha(target, fields):
        _fail_stale()
    with lock_status_project(project):
        source = read_source(project, limit)
        if review.source_sha256 != _source_sha(source):
            _fail_stale()
        plan = build_plan(project, path, target, source, choices, fields)
    if not plan.preview["can_apply"] or fingerprint(plan.preview) != data["preview_sha256"]:
        _fail_stale()
    update_progress(job.pk, 55, "Applying the confirmed DOORS export.")
    job.refresh_from_db()
    _, current_databases = _authorized_project(job, path)
    if target.database_id not in current_databases:
        _fail_stale()
    result = _apply_target(path, target, plan, limit, fields)
    _record_bindings(job, project, target, plan, result)
    try:
        return _output(as_json({"type": RESULT_TYPE, "module_path": path, "counts": plan.preview["counts"]}),
                       "doors-export-result.json", "Compliance documents exported to DOORS.")
    except (OSError, JobExecutionFailure) as error:
        raise JobExecutionUncertain("The DOORS changes were checked, but their result could not be published.") from error
