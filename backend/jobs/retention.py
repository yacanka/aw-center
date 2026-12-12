"""Retention policy for private durable-job records and artifacts."""

import logging
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from awcenter.job_retention import cleanup_feature_artifacts, exclude_retained_sources

from .models import Job, JobStatus
from .scratch import cleanup_orphan_execution_scratch

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CleanupResult:
    expired_previews: int
    deleted_objects: int
    deleted_staging_files: int = 0
    deleted_orphan_outputs: int = 0


def cleanup_expired_jobs(days=None):
    """Delete expired previews and terminal jobs after validating retention."""

    retention_days = settings.JOB_ARTIFACT_RETENTION_DAYS if days is None else days
    if retention_days < 1:
        raise ValueError("Retention days must be at least one.")

    now = timezone.now()
    expired_previews = Job.objects.filter(
        status=JobStatus.AWAITING_CONFIRMATION,
        confirmation_expires_at__lt=now,
    )
    expired_preview_count = expired_previews.count()
    expired_previews.delete()

    cutoff = now - timedelta(days=retention_days)
    terminal_statuses = [
        JobStatus.CANCELLED,
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.RECONCILIATION_REQUIRED,
    ]
    expired_jobs = Job.objects.filter(
        status__in=terminal_statuses, completed_at__lt=cutoff
    )
    # Keep the eligibility check and Django's cascading delete in one transaction.
    # SQLite uses BEGIN IMMEDIATE. On PostgreSQL first lock the candidate parents,
    # then recheck draft references after any concurrent insert has committed.
    with transaction.atomic():
        candidates = exclude_retained_sources(expired_jobs, cutoff)
        if transaction.get_connection().features.has_select_for_update:
            locked = list(candidates.order_by("pk").select_for_update().values_list("pk", flat=True))
            candidates = candidates.filter(pk__in=locked)
        deleted_objects, _ = candidates.delete()
    if transaction.get_connection().in_atomic_block:
        # An outer rollback restores the job references. Do not classify their
        # files as orphans before that transaction has actually committed.
        transaction.on_commit(lambda: cleanup_orphan_artifacts(now))
        return CleanupResult(expired_preview_count, deleted_objects)
    staging_files, orphan_outputs = cleanup_orphan_artifacts(now)
    return CleanupResult(
        expired_preview_count,
        deleted_objects,
        staging_files,
        orphan_outputs,
    )


def cleanup_orphan_artifacts(now=None):
    """Remove old staging/output files; retry orphan input cleanup after commit."""

    current_time = now or timezone.now()
    grace_seconds = max(
        int(settings.JOB_EXECUTION_TIMEOUT_SECONDS),
        int(settings.JOB_LEASE_SECONDS),
        60,
    ) + 60
    cutoff = current_time.timestamp() - grace_seconds
    root = Path(settings.PRIVATE_MEDIA_ROOT).resolve()
    staging_count = _delete_old_files(root / ".staging" / "jobs", cutoff)
    if transaction.get_connection().in_atomic_block:
        orphan_count = _delete_orphans(root, cutoff, inputs=False)
        transaction.on_commit(lambda: _delete_orphans(root, cutoff, outputs=False))
    else:
        orphan_count = _delete_orphans(root, cutoff)
    transaction.on_commit(lambda: cleanup_orphan_execution_scratch(root, cutoff))
    transaction.on_commit(cleanup_feature_artifacts)
    return staging_count, orphan_count


def _delete_orphans(root, cutoff, *, inputs=True, outputs=True):
    """Read references once per scan and count only successfully removed outputs."""
    referenced = {
        name
        for files in Job.objects.order_by().values_list("input_file", "output_file").iterator()
        for name in files
        if name
    }
    deleted_outputs = 0
    for path in _job_files(root):
        if path.relative_to(root).as_posix() in referenced:
            continue
        if outputs and path.match("output*"):
            deleted_outputs += _delete_old_file(path, cutoff)
        elif inputs and path.match("input*"):
            _delete_old_file(path, cutoff)
    return deleted_outputs


def _job_files(root):
    for owner in _children(root / "jobs"):
        for job in _children(owner):
            yield from _children(job)


def _children(directory):
    """Avoid descending into symlinks or Windows junctions, including at the root."""
    try:
        if directory.resolve(strict=True) == directory and directory.is_dir():
            return list(directory.iterdir())
    except FileNotFoundError:
        pass
    except (OSError, RuntimeError) as error:
        logger.warning("Job directory scan deferred.", extra={"error_type": type(error).__name__})
    return []


def _delete_old_files(directory, cutoff):
    count = 0
    for path in _children(directory):
        try:
            if path.is_dir() and path.resolve(strict=True) == path:
                count += _delete_old_files(path, cutoff)
                path.rmdir()
            elif path.match("*.part"):
                count += _delete_old_file(path, cutoff)
        except (OSError, RuntimeError):
            # A staging directory may still contain a live or locked artifact.
            continue
    return count


def _delete_old_file(path, cutoff):
    try:
        if path.is_file() and path.stat().st_mtime < cutoff and path.resolve(strict=True) == path:
            path.unlink()
            return 1
    except FileNotFoundError:
        pass
    except (OSError, RuntimeError) as error:
        logger.warning("Job artifact cleanup deferred.", extra={"error_type": type(error).__name__})
    return 0
