"""Durable job claiming, dispatch, fenced publication, and lease recovery."""

import logging
import multiprocessing
import sys
from pathlib import Path
from time import monotonic
from uuid import uuid4

from django.conf import settings
from django.db import connections, transaction
from django.utils import timezone

from .contracts import (
    JobCancelled,
    JobExecutionFailure,
    JobExecutionUncertain,
    JobLeaseLost,
    safe_batch_counts,
)
from .artifacts import (
    discard_staged_job_output,
    publish_staged_job_output,
    remove_temporary_artifact,
    stage_job_output,
)
from .execution import (
    ExecutionHeartbeat,
    bind_execution,
    cancellation_requested,
    current_execution_lease,
    execution_status,
    lease_deadline,
    lease_duration,
    lock_active_execution,
    touch_worker,
    update_progress,
)
from .failures import worker_failure, worker_failure_code
from .models import Job, JobStatus
from .process_bootstrap import bootstrap_executor_process
from .process_tree import ExecutorProcessTree
from .scratch import create_execution_scratch, remove_execution_scratch
from .services import record_event, set_job_state

logger = logging.getLogger(__name__)

CHILD_POLL_SECONDS = 0.1

__all__ = ["claim_next_job", "execute_claimed_job", "recover_expired_jobs", "update_progress"]


def claim_next_job(worker_id, eligible_kinds=None):
    """Atomically lease the oldest queued job to one unique execution claim."""

    recover_expired_jobs()
    return _claim_queued_job(worker_id, eligible_kinds)


def claim_specific_job(worker_id, job_id, kind):
    """Claim only a designated new job; leave unrelated work and leases untouched."""
    if not job_id:
        raise ValueError("A specific job ID is required.")
    return _claim_queued_job(worker_id, (kind,), job_id)


def _claim_queued_job(worker_id, eligible_kinds, job_id=None):
    if eligible_kinds is not None and not eligible_kinds:
        touch_worker(worker_id)
        return None
    with transaction.atomic():
        jobs = Job.objects.select_for_update().filter(status=JobStatus.QUEUED)
        if job_id is not None:
            jobs = jobs.filter(pk=job_id)
        if eligible_kinds is not None:
            jobs = jobs.filter(kind__in=tuple(eligible_kinds))
        job = jobs.order_by("created_at").first()
        if not job:
            touch_worker(worker_id)
            return None
        job.status = JobStatus.RUNNING
        job.started_at = job.started_at or timezone.now()
        job.worker_id = worker_id
        job.execution_token = uuid4()
        job.lease_expires_at = lease_deadline()
        job.message = "Worker started the job."
        job.save()
        record_event(job, job.message)
        touch_worker(worker_id, job)
    logger.info(
        "Job claim started",
        extra={
            "event": "job_started",
            "job_id": str(job.id),
            "job_kind": job.kind,
            "attempt": job.attempt,
            "worker_id": job.worker_id,
            "execution_id": str(job.execution_token),
            "request_id": job.request_id or "-",
        },
    )
    return job


def execute_claimed_job(
    job,
    resolve_executor,
    *,
    timeout_seconds=None,
    isolate=False,
    stop_requested=None,
    prepare_executor=None,
):
    """Dispatch a claim, monitor optional shutdown intent, and fence terminal state."""

    result = None
    failure_stage = "startup"
    with bind_execution(job) as lease:
        heartbeat = ExecutionHeartbeat(lease)
        child = None
        try:
            check_worker_shutdown(job, stop_requested)
            if prepare_executor is not None:
                if cancellation_requested(job.id):
                    raise JobCancelled()
                prepare_executor()
            if isolate:
                child = start_executor_process(job, resolve_executor)
                await_executor_ready(job, lease, child, stop_requested=stop_requested)
                heartbeat.start()
                failure_stage = "executor"
                result = await_executor_process(
                    job,
                    lease,
                    child,
                    execution_timeout(timeout_seconds),
                    stop_requested=stop_requested,
                )
                # No descendant may keep writing an artifact while the parent
                # verifies its digest and publishes it under the execution fence.
                stop_executor_process(child)
                if not child.tree.wait_for_exit():
                    raise worker_failure(
                        "JOB_EXECUTOR_STOP_FAILED", external_write=job.reconcile_on_lease_loss
                    )
            else:
                heartbeat.start()
                executor = resolve_executor(job.kind)
                failure_stage = "executor"
                result = executor(job)
            if cancellation_requested(job.id) and not job.reconcile_on_lease_loss:
                raise JobCancelled()
            failure_stage = "artifact_publication"
            persist_result(
                job.id,
                result,
                allow_cancel_requested=job.reconcile_on_lease_loss,
            )
        except JobLeaseLost:
            stop_executor_process(child)
            log_lost_claim(job)
        except JobCancelled:
            stop_executor_process(child)
            if job.reconcile_on_lease_loss:
                publish_terminal(
                    mark_reconciliation_required,
                    job,
                    "Confirm the external system state before submitting another write.",
                    "RECONCILIATION_REQUIRED",
                )
            else:
                publish_terminal(mark_cancelled, job)
        except JobExecutionUncertain as error:
            stop_executor_process(child)
            publish_terminal(mark_reconciliation_required, job, str(error), error.code, error.batch_counts)
        except JobExecutionFailure as error:
            stop_executor_process(child)
            if external_write_cancel_requested(job):
                publish_terminal(
                    mark_reconciliation_required,
                    job,
                    "Confirm the external system state before submitting another write.",
                    "RECONCILIATION_REQUIRED",
                )
            else:
                publish_terminal(mark_failed, job, str(error), error.code, error.retryable, error.batch_counts)
        except Exception as error:
            stop_executor_process(child)
            logger.error(
                "Unhandled job failure: %s",
                type(error).__name__,
                extra={
                    "job_id": str(job.id),
                    "error_type": type(error).__name__,
                    "failure_stage": failure_stage,
                },
            )
            failure = worker_failure(
                worker_failure_code(error, failure_stage),
                external_write=job.reconcile_on_lease_loss,
            )
            if isinstance(failure, JobExecutionUncertain):
                publish_terminal(mark_reconciliation_required, job, str(failure), failure.code)
            else:
                publish_terminal(mark_failed, job, str(failure), failure.code, failure.retryable)
        finally:
            heartbeat.stop()
            close_executor_process(child)
            if result and result.path.exists():
                remove_temporary_artifact(result.path)


def start_executor_process(job, resolve_executor):
    """Start one isolated executor using the platform's safe process method."""

    # macOS system libraries can start threads; forking their initialized
    # Objective-C runtime can abort a later executor before it reaches Django.
    method = "spawn" if sys.platform in {"win32", "darwin"} else "fork"
    try:
        context = multiprocessing.get_context(method)
    except ValueError as error:
        raise JobExecutionFailure(
            "This worker platform cannot isolate job executors.",
            "JOB_ISOLATION_UNAVAILABLE",
        ) from error
    serialized_resolver = resolver_path(resolve_executor)
    parent_connection, child_connection = context.Pipe(duplex=False)
    start_gate = context.Event()
    connections.close_all()
    scratch_directory = None
    process = None
    tree = None
    try:
        scratch_directory = create_execution_scratch(job)
        process = context.Process(
            target=bootstrap_executor_process,
            args=(
                job.id, job.kind, serialized_resolver, child_connection,
                start_gate, str(scratch_directory),
            ),
            name=f"job-executor-{str(job.id)[:8]}",
            daemon=False,
        )
        process.start()
        tree = ExecutorProcessTree(process)
        start_gate.set()
    except Exception:
        if tree is not None:
            tree.terminate()
            tree.kill()
        if process is not None and process.pid is not None:
            process.terminate()
            process.join(timeout=5)
            if process.is_alive():
                process.kill()
                process.join(timeout=5)
            process.close()
        parent_connection.close()
        child_connection.close()
        stopped = tree is None or tree.wait_for_exit()
        if tree is not None:
            tree.close()
        if stopped:
            remove_execution_scratch(scratch_directory)
        raise
    child_connection.close()
    connections.close_all()
    return ExecutorProcess(process, parent_connection, tree, start_gate, scratch_directory)


def resolver_path(resolve_executor):
    """Return a spawn-safe reference to one trusted module-level resolver."""

    module_name = getattr(resolve_executor, "__module__", "")
    qualified_name = getattr(resolve_executor, "__qualname__", "")
    if not module_name or not qualified_name or "<locals>" in qualified_name:
        raise JobExecutionFailure(
            "The isolated executor could not start.",
            "JOB_EXECUTOR_START_FAILED",
            True,
        )
    return module_name, qualified_name


class ExecutorProcess:
    """Hold the isolated executor process and its one-way result channel."""

    def __init__(self, process, connection, tree=None, start_gate=None, scratch_directory=None):
        self.process = process
        self.connection = connection
        self.tree = tree
        # Keep spawn's named semaphore alive until the child has unpickled it.
        self.start_gate = start_gate
        self.scratch_directory = scratch_directory


def await_executor_ready(job, lease, child, *, stop_requested=None):
    """Wait for the child to open its own DB connection before parent heartbeats."""

    deadline = monotonic() + min(10.0, lease_duration().total_seconds() / 2)
    while monotonic() < deadline:
        check_worker_shutdown(job, stop_requested)
        envelope = receive_child_result(job, child, CHILD_POLL_SECONDS, startup=True)
        if envelope is not None:
            if isinstance(envelope, dict) and envelope.get("outcome") == "ready":
                return
            decode_child_outcome(job, lease, envelope)
        if not child.process.is_alive():
            envelope = receive_child_result(job, child, 0, startup=True)
            if envelope is not None:
                decode_child_outcome(job, lease, envelope)
            break
    stop_executor_process(child)
    raise worker_failure(
        "JOB_EXECUTOR_START_FAILED", external_write=job.reconcile_on_lease_loss
    )


def receive_child_result(job, child, timeout, *, startup=False):
    """Distinguish a closed worker pipe from an executor's own network errors."""

    try:
        if not child.connection.poll(timeout):
            return None
        return child.connection.recv() or {}
    except (EOFError, OSError) as error:
        code = "JOB_EXECUTOR_START_FAILED" if startup else "JOB_EXECUTOR_CRASHED"
        raise worker_failure(code, external_write=job.reconcile_on_lease_loss) from error


def await_executor_process(job, lease, child, timeout_seconds, *, stop_requested=None):
    """Monitor an executor while the parent owns heartbeat, cancellation, and timeout."""

    deadline = monotonic() + timeout_seconds
    while True:
        check_worker_shutdown(job, stop_requested)
        envelope = receive_child_result(job, child, CHILD_POLL_SECONDS)
        if envelope is not None:
            child.process.join(timeout=1)
            return decode_child_outcome(job, lease, envelope)
        if not child.process.is_alive():
            child.process.join(timeout=1)
            envelope = receive_child_result(job, child, 0)
            if envelope is not None:
                return decode_child_outcome(job, lease, envelope)
            raise worker_failure(
                "JOB_EXECUTOR_CRASHED", external_write=job.reconcile_on_lease_loss
            )
        status = execution_status(lease)
        if status == JobStatus.CANCEL_REQUESTED and not job.reconcile_on_lease_loss:
            stop_executor_process(child)
            raise JobCancelled()
        if monotonic() >= deadline:
            stop_executor_process(child)
            raise worker_failure(
                "JOB_EXECUTION_TIMEOUT", external_write=job.reconcile_on_lease_loss
            )


def check_worker_shutdown(job, stop_requested):
    """Use existing cleanup and fencing paths when the owning worker is stopped."""

    if stop_requested is None or not stop_requested():
        return
    raise worker_failure("JOB_WORKER_STOPPED", external_write=job.reconcile_on_lease_loss)


def decode_child_outcome(job, lease, envelope):
    """Convert a child envelope into the existing sanitized executor contracts."""

    outcome = envelope.get("outcome") if isinstance(envelope, dict) else ""
    if outcome == "startup_failed":
        logger.error(
            "Isolated executor bootstrap failed: %s",
            str(envelope.get("error_type") or "UnknownError"),
            extra={"job_id": str(job.id)},
        )
        raise JobExecutionFailure(
            "The isolated executor could not start.",
            "JOB_EXECUTOR_START_FAILED",
            True,
        )
    if outcome == "succeeded":
        payload = envelope.get("result") or {}
        from .contracts import JobExecutionResult

        return JobExecutionResult(
            path=Path(payload.get("path", "")),
            filename=str(payload.get("filename", "")),
            message=str(payload.get("message", "Completed successfully.")),
            summary=payload.get("summary"),
        )
    if outcome == "cancelled":
        if job.reconcile_on_lease_loss:
            raise JobExecutionUncertain()
        raise JobCancelled()
    if outcome == "lease_lost":
        raise JobLeaseLost()
    if outcome == "uncertain":
        raise JobExecutionUncertain(str(envelope.get("message") or ""), batch_counts=envelope.get("batch_counts"))
    if outcome == "unhandled":
        raise worker_failure(envelope.get("code"), external_write=job.reconcile_on_lease_loss)
    if outcome == "failed":
        if job.reconcile_on_lease_loss and execution_status(lease) == JobStatus.CANCEL_REQUESTED:
            raise JobExecutionUncertain()
        raise JobExecutionFailure(
            str(envelope.get("message") or "The executor failed."),
            str(envelope.get("code") or "JOB_EXECUTION_FAILED"),
            bool(envelope.get("retryable", False)),
            batch_counts=envelope.get("batch_counts"),
        )
    raise worker_failure("JOB_EXECUTOR_CRASHED", external_write=job.reconcile_on_lease_loss)


def stop_executor_process(child):
    """Terminate and reap an executor without leaving an orphan process."""

    if child is None:
        return
    # Reap an already crashed group leader before signalling its descendants;
    # macOS reports EPERM for a group containing only an unreaped zombie.
    child.process.join(timeout=0)
    tree = getattr(child, "tree", None)
    signalled = tree.terminate() if tree is not None else False
    if not signalled and child.process.is_alive():
        child.process.terminate()
    child.process.join(timeout=5)
    # Descendants may ignore SIGTERM or outlive an already-exited executor.
    if tree is not None:
        tree.kill()
    if child.process.is_alive() and hasattr(child.process, "kill"):
        child.process.kill()
        child.process.join(timeout=5)


def close_executor_process(child):
    """Close parent process resources after normal or forced completion."""

    if child is None:
        return
    stop_executor_process(child)
    tree = getattr(child, "tree", None)
    stopped = tree is None or tree.wait_for_exit()
    if tree is not None:
        child.tree.close()
    child.connection.close()
    try:
        child.process.close()
    except ValueError:
        pass
    if stopped:
        remove_execution_scratch(getattr(child, "scratch_directory", None))


def execution_timeout(value):
    """Validate a composition-provided catalog timeout with a safe upper bound."""

    if value is None:
        value = getattr(settings, "JOB_EXECUTION_TIMEOUT_SECONDS", 900)
    try:
        seconds = float(value)
    except (TypeError, ValueError) as error:
        raise JobExecutionFailure(
            "The executor timeout is invalid.", "JOB_TIMEOUT_INVALID"
        ) from error
    if seconds <= 0 or seconds > 86400:
        raise JobExecutionFailure(
            "The executor timeout is invalid.", "JOB_TIMEOUT_INVALID"
        )
    return seconds


def external_write_cancel_requested(job):
    """Return cancellation intent only when an external-write claim remains current."""

    if not job.reconcile_on_lease_loss:
        return False
    try:
        return cancellation_requested(job.id)
    except JobLeaseLost:
        return True


def publish_terminal(callback, job, *args):
    """Ignore a terminal transition when recovery has replaced the claim."""

    try:
        callback(job.id, *args)
    except JobLeaseLost:
        log_lost_claim(job)


def log_lost_claim(job):
    """Record a bounded operational signal without exposing executor details."""

    logger.warning(
        "Discarded publication from a stale job claim",
        extra={"job_id": str(job.id), "worker_id": job.worker_id},
    )


def persist_result(job_id, result, *, allow_cancel_requested=False):
    """Stage, fence, and atomically publish one owned result artifact."""

    lease = current_execution_lease(job_id)
    staged = None
    published = False
    try:
        validate_result_artifact(result.path)
        with transaction.atomic():
            job = lock_active_execution(
                lease, allow_cancel_requested=allow_cancel_requested
            )
        with result.path.open("rb") as source:
            staged = stage_job_output(job, result.filename, source)
        with transaction.atomic():
            job = lock_active_execution(
                lease, allow_cancel_requested=allow_cancel_requested
            )
            publish_staged_job_output(staged)
            published = True
            job.output_file = staged.final_name
            job.output_sha256 = staged.digest
            job.output_name = result.filename
            job.result_summary = result.summary or {}
            set_job_state(job, JobStatus.SUCCEEDED, 100, result.message)
    except Exception:
        try:
            discard_staged_job_output(staged, published=published)
        except Exception as cleanup_error:
            logger.error(
                "Failed to remove an unpublished job artifact",
                extra={
                    "job_id": str(job_id),
                    "error_type": type(cleanup_error).__name__,
                },
            )
        raise
    finally:
        remove_temporary_artifact(result.path)


def validate_result_artifact(path):
    """Reject absent, empty, or oversized executor output."""

    try:
        size = path.stat().st_size
    except FileNotFoundError as error:
        raise JobExecutionFailure(
            "The worker finished processing but produced no output file.", "JOB_OUTPUT_EMPTY"
        ) from error
    if size == 0:
        raise JobExecutionFailure(
            "The worker produced an empty file, so no result is available.", "JOB_OUTPUT_EMPTY"
        )
    if size > settings.JOB_MAX_OUTPUT_BYTES:
        raise JobExecutionFailure(
            "Generated output exceeds the safety limit.", "JOB_OUTPUT_TOO_LARGE"
        )


def mark_cancelled(job_id):
    """CAS-persist a cooperative cancellation terminal state."""

    lease = current_execution_lease(job_id)
    with transaction.atomic():
        job = lock_active_execution(lease, allow_cancel_requested=True)
        set_job_state(job, JobStatus.CANCELLED, job.progress, "Job cancelled.", "JOB_CANCELLED")


def mark_failed(job_id, message, code, retryable=False, batch_counts=None):
    """CAS-persist a sanitized terminal failure."""

    lease = current_execution_lease(job_id)
    with transaction.atomic():
        job = lock_active_execution(lease, allow_cancel_requested=True)
        if job.status == JobStatus.CANCEL_REQUESTED:
            set_job_state(
                job, JobStatus.CANCELLED, job.progress, "Job cancelled.", "JOB_CANCELLED"
            )
            return
        job.retryable = retryable
        if counts := safe_batch_counts(batch_counts):
            job.result_summary = counts
        set_job_state(job, JobStatus.FAILED, job.progress, message, code)


def mark_reconciliation_required(job_id, message, code, batch_counts=None):
    """Persist an ambiguous external-write outcome without allowing retries."""

    lease = current_execution_lease(job_id)
    with transaction.atomic():
        job = lock_active_execution(lease, allow_cancel_requested=True)
        job.retryable = False
        if counts := safe_batch_counts(batch_counts):
            job.result_summary = counts
        set_job_state(
            job,
            JobStatus.RECONCILIATION_REQUIRED,
            job.progress,
            message,
            code,
        )


def recover_expired_jobs():
    """Requeue jobs abandoned after a worker lease expired."""

    statuses = [JobStatus.RUNNING, JobStatus.CANCEL_REQUESTED]
    job_ids = Job.objects.filter(
        status__in=statuses, lease_expires_at__lt=timezone.now()
    ).values_list("id", flat=True)[:100]
    for job_id in list(job_ids):
        recover_expired_job(job_id)


def recover_expired_job(job_id):
    """Recover one expired claim under a row lock and invalidate its token."""

    with transaction.atomic():
        try:
            job = Job.objects.select_for_update().get(pk=job_id)
        except Job.DoesNotExist:
            return
        if job.status not in {JobStatus.RUNNING, JobStatus.CANCEL_REQUESTED}:
            return
        if not job.lease_expires_at or job.lease_expires_at >= timezone.now():
            return
        if job.status == JobStatus.CANCEL_REQUESTED and job.reconcile_on_lease_loss:
            job.retryable = False
            set_job_state(
                job,
                JobStatus.RECONCILIATION_REQUIRED,
                job.progress,
                "Confirm the external system state before submitting another write.",
                "RECONCILIATION_REQUIRED",
            )
        elif job.status == JobStatus.CANCEL_REQUESTED:
            set_job_state(job, JobStatus.CANCELLED, job.progress, "Job cancelled.", "JOB_CANCELLED")
        elif job.reconcile_on_lease_loss:
            job.retryable = False
            set_job_state(
                job,
                JobStatus.RECONCILIATION_REQUIRED,
                job.progress,
                "Confirm the external system state before submitting another write.",
                "RECONCILIATION_REQUIRED",
            )
        elif job.attempt >= job.max_attempts:
            set_job_state(
                job,
                JobStatus.FAILED,
                job.progress,
                "Worker lease expired.",
                "JOB_LEASE_EXPIRED",
            )
        else:
            job.attempt += 1
            job.lease_expires_at = None
            job.worker_id = ""
            job.execution_token = None
            set_job_state(
                job, JobStatus.QUEUED, job.progress, "Recovered after worker interruption."
            )
