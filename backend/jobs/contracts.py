from dataclasses import dataclass
from pathlib import Path


class JobCancelled(Exception):
    """Signal cooperative cancellation without exposing internal errors."""


class JobLeaseLost(Exception):
    """Stop an executor whose claim is no longer allowed to publish state."""


def safe_batch_counts(value):
    """Allow only aggregate item counts through the failure and reconciliation paths."""
    fields = {"confirmed_count", "failed_count", "uncertain_count"}
    if not isinstance(value, dict) or value.keys() != fields:
        return None
    if not all(type(n) is int and 0 <= n <= 2_147_483_647 for n in value.values()):
        return None
    return dict(value) if any(value.values()) else None


class JobExecutionFailure(Exception):
    """Represent a sanitized worker failure with a stable code."""

    def __init__(self, message, code="JOB_EXECUTION_FAILED", retryable=False, *, batch_counts=None):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.batch_counts = batch_counts


class JobExecutionUncertain(Exception):
    """Stop automatic retries when an external write may have been committed."""

    def __init__(self, message="Confirm the external system state before continuing.", *, batch_counts=None):
        super().__init__(message)
        self.code = "RECONCILIATION_REQUIRED"
        self.batch_counts = batch_counts


@dataclass(frozen=True)
class JobExecutionResult:
    """Describe a completed artifact produced by a job executor."""

    path: Path
    filename: str
    message: str = "Completed successfully."
    summary: dict | None = None
