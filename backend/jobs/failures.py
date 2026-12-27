"""Classify unexpected worker exceptions without copying exception text or filenames."""

import errno
from subprocess import TimeoutExpired
from zipfile import BadZipFile

from django.db import DatabaseError
from requests.exceptions import RequestException, Timeout

from .contracts import JobExecutionFailure, JobExecutionUncertain


_MESSAGES = {
    "JOB_STORAGE_FULL": "The worker ran out of disk space while processing this job.",
    "JOB_MEMORY_EXHAUSTED": "The worker ran out of memory while processing this job.",
    "JOB_FILE_MISSING": "The worker could not find a file or program required for this job.",
    "JOB_ACCESS_DENIED": "The worker lacks permission to access a resource required for this job.",
    "JOB_CONNECTION_FAILED": "The worker could not complete a request to a service needed for this job.",
    "JOB_OPERATION_TIMEOUT": "An operation timed out while the worker was processing this job.",
    "JOB_DATABASE_ERROR": "The worker could not complete a database operation for this job.",
    "JOB_ARCHIVE_INVALID": "The worker could not open the document archive or verify its contents.",
    "JOB_FILE_IO_ERROR": "The worker could not read or write the files needed for this job.",
    "JOB_OUTPUT_SAVE_FAILED": "The worker produced a result but could not save it for download.",
    "JOB_EXECUTOR_START_FAILED": "The worker could not start the process needed to run this job.",
    "JOB_EXECUTOR_CRASHED": "The job process stopped before returning a result to the worker.",
    "JOB_EXECUTOR_STOP_FAILED": "The job process did not stop safely, so its result was withheld.",
    "JOB_EXECUTION_TIMEOUT": "The job exceeded its execution time limit.",
    "JOB_WORKER_STOPPED": "The worker shut down before the job finished.",
    "JOB_EXECUTION_FAILED": "The worker stopped while processing this job, before returning a result.",
}

_CAUSES = (
    (MemoryError, "JOB_MEMORY_EXHAUSTED"),
    (DatabaseError, "JOB_DATABASE_ERROR"),
    ((TimeoutError, TimeoutExpired, Timeout), "JOB_OPERATION_TIMEOUT"),
    ((ConnectionError, RequestException), "JOB_CONNECTION_FAILED"),
    (PermissionError, "JOB_ACCESS_DENIED"),
    (BadZipFile, "JOB_ARCHIVE_INVALID"),
)


def worker_failure_code(error, stage="executor"):
    """Return a bounded code for an unexpected error in either worker process."""

    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return "JOB_STORAGE_FULL"
    if isinstance(error, OSError) and error.errno == errno.ENOMEM:
        return "JOB_MEMORY_EXHAUSTED"
    for error_types, code in _CAUSES:
        if isinstance(error, error_types):
            return code
    if stage == "artifact_publication":
        return "JOB_OUTPUT_SAVE_FAILED"
    if isinstance(error, FileNotFoundError):
        return "JOB_FILE_MISSING"
    if stage == "startup":
        return "JOB_EXECUTOR_START_FAILED"
    if isinstance(error, OSError):
        return "JOB_FILE_IO_ERROR"
    return "JOB_EXECUTION_FAILED"


def worker_failure(code, *, external_write):
    """Only allow known public messages, even if a child reports an invalid code."""

    if not isinstance(code, str) or code not in _MESSAGES:
        code = "JOB_EXECUTOR_CRASHED"
    message = _MESSAGES[code]
    if external_write:
        return JobExecutionUncertain(f"{message} The external change could not be confirmed.")
    return JobExecutionFailure(message, code, retryable=code != "JOB_ARCHIVE_INVALID")
