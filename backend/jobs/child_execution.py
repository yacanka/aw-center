"""Model-backed execution inside a Django-initialized disposable process."""

from django.db import connections

from .contracts import JobCancelled, JobExecutionFailure, JobExecutionUncertain, JobLeaseLost, safe_batch_counts
from .execution import bind_execution
from .failures import worker_failure_code
from .models import Job


def execute_in_child(job_id, kind, resolve_executor, connection):
    """Run one allowlisted executor and send only a bounded result envelope."""

    connections.close_all()
    failure_stage = "startup"
    try:
        job = Job.objects.get(pk=job_id)
        with bind_execution(job):
            connection.send({"outcome": "ready"})
            executor = resolve_executor(kind)
            failure_stage = "executor"
            result = executor(job)
        connection.send(
            {
                "outcome": "succeeded",
                "result": {
                    "path": str(result.path),
                    "filename": result.filename,
                    "message": result.message,
                    "summary": result.summary,
                },
            }
        )
    except JobCancelled:
        connection.send({"outcome": "cancelled"})
    except JobLeaseLost:
        connection.send({"outcome": "lease_lost"})
    except (JobExecutionFailure, JobExecutionUncertain) as error:
        envelope = {
            "outcome": "failed" if isinstance(error, JobExecutionFailure) else "uncertain",
            "message": str(error),
            "code": error.code,
        }
        if isinstance(error, JobExecutionFailure):
            envelope["retryable"] = error.retryable
        if counts := safe_batch_counts(error.batch_counts):
            envelope["batch_counts"] = counts
        connection.send(envelope)
    except BaseException as error:
        connection.send({
            "outcome": "unhandled",
            "error_type": type(error).__name__,
            "code": worker_failure_code(error, failure_stage),
        })
    finally:
        connection.close()
        connections.close_all()
