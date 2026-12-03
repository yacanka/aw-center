"""Preview/confirm workbook imports bound to document UUID and version."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from orgs.models import normalize_panel_name

from awcenter.spreadsheet_security import SpreadsheetLimitError, validate_worksheet_bounds

from .compdoc_import import (
    HeaderMappingResult,
    HEADER_SCAN_ROWS,
    REQUIRED_IMPORT_FIELDS,
    build_mapping_preview,
    choose_header_row,
    get_missing_required_fields,
    normalize_header,
)
from .compdoc_workflow import parse_workflow_date
from .status_catalog import normalize_status, ensure_status, lock_status_project
from .identity import compatible_identity, document_identity, identity_value
from .import_panels import ImportPanels, SourcePanels, apply_panel_changes
from .models import ComplianceDocument, CoverPage, DocumentStatus, ImportAudit, WorkflowEvent
from .panel_assignments import document_panel_data, with_document_panels
from .serializers import ComplianceDocumentSerializer
from .services import (
    VersionConflict,
    require_tracking_panel_compatibility,
    transition_document,
    update_document,
)


CONFIRMATION_SALT = "awcenter.compliance-import.v3"
MAX_IMPORT_COLUMNS = 100
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
IMPORT_FIELDS = {
    "id",
    "document_name",
    "panel",
    "panel_assignments",
    "ata",
    "signature_panel",
    "responsible",
    "cat",
    "moc",
    "mom_no",
    "cover_page_no",
    "cover_page_issue",
    "document_no",
    "document_issue",
    "requirements",
    "status",
    "effective_date",
    "target_date",
    "revised_target_date",
    "release_date",
    "notes",
}
MODEL_FIELDS = {
    "document_name",
    "signature_panel",
    "responsible",
    "cat",
    "moc",
    "mom_no",
    "document_no",
    "document_issue",
    "requirements",
    "notes",
}
LIST_FIELDS = {"signature_panel", "requirements"}


@dataclass(frozen=True, slots=True)
class PlannedWorkflowEvent:
    status: str
    effective_date: date


@dataclass(frozen=True, slots=True)
class PlannedRow:
    row_number: int
    payload: dict
    workflow_events: tuple[PlannedWorkflowEvent, ...]
    target: ComplianceDocument | None
    action: str
    panel_state: dict | None
    status_value: str
    status_label: str


@dataclass(frozen=True, slots=True)
class ImportPlan:
    rows: tuple[PlannedRow, ...]
    errors: tuple[dict, ...]
    mapping: dict
    panel_changes: tuple[dict, ...] = ()
    panel_snapshot: tuple[dict, ...] = ()
    status_changes: tuple[dict, ...] = ()
    unknown_status_rows: tuple[int, ...] = ()
    warnings: tuple[dict, ...] = ()

    @property
    def counts(self):
        counts = Counter(row.action for row in self.rows)
        return {
            "created_count": counts["create"],
            "updated_count": counts["update"],
            "unchanged_count": counts["unchanged"],
            "rejected_count": len(self.errors),
        }


def hash_upload(uploaded_file) -> str:
    digest = hashlib.sha256()
    uploaded_file.seek(0)
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
    uploaded_file.seek(0)
    return digest.hexdigest()


def parse_excel_mapping(request):
    """Read optional explicit column links from multipart requests."""
    raw = request.data.get("mapping")
    if raw is None:
        return None
    try:
        mapping = json.loads(raw)
    except (TypeError, ValueError) as error:
        raise ValidationError({"mapping": "Use a JSON object of column-to-field links."}) from error
    if not isinstance(mapping, dict) or any(
        not isinstance(source, str)
        or not isinstance(target, str)
        or target not in IMPORT_FIELDS
        for source, target in mapping.items()
    ):
        raise ValidationError({"mapping": "Use supported import fields."})
    if len(set(mapping.values())) != len(mapping):
        raise ValidationError({"mapping": "Each field can be linked only once."})
    return mapping


def read_workbook(uploaded_file, *, column_mapping=None):
    """Parse the bounded source once, before acquiring any import write lock."""
    import pandas as pd

    uploaded_file.seek(0)
    row_limit = max(int(settings.AWCENTER_MAX_COMPDOC_IMPORT_ROWS), 1)
    with pd.ExcelFile(uploaded_file) as workbook:
        header = HeaderMappingResult(0, {}, list(REQUIRED_IMPORT_FIELDS))
        header_limit_error = None
        try:
            for sheet_name in workbook.sheet_names:
                try:
                    validate_worksheet_bounds(
                        workbook, sheet_name=sheet_name, max_columns=MAX_IMPORT_COLUMNS,
                        scan_rows=HEADER_SCAN_ROWS,
                    )
                except SpreadsheetLimitError as error:
                    # An overwide header area must not block a usable later sheet.
                    header_limit_error = header_limit_error or error
                    continue
                candidate = choose_header_row(workbook, pd, IMPORT_FIELDS, sheet_name=sheet_name)
                if candidate.match_score > header.match_score:
                    header = candidate
                if header.match_score[0] == 4:
                    break
            if header.missing_fields and header_limit_error is not None:
                raise header_limit_error
            validate_worksheet_bounds(
                workbook, sheet_name=header.sheet_name, max_columns=MAX_IMPORT_COLUMNS,
                max_rows=row_limit + HEADER_SCAN_ROWS,
            )
        except SpreadsheetLimitError as error:
            if error.limit_kind == "rows":
                raise ValidationError(
                    {"file": f"Workbook exceeds the {row_limit}-row import limit."},
                    code="IMPORT_ROW_LIMIT",
                ) from error
            raise ValidationError(
                {"file": f"Workbook exceeds the {MAX_IMPORT_COLUMNS}-column import limit."},
                code="IMPORT_COLUMN_LIMIT",
            ) from error
        preview_frame = pd.read_excel(
            workbook, sheet_name=header.sheet_name, header=header.header_row_index, nrows=row_limit + 1,
            dtype=object, keep_default_na=False,
        )
    if len(preview_frame) > row_limit:
        raise ValidationError(
            {"file": f"Workbook exceeds the {row_limit}-row import limit."},
            code="IMPORT_ROW_LIMIT",
        )
    if column_mapping is not None:
        columns = {str(column): column for column in preview_frame.columns}
        if any(source not in columns for source in column_mapping):
            raise ValidationError({"mapping": "An Excel column is no longer available."})
        header = HeaderMappingResult(
            header.header_row_index,
            {columns[source]: target for source, target in column_mapping.items()},
            get_missing_required_fields(column_mapping.values(), IMPORT_FIELDS),
            header.sheet_name,
            header.tracking_dashboard,
        )
    mapping = build_mapping_preview(preview_frame.columns, header)
    mapping["source_columns"] = [str(column) for column in preview_frame.columns]
    mapping["target_fields"] = [
        {"key": field, "label": field.replace("_", " ").title(), "required": field in REQUIRED_IMPORT_FIELDS}
        for field in sorted(IMPORT_FIELDS)
    ]
    if mapping["missing_columns"]:
        return (), mapping
    dataframe = preview_frame.loc[:, list(header.column_mapping)].rename(
        columns=header.column_mapping,
    )
    dataframe = dataframe.astype(object).where(pd.notnull(dataframe), None)

    dates = {normalize_header(column): field for column, field in header.column_mapping.items()}
    tracking_dates = header.tracking_dashboard and (
        dates.get("eski hedef") == "target_date" and dates.get("hedef tarih") == "revised_target_date"
    )
    source_rows = []
    for index, source in enumerate(dataframe.to_dict(orient="records"), header.header_row_index + 2):
        source = {field: None if value == "" else value for field, value in source.items()}
        populated = {field for field, value in source.items() if _scalar(value) not in (None, "")}
        if not populated or (tracking_dates and populated == {"target_date"} and source["target_date"] == "."):
            continue
        if tracking_dates and source["target_date"] in (None, ""):
            source["target_date"], source["revised_target_date"] = source["revised_target_date"], None
        source_rows.append((index, source))
    return tuple(source_rows), mapping


def prepare_plan(
    uploaded_file, project, request, *, lock_existing=False, column_mapping=None,
    workbook_source=None,
) -> ImportPlan:
    source_rows, mapping = (
        workbook_source if workbook_source is not None
        else read_workbook(uploaded_file, column_mapping=column_mapping)
    )
    if mapping["missing_columns"]:
        return ImportPlan((), ({
            "row": None,
            "code": "IMPORT_COLUMNS_MISSING",
            "fields": {"columns": mapping["missing_columns"]},
        },), mapping)
    return prepare_tabular_plan(
        source_rows,
        project,
        request,
        mapping=mapping,
        lock_existing=lock_existing,
        expand_excel=True,
    )


def _load_import_targets(normalized, project, *, lock_existing):
    requested_ids = {row["id"] for _, row in normalized if row["id"]}
    requested_names = {_payload_identity(row["payload"])[0] for _, row in normalized}
    requested_covers = {_payload_identity(row["payload"])[1] for _, row in normalized}
    # Keep the scan narrow and hydrate only candidates for the selected names / UUIDs.
    identity_query = ComplianceDocument.objects.filter(project=project)
    if lock_existing:
        identity_query = identity_query.select_for_update(of=("self",))
    candidate_ids = []
    identities = defaultdict(set)
    for pk, *key in identity_query.values_list(
        "pk", "document_name_key", "cover_page_no_key", "document_no_key",
    ).iterator(chunk_size=1000):
        if key[0] in requested_names or str(pk) in requested_ids:
            candidate_ids.append(pk)
            identities[tuple(key)].add(pk)
    latest_transition = WorkflowEvent.objects.filter(
        document_id=OuterRef("pk")
    ).order_by("-sequence").values("effective_date")[:1]
    documents = with_document_panels(
        ComplianceDocument.objects.filter(project=project, pk__in=candidate_ids)
        .select_related("cover_page", "panel")
        .annotate(latest_workflow_date=Subquery(latest_transition))
    )
    if lock_existing:
        documents = documents.select_for_update(of=("self",))
    covers = CoverPage.objects.filter(project=project).exclude(number="")
    if lock_existing:
        covers = covers.select_for_update()
    cover_ids = [
        pk for pk, number in covers.values_list("pk", "number").iterator(chunk_size=1000)
        if identity_value(number) in requested_covers
    ]
    cover_pages = defaultdict(list)
    for cover in covers.filter(pk__in=cover_ids).order_by("pk"):
        cover_pages[identity_value(cover.number)].append(cover)
    return list(documents), cover_pages, identities


class ImportRowProblem(Exception):
    def __init__(self, code, fields):
        super().__init__(code)
        self.code = code
        self.fields = fields

    def at(self, row):
        return {"row": row, "code": self.code, "fields": self.fields}


def _resolve_target(row, by_id, by_name):
    if row["id"]:
        match = by_id.get(row["id"])
        if match is None:
            raise ImportRowProblem("IMPORT_DOCUMENT_NOT_FOUND", {"id": "Document UUID does not exist in this project."})
        return match
    key = _payload_identity(row["payload"])
    candidates = by_name[key[0]]
    matches = [doc for identity, doc in candidates if identity == key]
    if not matches:
        matches = [doc for identity, doc in candidates if compatible_identity(key, identity)]
    if len(matches) > 1:
        raise ImportRowProblem("IMPORT_IDENTITY_CONFLICT", {
            "document": "More than one existing document matches this identity; provide the document UUID.",
        })
    return matches[0] if matches else None


def _resolve_cover(data, target, covers):
    number = data["number"]
    current = target.cover_page if target is not None else None
    if current is not None and (not number or identity_value(current.number) == identity_value(number)):
        data["number"] = current.number
        data["version"] = current.version
        return
    candidates = covers[identity_value(number)]
    exact = next((cover for cover in candidates if cover.number == number), None)
    if exact is None and len(candidates) > 1:
        raise ImportRowProblem("IMPORT_COVER_CONFLICT", {"cover_page_no": "Use the exact cover page number."})
    cover = exact or (candidates[0] if candidates else None)
    if cover is not None:
        data["number"], data["version"] = cover.number, cover.version
    elif current is not None and not current.number:
        data["version"] = current.version


def _prepare_candidates(normalized, project, request, errors, *, lock_existing):
    documents, covers, identity_ids = _load_import_targets(normalized, project, lock_existing=lock_existing)
    by_id = {str(document.pk): document for document in documents}
    by_name = defaultdict(list)
    for document in documents:
        key = (document.document_name_key, document.cover_page_no_key, document.document_no_key)
        by_name[key[0]].append((key, document))
    ids = Counter(row["id"] for _, row in normalized if row["id"])
    candidates = []
    new_covers = {}
    for row_number, row in normalized:
        if row_number in errors:
            continue
        try:
            if row["id"] and ids[row["id"]] > 1:
                raise ImportRowProblem("IMPORT_DUPLICATE_DOCUMENT_ID", {"id": "Workbook contains this document UUID more than once."})
            target = _resolve_target(row, by_id, by_name)
            if target is not None and target.is_archived:
                raise ImportRowProblem("IMPORT_TARGET_ARCHIVED", {"document": "Archived documents must be restored before import."})
            cover = row["payload"]["cover_page"]
            key = identity_value(cover["number"])
            if key and not covers.get(key):
                cover["number"] = new_covers.setdefault(key, cover["number"])
            _resolve_cover(cover, target, covers)
            if target is not None:
                row["payload"].setdefault("document_no", target.document_no)
            candidates.append((row_number, row, target))
        except ImportRowProblem as error:
            errors[row_number] = error.at(row_number)

    identities = Counter(_payload_identity(row["payload"]) for n, row, _ in candidates if n not in errors)
    targets = Counter(target.pk for n, _, target in candidates if target is not None and n not in errors)
    cover_issues = defaultdict(set)
    for number, row, _ in candidates:
        cover = row["payload"]["cover_page"]
        if number not in errors and cover["number"] and "issue" in cover:
            cover_issues[identity_value(cover["number"])].add(cover["issue"])

    planned = []
    for number, row, target in candidates:
        if number in errors:
            continue
        payload = row["payload"]
        try:
            if identities[_payload_identity(payload)] > 1 or (target is not None and targets[target.pk] > 1):
                raise ImportRowProblem("IMPORT_DUPLICATE_IDENTITY", {"document": "Workbook rows target the same document or identity."})
            if len(cover_issues[identity_value(payload["cover_page"]["number"])]) > 1:
                raise ImportRowProblem("IMPORT_CONFLICTING_COVER_PAGE_ISSUE", {
                    "cover_page_issue": "Rows sharing a cover-page number must use the same issue.",
                })
            serializer = ComplianceDocumentSerializer(
                target, data=payload, partial=target is not None,
                context={"request": request, "project": project, "import_identity_ids": identity_ids},
            )
            serializer.is_valid(raise_exception=True)
            workflow_events = _pending_workflow_events(target, row)
        except ImportRowProblem as error:
            errors[number] = error.at(number)
        except ValidationError as error:
            errors[number] = _row_error(number, error)
        else:
            status_value = target.status if target is not None and not row["status_provided"] else row["status"]
            status_label = status_value.replace("_", " ").title() if not row["status_provided"] and target else row["status_label"]
            planned.append((
                PlannedRow(
                    number, payload, workflow_events, target,
                    _resolve_action(target, serializer.validated_data, workflow_events),
                    None, status_value, status_label,
                ),
                row["panels"],
            ))
    return [(row, selection) for row, selection in planned if row.row_number not in errors]


def _plan_panel_states(panels, candidates, errors):
    prior = {row.target.pk: document_panel_data(row.target) for row, _ in candidates if row.target is not None}
    while candidates:
        known, blocked, displays = panels.confirmed_pairs(selection for _, selection in candidates)
        choices = []
        inferred = defaultdict(set)
        for row, selection in candidates:
            old = prior[row.target.pk] if row.target is not None else document_panel_data(None)
            state, unresolved = panels.resolve(selection, old, known, blocked, displays)
            choices.append((old, state, unresolved))
            if state is not None:
                for item in state["panel_assignments"]:
                    for code in item["ata_chapters"]:
                        if code not in known:
                            inferred[code].add(normalize_panel_name(item["name"]))
        competing = {code for code, names in inferred.items() if len(names) > 1}
        rows, warning_codes = [], defaultdict(set)
        for (row, selection), (old, state, unresolved) in zip(candidates, choices):
            if competing:
                state, unresolved = panels.resolve(selection, old, known, blocked | competing, displays)
            changed = state is not None and state != old
            if changed and row.target is not None:
                try:
                    require_tracking_panel_compatibility(row.target, state["panel_assignments"])
                except ValidationError as error:
                    errors[row.row_number] = _row_error(row.row_number, error)
                    continue
            warning_codes[row.row_number].update(unresolved)
            rows.append(replace(
                row, panel_state=state,
                action="update" if changed and row.action == "unchanged" else row.action,
            ))
        accepted = [(row, selection) for row, selection in candidates if row.row_number not in errors]
        if len(candidates) == len(accepted):
            warnings = tuple({
                "row": number, "code": "IMPORT_ATA_UNASSIGNED",
                "fields": {"ata": sorted(codes)},
            } for number, codes in sorted(warning_codes.items()) if codes)
            return tuple(rows), warnings
        # Recompute without evidence from any source row rejected for tracking.
        candidates = accepted
    return (), ()


def prepare_tabular_plan(
    source_rows, project, request, *, mapping, lock_existing=False, expand_excel=False,
) -> ImportPlan:
    """Validate, match and plan an immutable source before applying any writes."""
    panels = ImportPanels(project, lock_existing=lock_existing)
    normalized = []
    errors = {}
    expanded_count = 0
    row_limit = max(int(settings.AWCENTER_MAX_COMPDOC_IMPORT_ROWS), 1)
    for number, source in source_rows:
        try:
            rows = _expand_excel_row(source) if expand_excel else (source,)
            expanded_count += len(rows)
            if expanded_count > row_limit:
                raise ImportRowProblem("IMPORT_ROW_LIMIT", {"file": f"Workbook exceeds the {row_limit}-document import limit."})
            normalized.extend((number, row) for row in [_normalize_row(item) for item in rows])
        except ImportRowProblem as error:
            raise ValidationError(error.fields, code=error.code) from error
        except ValidationError as error:
            errors[number] = _row_error(number, error)

    candidates = _prepare_candidates(normalized, project, request, errors, lock_existing=lock_existing)
    planned, warnings = _plan_panel_states(panels, candidates, errors)
    existing_statuses = set(DocumentStatus.objects.filter(project=project).values_list("value", flat=True))
    requested_statuses = {}
    for row in planned:
        requested_statuses.setdefault(row.status_value, row.status_label)
        for event in row.workflow_events:
            requested_statuses.setdefault(event.status, event.status.replace("_", " ").title())
    changes = tuple(
        {"value": value, "label": label}
        for value, label in requested_statuses.items() if value not in existing_statuses
    )
    return ImportPlan(
        planned, tuple(errors[number] for number in sorted(errors)), mapping,
        panels.changes(row.panel_state for row in planned), panels.snapshot, changes,
        tuple(sorted({row.row_number for row in planned if row.status_value == "unknown"})), warnings,
    )


def _number_text(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value


def _normalize_excel_number_label(value):
    value = _number_text(value)
    if not isinstance(value, str):
        return value
    value = value.strip()
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value):
        return value
    match = re.search(r"\d+", value)
    return match[0] if match else value


def _excel_lines(value):
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return [None]
        return [part.strip() for part in re.split(r"\r\n?|\n", text)]
    return [value]


def _expand_excel_row(source):
    names = _excel_lines(source.get("document_name"))
    numbers = _excel_lines(source.get("document_no"))
    issues = _excel_lines(source.get("document_issue"))
    if len(names) not in (1, len(numbers)) or (
        max(len(numbers), len(issues)) > 1 and (
            len(numbers) != len(issues)
            or any(value in (None, "") for value in numbers + issues)
            or bool(source.get("id"))
        )
    ):
        raise ValidationError({"document_no": "Use matching document number and issue lines, with one shared name or one name per document. UUIDs identify a single document."})
    values = dict(source)
    for field in ("cat", "cover_page_issue"):
        if field in values:
            values[field] = _normalize_excel_number_label(values[field])
    return tuple({
        **values,
        "document_name": names[0] if len(names) == 1 else names[index],
        "document_no": document_no,
        "document_issue": _normalize_excel_number_label(issues[index]),
    } for index, document_no in enumerate(numbers))


def _normalize_row(source):
    values = {key: _scalar(value) for key, value in source.items()}
    for field in ("document_no", "cover_page_no", "document_issue", "cover_page_issue"):
        if field in values:
            values[field] = _number_text(values[field])
    if values.get("moc") not in (None, ""):
        values["moc"] = _normalize_import_moc(values["moc"])
    name = str(values["document_name"]) if values.get("document_name") is not None else ""
    cover_number = str(values["cover_page_no"]) if values.get("cover_page_no") is not None else ""
    if not name:
        raise ValidationError({"document_name": "Document name is required."})
    payload = {
        field: _list_value(values[field]) if field in LIST_FIELDS else values[field]
        for field in MODEL_FIELDS if values.get(field) not in (None, "")
    }
    payload["document_name"] = name
    payload["cover_page"] = {"number": cover_number}
    if "cover_page_issue" in values:
        payload["cover_page"]["issue"] = values["cover_page_issue"]
    for field in ("target_date", "revised_target_date", "release_date"):
        if field in values:
            payload[field] = _parse_import_date(values[field], field)
    status, status_label = normalize_status(values.get("status"))
    return {
        "panels": SourcePanels.parse(values),
        "id": _document_id(values.get("id")),
        "payload": payload,
        "status": status,
        "status_label": status_label,
        "status_provided": "status" in values,
        "explicit_effective_date": values.get("effective_date") not in (None, ""),
        "workflow_events": (PlannedWorkflowEvent(status, _effective_date(values.get("effective_date"))),),
    }


def _normalize_import_moc(value):
    """Keep a single MOC or collapse separator-delimited digits to ``M``.

    Excel may return an integral float for a numeric cell in a sparse column.
    Text decimals and adjacent digits are not lists of compliance methods.
    """
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if text.upper() == "M":
        return "M"
    if re.fullmatch(r"[0-9](?:[\s,;/|\-]+[0-9])*", text):
        return text if len(text) == 1 else "M"
    raise ValidationError({
        "moc": "Use a digit from 0 to 9, M, or separator-delimited single digits.",
    })


def _document_id(value):
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return str(UUID(text))
    except ValueError as error:
        raise ValidationError({"id": "Use a valid document UUID."}) from error


def _effective_date(value):
    return _parse_import_date(value, "effective_date") or timezone.localdate()


def _parse_import_date(value, field):
    if value in (None, ""):
        return None
    parsed = parse_workflow_date(value)
    if parsed is None:
        raise ValidationError({field: "Use a supported calendar date."})
    return parsed


def _scalar(value):
    return value.strip() if isinstance(value, str) else value


def _list_value(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [part.strip() for part in re.split(r"[;,\n]", str(value)) if part.strip()]


def _payload_identity(payload):
    return document_identity(payload["document_name"], payload["cover_page"]["number"], payload.get("document_no"))


def _pending_workflow_events(target, normalized_row):
    requested = normalized_row["workflow_events"]
    if target is None:
        return () if len(requested) == 1 and requested[0].status == "unknown" else requested
    if not normalized_row["status_provided"]:
        return ()
    if requested[-1].status == target.status:
        return ()
    if target.latest_workflow_date and normalized_row["explicit_effective_date"]:
        if requested[-1].effective_date < target.latest_workflow_date:
            raise ValidationError({
                "effective_date": "The effective date cannot precede the latest transition."
            })
    if not normalized_row["explicit_effective_date"] and target.latest_workflow_date:
        # Legacy imports used target dates as transition dates; keep their immutable
        # history ordered without making new document dates depend on that history.
        event = requested[-1]
        return (PlannedWorkflowEvent(
            event.status, max(event.effective_date, target.latest_workflow_date)
        ),)
    return requested


def _resolve_action(target, validated_data, workflow_events):
    if target is None:
        return "create"
    cover_data = validated_data.get("cover_page")
    if cover_data and (
        target.cover_page.number != cover_data["number"]
        or "issue" in cover_data and target.cover_page.issue != cover_data["issue"]
    ):
        return "update"
    for field, value in validated_data.items():
        if field == "cover_page":
            continue
        comparable = value.pk if hasattr(value, "pk") else value
        current = getattr(target, f"{field}_id", None) if hasattr(value, "pk") else getattr(target, field)
        if current != comparable:
            return "update"
    if workflow_events:
        return "update"
    return "unchanged"


def plan_fingerprint(plan: ImportPlan) -> str:
    state = [
        {
            "row": row.row_number,
            "action": row.action,
            "target": str(row.target.pk) if row.target else None,
            "version": row.target.version if row.target else None,
            "identity": _payload_identity(row.payload),
            "payload": row.payload,
            "status_value": row.status_value,
            "status_label": row.status_label,
            "panel_state": row.panel_state,
            "workflow_events": row.workflow_events,
            "target_cover": (
                {
                    "id": str(row.target.cover_page_id),
                    "number": row.target.cover_page.number,
                    "issue": row.target.cover_page.issue,
                }
                if row.target
                else None
            ),
        }
        for row in plan.rows
    ]
    encoded = json.dumps(
        {
            "rows": state, "panels": plan.panel_snapshot, "panel_changes": plan.panel_changes,
            "errors": plan.errors, "warnings": plan.warnings,
        },
        sort_keys=True, separators=(",", ":"), default=str,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def create_confirmation(uploaded_file, user, project, plan, column_mapping=None):
    return signing.dumps(
        {
            "version": 1,
            "sha256": hash_upload(uploaded_file),
            "user_id": str(user.pk),
            "project": project.slug,
            "database_fingerprint": plan_fingerprint(plan),
            "column_mapping": column_mapping,
        },
        salt=CONFIRMATION_SALT,
        compress=True,
    )


def verify_confirmation(token, uploaded_file, user, project, column_mapping=None):
    if not token:
        raise ValidationError(
            {"confirmation_token": "Import preview confirmation is required."},
            code="IMPORT_CONFIRMATION_REQUIRED",
        )
    try:
        payload = signing.loads(
            token,
            salt=CONFIRMATION_SALT,
            max_age=max(int(settings.COMPDOC_IMPORT_PREVIEW_TTL_SECONDS), 1),
        )
    except (signing.BadSignature, signing.SignatureExpired) as error:
        raise ValidationError(
            {"confirmation_token": "Import preview expired or is invalid."},
            code="IMPORT_PREVIEW_EXPIRED",
        ) from error
    identity_matches = all(
        (
            payload.get("version") == 1,
            payload.get("column_mapping") == column_mapping,
            payload.get("sha256") == hash_upload(uploaded_file),
            payload.get("user_id") == str(user.pk),
            payload.get("project") == project.slug,
            SHA256_PATTERN.fullmatch(str(payload.get("database_fingerprint", ""))),
        )
    )
    if not identity_matches:
        raise ValidationError(
            {"confirmation_token": "Workbook does not match the reviewed preview."},
            code="IMPORT_PREVIEW_MISMATCH",
        )
    return payload["database_fingerprint"]


def execute_plan(uploaded_file, project, request, expected_fingerprint, column_mapping=None):
    return execute_source_plan(
        project,
        request,
        expected_fingerprint,
        prepare_source=lambda: read_workbook(uploaded_file, column_mapping=column_mapping),
        prepare_locked=lambda workbook_source: prepare_plan(
            uploaded_file,
            project,
            request,
            lock_existing=True,
            column_mapping=column_mapping,
            workbook_source=workbook_source,
        ),
        audit_values={
            "source_filename": Path(str(uploaded_file.name)).name[:255],
            "source_size": max(int(uploaded_file.size or 0), 0),
            "source_sha256": hash_upload(uploaded_file),
        },
    )


def execute_source_plan(
    project,
    request,
    expected_fingerprint,
    *,
    prepare_locked,
    audit_values,
    prepare_source=None,
):
    """Execute one immutable tabular source through the shared import transaction."""

    audit = ImportAudit.objects.create(
        project=project,
        imported_by=request.user,
        request_id=str(getattr(request, "request_id", ""))[:64],
        **audit_values,
    )
    try:
        # Parsing failures still finalize this audit, without holding write locks
        # while workbook decoding allocates and validates the bounded source.
        source = prepare_source() if prepare_source is not None else None
        with lock_status_project(project):
            plan = prepare_locked(source) if prepare_source is not None else prepare_locked()
            if plan_fingerprint(plan) != expected_fingerprint:
                raise VersionConflict("Import targets changed after preview.")
            _apply_plan(plan, project, request, audit)
            _finish_plan_audit(audit, plan)
    except IntegrityError as error:
        _finish_failed_audit(audit, "IMPORT_TARGET_CONFLICT")
        raise VersionConflict("Import targets changed during confirmation.") from error
    except Exception as error:
        _finish_failed_audit(
            audit,
            str(getattr(error, "default_code", "") or "IMPORT_CONFIRM_FAILED")[:64],
        )
        raise

    return audit, plan


def _finish_plan_audit(audit, plan):
    """Persist terminal evidence in the same transaction as imported changes."""
    audit.header_row = plan.mapping["header_row"]
    audit.mapped_columns = plan.mapping["mapped_columns"][:100]
    audit.unmapped_columns = plan.mapping["unmapped_columns"][:100]
    audit.missing_columns = plan.mapping["missing_columns"][:100]
    audit.total_rows = len({row.row_number for row in plan.rows} | {error["row"] for error in plan.errors})
    counts = plan.counts
    for field, value in counts.items():
        setattr(audit, field, value)
    audit.error_summary = list(plan.errors)[:100]
    audit.warning_count = len(plan.warnings)
    audit.warning_summary = list(plan.warnings)[:100]
    audit.status = (
        ImportAudit.Status.PARTIAL
        if plan.errors and (counts["created_count"] or counts["updated_count"] or plan.panel_changes)
        else ImportAudit.Status.FAILED
        if plan.errors
        else ImportAudit.Status.SUCCESS
    )
    audit.completed_at = timezone.now()
    audit.duration_ms = max(int((audit.completed_at - audit.started_at).total_seconds() * 1000), 0)
    audit.save()


def _apply_plan(plan, project, request, audit):
    panels = apply_panel_changes(plan.panel_changes, project)
    statuses = {}
    for row in plan.rows:
        statuses.setdefault(row.status_value, row.status_label)
        for event in row.workflow_events:
            statuses.setdefault(event.status, event.status.replace("_", " ").title())
    for value, label in statuses.items():
        ensure_status(project, value, label)
    for row in plan.rows:
        if row.action == "unchanged":
            continue
        payload = dict(row.payload)
        if row.panel_state is not None:
            payload.update(row.panel_state)
            payload["panel_assignments"] = [
                {**item, "panel": panels[normalize_panel_name(item["name"])]}
                for item in row.panel_state["panel_assignments"]
            ]
        serializer = ComplianceDocumentSerializer(
            row.target,
            data=payload,
            partial=row.target is not None,
            context={"request": request, "project": project},
        )
        serializer.is_valid(raise_exception=True)
        if row.target is None:
            document = serializer.save()
        else:
            # Earlier rows may have versioned this document through a shared
            # cover revision. The plan was verified with all target locks held.
            row.target.refresh_from_db(fields=["version"])
            document = update_document(
                project=project,
                document_id=row.target.pk,
                expected_version=row.target.version,
                serializer=serializer,
                user=request.user,
            )
        for workflow_event in row.workflow_events:
            document, _event = transition_document(
                project=project,
                document_id=document.pk,
                expected_version=document.version,
                new_status=workflow_event.status,
                effective_date=workflow_event.effective_date,
                next_action_due_date=None,
                reason=f"Compliance import {audit.pk}",
                user=request.user,
                source=WorkflowEvent.Source.IMPORT,
            )


def _finish_failed_audit(audit, code):
    completed_at = timezone.now()
    ImportAudit.objects.filter(pk=audit.pk).update(
        status=ImportAudit.Status.FAILED,
        error_summary=[{"row": None, "code": code, "fields": {}}],
        completed_at=completed_at,
        duration_ms=max(
            int((completed_at - audit.started_at).total_seconds() * 1000),
            0,
        ),
    )


def _row_error(row_number, error):
    return {
        "row": row_number,
        "code": "IMPORT_ROW_INVALID",
        "fields": error.detail,
    }
