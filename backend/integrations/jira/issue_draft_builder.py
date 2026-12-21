"""Read a verified meeting-minutes artifact for a JIRA draft or its actions."""

import json

from rest_framework.exceptions import APIException, ValidationError

from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from jobs.models import JobStatus

from .meeting_jobs import MEETING_JOB_KIND

MAX_REPORT_BYTES = 1024 * 1024


class JobOutputIntegrityError(APIException):
    """Reject reuse when a stored output no longer matches its fingerprint."""

    status_code = 409
    default_code = "JOB_OUTPUT_INTEGRITY_FAILED"
    default_detail = "The completed output failed its integrity check and cannot be reused."


def build_draft_content(job):
    report = load_draft_report(job)
    return report["summary"], report["description"]


def load_draft_report(job):
    """Load the report only for a completed, integrity-checked minutes job."""

    if (job.kind != MEETING_JOB_KIND or job.status != JobStatus.SUCCEEDED
            or not job.output_file or not job.output_sha256):
        raise ValidationError({"source_job_id": "Select a completed meeting-minutes job."})
    try:
        if job.output_file.size > MAX_REPORT_BYTES:
            raise ValidationError({"source_job_id": "The meeting report exceeds the size limit."})
        with open_verified_private_file(job.output_file, job.output_sha256) as output:
            payload = output.read(MAX_REPORT_BYTES + 1)
    except PrivateFileIntegrityError as error:
        raise JobOutputIntegrityError() from error
    except (OSError, ValueError) as error:
        raise ValidationError({"source_job_id": "The meeting report is unavailable."}) from error

    if len(payload) > MAX_REPORT_BYTES:
        raise ValidationError({"source_job_id": "The meeting report exceeds the size limit."})
    try:
        report = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValidationError({"source_job_id": "The meeting report is invalid."}) from error
    if not (
        isinstance(report, dict)
        and isinstance(report.get("summary"), str)
        and isinstance(report.get("description"), str)
        and isinstance(report.get("actions"), list)
    ):
        raise ValidationError({"source_job_id": "The meeting report is invalid."})
    return report
