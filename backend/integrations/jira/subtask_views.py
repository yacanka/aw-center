"""Authenticated HTTP surface for credential-free JIRA subtask workflows."""

import json
from datetime import date, datetime
from zipfile import BadZipFile

from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import error_response
from awcenter.file_security import EXCEL_POLICY, validate_request_upload
from integrations.jira.sessions import JiraSessionError
from jobs.api import job_creation_response
from jobs.contracts import JobExecutionFailure

from .permissions import MINUTES, SUBTASKS, application_access
from .failures import JIRA_READ_ERRORS, jira_status_code
from .session_http import jira_read_error_response, jira_session_error_response, reject_jira_credentials
from .document_snapshot import DccSnapshotError
from .subtask_contracts import inspect_subtask_target, validate_item_field_contract
from .subtask_jobs import enqueue_subtask_batch, enqueue_subtask_resume
from .subtask_serializers import (
    MAX_SUBTASKS_PER_BATCH,
    SubtaskBatchSerializer,
    SubtaskTargetSerializer,
    SubtaskFieldInspectionSerializer,
    SubtaskWorkbookSerializer,
)

MAX_WORKBOOK_COLUMNS = 100


class WorkbookRowsInvalid(ValidationError):
    """Report only source positions, never the submitted cell values."""

    def __init__(self, issues):
        self.locations = {"row_count": len({issue["row"] for issue in issues}), "issues": issues[:20]}
        super().__init__("Check the indicated rows in the first worksheet.")


class WorkbookSource:
    """Keep physical positions outside the serialized batch and job input."""

    def __init__(self, mapping):
        self.columns = {item["field"]: item["column"] for item in mapping}
        self.rows = []
        self.issues = {}

    def record(self, row, column, reason):
        # A rejected value may look empty to later validators. Preserve the first cause.
        self.issues.setdefault((row, column), {"row": row, "column": column, "reason": reason})

    def add(self, index, field, reason):
        column = self.columns.get("duedate" if field == "due_date" else field)
        if column is not None and 1 <= index <= len(self.rows):
            self.record(self.rows[index - 1], column, reason)

    def check(self):
        if self.issues:
            raise WorkbookRowsInvalid(sorted(self.issues.values(), key=lambda issue: issue["row"]))

    def check_serializer(self, errors):
        # DRF can return sparse zero-based indices or a list with empty rows.
        entries = errors.get("items", [])
        indexed = entries.items() if isinstance(entries, dict) else enumerate(entries)
        for offset, fields in indexed:
            if not isinstance(fields, dict) or not str(offset).isdecimal():
                continue
            for field, messages in fields.items():
                code = getattr(messages[0], "code", "") if isinstance(messages, list) and messages else ""
                self.add(int(offset) + 1, field, "required" if code in ("required", "blank", "null") else "invalid")
        self.check()


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(SUBTASKS)])
@reject_jira_credentials
def inspect_subtask_fields(request):
    """Return the live, sanitized subtask create contract for one parent issue."""

    serializer = SubtaskFieldInspectionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        _connector, issue_key, _projects, metadata = inspect_subtask_target(
            request.user, serializer.validated_data["issue"],
            include_summary=serializer.validated_data["include_summary"],
        )
    except JiraSessionError as error:
        return jira_session_error_response(error)
    except DccSnapshotError as error:
        return error_response(str(error), error.code, response_status=error.response_status)
    except JIRA_READ_ERRORS as error:
        if jira_status_code(error) == 401:
            return error_response("Jira rejected the connected account.", "JIRA_SESSION_INVALID", response_status=409)
        return jira_read_error_response(error, "load the JIRA subtask fields", "JIRA_SUBTASK_FIELDS_UNAVAILABLE")
    return Response({"issue": issue_key, "fields": metadata})


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(SUBTASKS)])
@reject_jira_credentials
def inspect_subtask_workbook(request):
    """Return bounded first-sheet column names without retaining the workbook."""

    target = SubtaskTargetSerializer(data=request.data)
    target.is_valid(raise_exception=True)
    try:
        inspect_subtask_target(request.user, target.validated_data["issue"], include_summary=True)
    except JiraSessionError as error:
        return jira_session_error_response(error)
    except DccSnapshotError as error:
        return error_response(str(error), error.code, response_status=error.response_status)
    except JIRA_READ_ERRORS as error:
        return jira_read_error_response(
            error, "check the parent issue before reading the workbook", "JIRA_SUBTASK_PREFLIGHT_UNAVAILABLE",
        )
    workbook = validate_request_upload(request, "file", EXCEL_POLICY)
    columns = workbook_columns(workbook)
    return Response({"columns": columns})


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(SUBTASKS)])
@reject_jira_credentials
def create_subtask_job(request):
    """Validate a manual or workbook batch and enqueue one external-write job."""

    try:
        target = SubtaskTargetSerializer(data=request.data)
        target.is_valid(raise_exception=True)
        is_workbook = request.FILES.get("file") is not None
        _connector, issue_key, projects, metadata = inspect_subtask_target(
            request.user, target.validated_data["issue"], include_summary=is_workbook,
        )
        _serializer, items = parse_subtask_request(request, metadata=metadata)
        job, created = enqueue_subtask_batch(
            request.user,
            issue_key,
            projects,
            items,
            request.headers.get("Idempotency-Key", ""),
            getattr(request, "request_id", ""),
            workbook=is_workbook,
        )
    except WorkbookRowsInvalid as error:
        return error_response(
            "Some Excel rows need correction.", "JIRA_WORKBOOK_ROWS_INVALID", errors=error.locations,
        )
    except JiraSessionError as error:
        return jira_session_error_response(error)
    except DccSnapshotError as error:
        return error_response(str(error), error.code, response_status=error.response_status)
    except JIRA_READ_ERRORS as error:
        return jira_read_error_response(
            error, "check the parent issue and its JIRA subtask fields", "JIRA_SUBTASK_PREFLIGHT_UNAVAILABLE",
        )
    return job_creation_response(job, created)


@api_view(["POST"])
@permission_classes([IsAuthenticated, application_access(SUBTASKS, MINUTES)])
@reject_jira_credentials
def resume_subtask_job(request, job_id):
    """Explicitly reconcile markers and continue an interrupted subtask batch."""

    try:
        job, created = enqueue_subtask_resume(
            request.user,
            job_id,
            request.headers.get("Idempotency-Key", ""),
            getattr(request, "request_id", ""),
        )
    except JiraSessionError as error:
        return jira_session_error_response(error)
    except JobExecutionFailure as error:
        return error_response(str(error), code=error.code, response_status=409)
    return job_creation_response(job, created)


def parse_subtask_request(request, *, metadata=None):
    workbook = request.FILES.get("file")
    if workbook is None:
        serializer = SubtaskBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if metadata is not None:
            validate_item_field_contract(serializer.validated_data["items"], metadata)
        return serializer, serializer.validated_data["items"]

    validate_request_upload(request, "file", EXCEL_POLICY)
    raw_mapping = request.data.get("mapping")
    try:
        mapping = json.loads(raw_mapping) if isinstance(raw_mapping, str) else raw_mapping
    except json.JSONDecodeError as error:
        raise ValidationError({"mapping": "Enter a valid workbook mapping."}) from error
    serializer = SubtaskWorkbookSerializer(
        data={"issue": request.data.get("issue"), "mapping": mapping}
    )
    serializer.is_valid(raise_exception=True)
    mapping = serializer.validated_data["mapping"]
    source = WorkbookSource(mapping)
    raw_items = workbook_items(workbook, mapping, metadata=metadata, source=source)
    batch = SubtaskBatchSerializer(
        data={"issue": serializer.validated_data["issue"], "items": raw_items}
    )
    if not batch.is_valid():
        source.check_serializer(batch.errors)
        raise ValidationError(batch.errors)
    if metadata is not None:
        validate_item_field_contract(batch.validated_data["items"], metadata, workbook=source)
    return batch, batch.validated_data["items"]


def read_workbook_sheet(workbook, **options):
    """Read the selected columns without exposing parser exceptions or uploaded values."""
    try:
        import pandas as pd

        return pd.read_excel(workbook, **options)
    except ImportError as error:
        raise ValidationError({"file": "The Excel reader for this workbook format is missing on the server."}) from error
    except (BadZipFile, KeyError) as error:
        raise ValidationError({"file": "The Excel workbook is damaged or missing required content."}) from error
    except (ValueError, IndexError) as error:
        raise ValidationError({"file": "AW Center could not read the first worksheet. Save it in a new .xlsx file."}) from error
    except (OSError, MemoryError):
        raise
    except Exception as error:
        raise ValidationError({"file": "The first worksheet could not be read. Check that it opens in Excel."}) from error


def workbook_columns(workbook):
    frame = read_workbook_sheet(workbook, nrows=0)
    columns = [str(column).strip() for column in frame.columns]
    if not columns:
        raise ValidationError({"file": "The first worksheet has no column headers."})
    if len(columns) > MAX_WORKBOOK_COLUMNS:
        raise ValidationError({"file": f"The first worksheet exceeds {MAX_WORKBOOK_COLUMNS} columns."})
    if any(not column or len(column) > 200 for column in columns):
        raise ValidationError({"file": "Workbook column names must be 1-200 characters."})
    if len(set(columns)) != len(columns):
        raise ValidationError({"file": "Workbook column names must be unique."})
    workbook.seek(0)
    return columns


def workbook_items(workbook, mapping, *, metadata=None, source=None):
    fields = {field["id"]: field for field in metadata or []}
    if metadata is not None:
        validate_workbook_mapping(mapping, fields)
    columns = workbook_columns(workbook)
    requested_columns = [item["column"] for item in mapping]
    missing = sorted(set(requested_columns) - set(columns))
    if missing:
        raise ValidationError({"mapping": f"Workbook columns are missing: {', '.join(missing)}"})
    frame = read_workbook_sheet(
        workbook,
        dtype=object,
        usecols=[columns.index(column) for column in requested_columns],
        nrows=MAX_SUBTASKS_PER_BATCH + 1,
    )
    frame.columns = [str(column).strip() for column in frame.columns]
    if len(frame.index) > MAX_SUBTASKS_PER_BATCH:
        raise ValidationError(
            {"file": f"Use at most {MAX_SUBTASKS_PER_BATCH} workbook rows."}
        )
    field_by_column = {item["column"]: item["field"] for item in mapping}
    items = []
    for row_number, (_, row) in enumerate(frame.iterrows(), start=2):
        values = {}
        for column, key in field_by_column.items():
            try:
                values[key] = workbook_field_value(
                    row[column], fields.get(key), row_number=row_number, column=column,
                )
            except ValidationError:
                if source is None:
                    raise
                source.record(row_number, column, "invalid")
        if all(value in (None, "") for value in values.values()):
            continue
        if source is not None:
            source.rows.append(row_number)
        item = {
            "summary": values.pop("summary", ""),
            "description": values.pop("description", "") or "",
            "assignee": values.pop("assignee", "") or "",
            "due_date": workbook_due_date(values.pop("duedate", None)),
            "fields": {key: value for key, value in values.items() if value not in (None, "")},
        }
        items.append(item)
    return items



def validate_workbook_mapping(mapping, fields):
    """Never accept stale or protected mappings, including all-empty columns."""

    unknown = sorted({item["field"] for item in mapping} - fields.keys())
    if unknown:
        raise ValidationError({"mapping": "Reload JIRA fields; unavailable fields: " + ", ".join(unknown)})


def workbook_field_value(value, field, *, row_number, column):
    """Decode Excel's text cells by the live schema before bounded serialization.

    Lists use semicolon-separated values or JSON arrays; references may use bounded
    JSON objects. Ordinary text is never interpreted as JSON or split on delimiters.
    """

    if field is None:
        return workbook_value(value)
    schema = field.get("schema") or {}
    field_type = schema.get("type")
    try:
        if isinstance(value, (datetime, date)) and field_type == "datetime":
            # Excel dates have no timezone. Require an explicit offset in text cells.
            raise ValueError("Use ISO date-time text including a timezone, e.g. 2026-09-22T10:00:00+03:00.")
        value = workbook_value(value)
        if value in (None, ""):
            return value
        if field_type == "array":
            value = workbook_list_value(value)
            if schema.get("items") == "date":
                value = [workbook_due_date(item) for item in value]
            return value
        if field_type == "date":
            return workbook_due_date(value)
        if field_type not in {"string", "number", "integer", "float", "double", "boolean", "datetime"}:
            if isinstance(value, str) and value.startswith("{"):
                return json.loads(value)
        return value
    except (ValueError, ValidationError) as error:
        raise ValidationError({"file": f"Excel row {row_number}, column '{column}' ({field['name']}): invalid {field_type} value."}) from error


def workbook_list_value(value):
    if isinstance(value, str):
        if value.startswith("["):
            parsed = json.loads(value)
            if not isinstance(parsed, list):
                raise ValueError("Use a JSON array.")
            return parsed
        return [item.strip() for item in value.split(";") if item.strip()]
    return [value]

def workbook_due_date(value):
    """Preserve the original Excel generator's day-first date formats."""

    if value in (None, ""):
        return None
    for date_format in (
        "%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y",
        "%d %m %Y", "%d %B %Y", "%d %b %Y",
    ):
        try:
            return datetime.strptime(str(value), date_format).date().isoformat()
        except ValueError:
            continue
    # Invalid dates must be reported, not silently dropped from the user's subtask.
    raise ValidationError({"file": "A Due Date cell contains an unsupported date."})


def workbook_value(value):
    try:
        import pandas as pd

        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (datetime, date)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return value
    return str(value).strip()
