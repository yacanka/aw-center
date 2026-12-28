"""Composition-root resolver for statically allowlisted local executors."""

from django.utils.module_loading import import_string
from django.conf import settings

from automations.catalog import DOORS_QUEUE, LOCAL_QUEUE, executor_kinds, executor_metadata
from jobs.contracts import JobExecutionFailure


def resolve_job_executor(kind):
    """Resolve only local adapters named by the canonical static catalog."""

    metadata = executor_metadata(kind)
    if metadata is None or metadata.queue != LOCAL_QUEUE:
        raise JobExecutionFailure(
            "No worker supports this job type.", "JOB_KIND_UNSUPPORTED"
        )
    try:
        return import_string(metadata.dotted_path)
    except ImportError as error:
        raise JobExecutionFailure(
            "The configured job executor is unavailable.",
            "JOB_EXECUTOR_UNAVAILABLE",
            True,
        ) from error


def queue_job_kinds():
    """Expose only queue membership for staff operational summaries."""

    return {queue: executor_kinds(queue) for queue in (LOCAL_QUEUE, DOORS_QUEUE)}


def local_job_kinds():
    """Return kinds the in-process worker is permitted to claim."""

    return executor_kinds(LOCAL_QUEUE)


def local_job_timeout(kind):
    """Return the catalog timeout for one allowlisted local executor."""

    metadata = executor_metadata(kind)
    if metadata is None or metadata.queue != LOCAL_QUEUE:
        raise JobExecutionFailure(
            "No worker supports this job type.", "JOB_KIND_UNSUPPORTED"
        )
    return metadata.timeout_seconds


def resolve_worker_executor(kind):
    """Resolve local jobs and the explicitly enabled Windows DOORS adapter."""

    metadata = executor_metadata(kind)
    if metadata is None or metadata.queue not in {LOCAL_QUEUE, DOORS_QUEUE}:
        raise JobExecutionFailure(
            "No worker supports this job type.", "JOB_KIND_UNSUPPORTED"
        )
    dotted_path = metadata.dotted_path
    if metadata.queue == DOORS_QUEUE and dotted_path.startswith("integrations.doors.worker_tasks."):
        dotted_path = "integrations.doors.job_executor.execute_doors_job"
    try:
        return import_string(dotted_path)
    except ImportError as error:
        raise JobExecutionFailure(
            "The configured job executor is unavailable.",
            "JOB_EXECUTOR_UNAVAILABLE",
            True,
        ) from error


def worker_job_kinds(include_doors=False):
    """Return the queue allowlist selected for one worker process."""

    kinds = list(executor_kinds(LOCAL_QUEUE))
    if include_doors:
        kinds.extend(executor_kinds(DOORS_QUEUE))
    return tuple(kinds)


def doors_worker_session():
    """Own the desktop reference only during the exclusive DOORS worker lifetime."""
    return import_string("integrations.doors.ole_reference.worker_reference")()


def resolve_worker_preparation(kind):
    """Prepare the DOORS desktop client in the worker before executor containment."""
    metadata = executor_metadata(kind)
    if metadata is not None and metadata.queue == DOORS_QUEUE:
        return import_string("integrations.doors.job_executor.prepare_doors_client")
    return None


def worker_job_timeout(kind, include_doors=False):
    """Return a timeout only for a kind this worker may execute."""

    metadata = executor_metadata(kind)
    allowed_queues = {LOCAL_QUEUE, DOORS_QUEUE} if include_doors else {LOCAL_QUEUE}
    if metadata is None or metadata.queue not in allowed_queues:
        raise JobExecutionFailure(
            "No worker supports this job type.", "JOB_KIND_UNSUPPORTED"
        )
    if metadata.queue == DOORS_QUEUE:
        # Discipline reads perform two attribute lookups and one object listing.
        # The parent must allow client startup in addition to all bounded runs;
        # it also fences COM calls that block inside runStr itself.
        runs = 3 if kind in {"doors.run_dxl", "compliance.apply_doors_export"} else 1
        return max(
            metadata.timeout_seconds,
            settings.DOORS_STARTUP_TIMEOUT_SECONDS + runs * settings.DOORS_RUN_TIMEOUT_SECONDS + 15,
        )
    return metadata.timeout_seconds
