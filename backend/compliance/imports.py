"""Preview/confirm workbook imports bound to document UUID and version."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.db import IntegrityError
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from orgs.access_policy import has_compliance_permission, require_compliance_permission, require_project_features
from orgs.models import normalize_panel_name

from awcenter.file_security import calculate_upload_sha256
from awcenter.spreadsheet_security import (
    WORKBOOK_READ_ERRORS, SpreadsheetLimitError, validate_worksheet_bounds, workbook_read_detail,
)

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
from .cover_changes import cover_changed
from .identity import identity_key, identity_value
from .import_groups import UNREADABLE_CELL, document_groups, expand, load_targets, normalize_number_label, number_text, provenance
from .import_covers import plan_covers
from .import_panels import ImportPanels, SourcePanels, apply_panel_changes, panel_names
from .import_progress import report_import_progress
from .import_workbook import read_editable_workbook
from .models import ComplianceDocument, DocumentStatus, ImportAudit, WorkflowEvent
from .panel_assignments import document_panel_data, with_document_panels
from .serializers import ComplianceDocumentSerializer, normalize_responsible
from .services import (
    VersionConflict,
    transition_document,
    update_document,
)
from .workbook_format import workbook_status_label


CONFIRMATION_SALT = "awcenter.compliance-import.v3"
MAX_IMPORT_COLUMNS = 100
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
IMPORT_FIELDS = {
    "company",
    "id",
    "record_version",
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
    "company",
    "document_name",
    "signature_panel",
    "responsible",
    "cat",
    "moc",
    "moc_values",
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
    source_rows: tuple[int, ...] = ()
    positions: tuple = ()
    source_version: int | None = None
    revises_cover: bool = False
    corrections: tuple[dict, ...] = ()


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

    total_rows: int = 0
    cover_snapshot: tuple = ()
    skipped: tuple[dict, ...] = ()

    @property
    def counts(self):
        counts = Counter(row.action for row in self.rows)
        return {
            "created_count": counts["create"],
            "updated_count": counts["update"],
            "unchanged_count": counts["unchanged"],
            "rejected_count": len(self.errors),
            "skipped_count": len(self.skipped),
        }


def import_target_fields():
    return [
        {"key": field, "label": field.replace("_", " ").title(), "required": field in REQUIRED_IMPORT_FIELDS}
        for field in sorted(IMPORT_FIELDS)
    ]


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


def normalize_import_cell(value, *, field=None):
    if isinstance(value, str) and (not value or (field != "company" and value.strip().casefold() == "tbd")):
        return None
    return value


def _workbook_header(workbook, pd):
    header = HeaderMappingResult(0, {}, list(REQUIRED_IMPORT_FIELDS))
    header_limit_error = None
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
    return header


def _row_limit_error(row_limit):
    return ValidationError(
        {"file": f"Workbook exceeds the {row_limit}-row import limit."},
        code="IMPORT_ROW_LIMIT",
    )


def _mapped_header(header, source_columns, column_mapping):
    if column_mapping is None:
        return header
    columns = {str(column): column for column in source_columns}
    if any(source not in columns for source in column_mapping):
        raise ValidationError({"mapping": "An Excel column is no longer available."})
    return replace(
        header,
        column_mapping={columns[source]: target for source, target in column_mapping.items()},
        missing_fields=get_missing_required_fields(column_mapping.values(), IMPORT_FIELDS),
    )


def read_workbook(uploaded_file, *, column_mapping=None):
    """Parse the bounded source once, before acquiring any import write lock."""

    try:
        return _read_workbook(uploaded_file, column_mapping)
    except WORKBOOK_READ_ERRORS as error:
        raise ValidationError({
            "detail": workbook_read_detail(error, "the compliance workbook"),
            "code": "COMPDOC_IMPORT_WORKBOOK_INVALID",
        }) from error


def _read_workbook(uploaded_file, column_mapping):
    import pandas as pd

    uploaded_file.seek(0)
    row_limit = max(int(settings.AWCENTER_MAX_COMPDOC_IMPORT_ROWS), 1)
    unreadable_cells = {}
    with pd.ExcelFile(uploaded_file) as workbook:
        editable = read_editable_workbook(workbook, row_limit, column_mapping, import_target_fields())
        if editable is not None:
            return editable
        try:
            header = _workbook_header(workbook, pd)
            validate_worksheet_bounds(
                workbook, sheet_name=header.sheet_name, max_columns=MAX_IMPORT_COLUMNS,
                max_rows=row_limit + HEADER_SCAN_ROWS, unreadable_cells=unreadable_cells,
            )
        except SpreadsheetLimitError as error:
            if error.limit_kind == "rows":
                raise _row_limit_error(row_limit) from error
            raise ValidationError(
                {"file": f"Workbook exceeds the {MAX_IMPORT_COLUMNS}-column import limit."},
                code="IMPORT_COLUMN_LIMIT",
            ) from error
        frame = pd.read_excel(
            workbook, sheet_name=header.sheet_name, header=header.header_row_index, nrows=row_limit + 1,
            dtype=object, keep_default_na=False,
        )
    if len(frame) > row_limit:
        raise _row_limit_error(row_limit)
    header = _mapped_header(header, frame.columns, column_mapping)
    mapping = build_mapping_preview(frame.columns, header)
    mapping["source_columns"] = [str(column) for column in frame.columns]
    mapping["target_fields"] = import_target_fields()
    if mapping["missing_columns"]:
        return (), mapping
    selected = frame.loc[:, list(header.column_mapping)].rename(columns=header.column_mapping)
    records = selected.astype(object).where(pd.notnull(selected), None).to_dict(orient="records")
    return _workbook_rows(records, header, frame.columns, unreadable_cells, row_limit), mapping


def _workbook_rows(records, header, columns, unreadable_cells, row_limit):
    first_row = header.header_row_index + 2
    # Pandas trims trailing cached-empty formula cells. Keep their physical rows
    # so a known document cannot be imported from only its other fragments.
    last_row = max(first_row + len(records) - 1, max(unreadable_cells, default=0))
    if last_row - first_row + 1 > row_limit:
        raise _row_limit_error(row_limit)

    fields_by_column = {
        i: header.column_mapping[column] for i, column in enumerate(columns, 1)
        if column in header.column_mapping
    }
    dates = {normalize_header(column): field for column, field in header.column_mapping.items()}
    tracking_dates = header.tracking_dashboard and (
        dates.get("eski hedef") == "target_date" and dates.get("hedef tarih") == "revised_target_date"
    )
    source_rows = []
    for offset, index in enumerate(range(first_row, last_row + 1)):
        record = records[offset] if offset < len(records) else dict.fromkeys(header.column_mapping.values())
        for column in unreadable_cells.get(index, ()):
            if column in fields_by_column:
                record[fields_by_column[column]] = UNREADABLE_CELL
        source = _normalize_workbook_row(record, tracking_dates)
        if source is not None:
            source_rows.append((index, source))
    return tuple(source_rows)


def _normalize_workbook_row(record, tracking_dates):
    source = {field: normalize_import_cell(value, field=field) for field, value in record.items()}
    populated = {field for field, value in source.items() if _scalar(value) not in (None, "")}
    if not populated:
        return None
    if tracking_dates:
        if populated == {"target_date"} and source["target_date"] == ".":
            return None
        if source["target_date"] in (None, ""):
            source["target_date"], source["revised_target_date"] = source["revised_target_date"], None
    return source


def prepare_plan(
    uploaded_file, project, request, *, lock_existing=False, column_mapping=None,
    workbook_source=None,
) -> ImportPlan:
    source_rows, mapping = (
        workbook_source if workbook_source is not None
        else read_workbook(uploaded_file, column_mapping=column_mapping)
    )
    workbook_project = mapping.get("workbook_project")
    if workbook_project and workbook_project != project.slug:
        raise ValidationError({"file": "This workbook belongs to a different project.",
                               "code": "COMPDOC_IMPORT_WORKBOOK_PROJECT"})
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
    )


class ImportRowProblem(Exception):
    def __init__(self, code, fields):
        super().__init__(code)
        self.code = code
        self.fields = fields

    def at(self, row):
        return {"row": row, "code": self.code, "fields": self.fields}


def _resolve_cover(data, target, covers, group):
    number = data["number"]
    current = target.cover_page if target is not None else None
    candidates = covers[identity_value(number)]
    exact = next((cover for cover in candidates if cover.number == number), None)
    if len(candidates) > 1:
        spellings = {str(number_text(part.values["cover_page_no"])).strip()
                     for part in group if part.key("cover_page_no")}
        if exact is None or len(spellings) > 1:
            raise ImportRowProblem("IMPORT_COVER_CONFLICT", {
                "cover_page_no": "Use one exact cover page number throughout the group.",
                "available_numbers": sorted(cover.number for cover in candidates),
            })
    cover = exact or (candidates[0] if candidates else None)
    if cover is None and current is not None and number == current.number:
        cover = current
    if cover is not None:
        data["number"], data["version"] = cover.number, cover.version
    elif current is not None and not current.number:
        data["version"] = current.version
    elif current is not None and not number:
        # Detaching this document leaves its former shared cover and siblings intact.
        data.setdefault("issue", current.issue)
    return cover is not None and cover_changed(cover, data)


def _merge_fields(parts, target, *, editable=False):
    values = defaultdict(list)
    selections = []
    corrections = []
    for part in parts:
        source = part.values
        selection = SourcePanels.parse(source)
        selections.append(selection)
        if selection.ata_corrections:
            corrections.append({"row": part.row, "source_rows": [part.row], "code": "IMPORT_ATA_LEADING_ZERO",
                                "fields": {"ata": list(selection.ata_corrections)}})
        if part.removed_lines:
            corrections.append({"row": part.row, "source_rows": [part.row], "code": "IMPORT_EMPTY_LINES_REMOVED",
                                "fields": part.removed_lines})
        for field, value in source.items():
            if field in {"panel", "ata", "panel_assignments"}:
                continue
            column = values[field]
            value = _scalar(value)
            if value in (None, ""):
                continue
            if field in {"cat", "document_issue", "cover_page_issue"} and not editable:
                # An unchanged field on a UUID-bound record already has its
                # canonical spelling, including alphanumeric vendor revisions.
                stored = None
                if target and source.get("id") == str(target.pk):
                    if field != "cover_page_issue":
                        stored = getattr(target, field)
                    elif ("cover_page_no" not in source or
                          identity_value(source["cover_page_no"]) == identity_value(target.cover_page.number)):
                        stored = target.cover_page.issue
                column.append(str(value) if str(value) == stored else str(normalize_number_label(value)))
            elif field in LIST_FIELDS:
                column.extend(_read_editable_list(value) if editable else _list_value(value))
            elif field in {"effective_date", "target_date", "revised_target_date", "release_date"}:
                column.append(_parse_import_date(value, field))
            elif field == "moc":
                column.extend(_import_moc_tokens(value))
            else:
                column.append(str(number_text(value)))
    merged = {}
    conflicts = {}
    for field, entries in values.items():
        if field in LIST_FIELDS:
            previous = getattr(target, field) if target else []
            merged[field] = list(dict.fromkeys(entries)) if editable else (
                previous if set(previous) == set(entries) else sorted(set(entries))
            )
            continue
        unique = sorted(set(entries), key=str)
        if not unique:
            merged[field] = None
            continue
        if field == "moc":
            if "M" in unique and len(unique) > 1:
                raise ValidationError({"moc": "Use M alone or provide individual methods."})
            merged[field] = unique[0] if len(unique) == 1 else "M"
            if unique != ["M"]:
                merged["moc_values"] = unique
            continue
        if field in {"document_no", "document_name", "company", "cover_page_no"}:
            keys = {identity_value(entry) for entry in unique}
        elif field == "responsible":
            keys = {normalize_responsible(entry) for entry in unique}
        elif field == "status" and not editable:
            keys = {normalize_status(entry)[0] for entry in unique}
        else:
            keys = {str(entry) for entry in unique}
        if len(keys) > 1:
            conflicts[field] = [str(entry) for entry in unique]
        if field == "company" and not editable and target and target.company_key in keys:
            merged[field] = target.company
        else:
            merged[field] = unique[0]
    if conflicts:
        raise ImportRowProblem("IMPORT_FIELD_CONFLICT", conflicts)
    return merged, SourcePanels.combine(selections), tuple(corrections)


def _source_version(source, target):
    value = source.get("record_version")
    if value is None:
        return None
    if not source.get("id") or target is None:
        raise ValidationError({"record_version": "An exported record version requires its document UUID."})
    if not value.isascii() or not value.isdecimal() or len(value) > 19 or int(value) < 1:
        raise ValidationError({"record_version": "Use a positive integer record version."})
    return int(value)


def _stale_document(source_version, target):
    return ImportRowProblem("IMPORT_STALE_DOCUMENT", {
        "record_version": f"The exported version was {source_version}. The current version is {target.version}. "
                          "Export the document again before applying changes.",
    })


def _prepare_candidates(parts, project, request, errors, *, lock_existing, editable):
    documents, covers = load_targets(parts, project, lock_existing)
    labels = dict(DocumentStatus.objects.filter(project=project).values_list("value", "label")) if editable else None
    statuses_by_label = defaultdict(list)
    if labels is not None:
        for code in labels:
            statuses_by_label[workbook_status_label(code, labels).casefold()].append(code)
    identities, scopes = {}, {}
    for doc in documents:
        names = scopes[str(doc.pk)] = _state_panels(document_panel_data(doc))
        identities[identity_key(doc.document_name, doc.document_no, doc.company, names)] = doc.pk
    planned = []
    groups = document_groups(parts, documents, scopes)
    for index, (group, target) in enumerate(groups):
        report_import_progress(request, "validating", index, len(groups))
        location = provenance(group)
        invalid = [part for part in group if part.problem]
        try:
            if invalid:
                fields = {field: value for part in invalid for field, value in part.problem.items()}
                raise ImportRowProblem(invalid[0].error_code, fields)
            if editable and len(group) > 1:
                raise ImportRowProblem("IMPORT_IDENTITY_CONFLICT", {
                    "document_name": "Use one row per document in the editable workbook.",
                })
            source, selection, corrections = _merge_fields(group, target, editable=editable)
            source_version = _source_version(source, target)
            if editable and target and source_version is None:
                raise ValidationError({"record_version": "Keep the exported record ID and version for existing documents."})
            if editable and source.get("status"):
                source["status"] = _editable_status(source["status"], target, labels, statuses_by_label)
            row = _document_payload(source, editable=editable)
            payload = row["payload"]
            cover = payload["cover_page"]
            if target:
                if "cover_page_no" not in source:
                    cover["number"] = target.cover_page.number
                payload.setdefault("document_no", target.document_no)
                if editable and identity_value(cover["number"]) == identity_value(target.cover_page.number):
                    # An unchanged repeated issue is context for a shared cover, not another edit.
                    if "issue" in cover and (cover["issue"] or "") == (target.cover_page.issue or ""):
                        cover.pop("issue")
                if editable:
                    # Both stored blank representations display as an empty cell.
                    for field in MODEL_FIELDS & payload.keys():
                        if payload[field] is None and getattr(target, field) == "":
                            payload[field] = ""
            revises_cover = _resolve_cover(cover, target, covers, group)
            serializer = ComplianceDocumentSerializer(
                target, data=payload, partial=target is not None,
                context={"request": request, "project": project, "import_preview": True},
            )
            serializer.is_valid(raise_exception=True)
            workflow = _pending_workflow_events(target, row)
            direct = dict(serializer.validated_data)
            if (source_version is not None and source_version != target.version
                    and _resolve_action(target, direct, workflow) != "unchanged"):
                raise _stale_document(source_version, target)
            if cover["number"]:
                direct["cover_page"] = {"number": cover["number"]}
            status = row["status"] if not target or row["status_provided"] else target.status
            label = row["status_label"] if row["status_provided"] else status.replace("_", " ").title()
            planned.append((PlannedRow(
                location["row"], payload, workflow, target, _resolve_action(target, direct, workflow),
                None, status, label, tuple(location["source_rows"]), tuple(location["positions"]), source_version,
                revises_cover=revises_cover, corrections=corrections,
            ), selection))
        except ImportRowProblem as error:
            errors.append({**error.at(location["row"]), **location})
        except ValidationError as error:
            errors.append({**_row_error(location["row"], error), **location})
    report_import_progress(request, "validating", len(groups), len(groups))
    planned.sort(key=lambda item: _payload_identity(item[0].payload, panel_names(item[1].names or ())))
    return planned, identities


def _state_panels(state):
    return panel_names(item["name"] for item in state["panel_assignments"]) if state else ()


def _plan_panel_states(panels, candidates, errors, identities):
    prior = {row.target.pk: document_panel_data(row.target) for row, _ in candidates if row.target is not None}
    while candidates:
        choices = panels.resolve_all([
            (selection, prior[row.target.pk] if row.target is not None else None)
            for row, selection in candidates
        ])
        rows, warnings, accepted = [], [], []
        # ATA-only inputs can acquire panels during resolution. Check the final set
        # against both persisted documents and other groups before confirmation.
        keys = [_payload_identity(row.payload, _state_panels(state or old))
                for (row, _), (old, state, _) in zip(candidates, choices)]
        claims = Counter(keys)
        for (row, selection), (old, state, unresolved), key in zip(candidates, choices, keys):
            changed = state is not None and state != old
            error = None
            owner = identities.get(key)
            if claims[key] > 1 or (owner is not None and (row.target is None or row.target.pk != owner)):
                error = ImportRowProblem("IMPORT_IDENTITY_CONFLICT", {
                    "document_no" if key[0] == "number" else "document_name":
                        "Another document has the same identity for this company and panel selection.",
                }).at(row.row_number)
            elif changed and row.source_version is not None and row.source_version != row.target.version:
                error = _stale_document(row.source_version, row.target).at(row.row_number)
            if error:
                errors.append({**error,
                               "company": row.payload.get("company", ""),
                               "document_name": row.payload["document_name"], "document_no": row.payload.get("document_no"),
                               "source_rows": list(row.source_rows), "positions": list(row.positions)})
                continue
            accepted.append((row, selection))
            if unresolved:
                warnings.append({"row": row.row_number, "source_rows": list(row.source_rows),
                                 "company": row.payload.get("company", ""),
                                 "document_name": row.payload["document_name"], "document_no": row.payload.get("document_no"),
                                 "code": "IMPORT_ATA_UNASSIGNED", "fields": {"ata": sorted(unresolved)}})
            rows.append(replace(
                row, panel_state=state,
                action="update" if changed and row.action == "unchanged" else row.action,
            ))
        if len(candidates) == len(accepted):
            return tuple(rows), tuple(warnings)
        # Recompute without panel evidence from the rejected groups.
        candidates = accepted
    return (), ()


def _permission_skips(rows, *, can_add, can_edit):
    """Check the source requesting a shared revision, before assigning its writer."""
    skipped = []
    for row in rows:
        permission = None
        if row.action == "create" and not can_add:
            permission = "add"
        elif (row.action == "update" or row.revises_cover) and not can_edit:
            permission = "edit"
        if permission:
            skipped.append({
                "row": row.row_number, "source_rows": list(row.source_rows),
                "positions": list(row.positions), "code": "IMPORT_PERMISSION_REQUIRED",
                "fields": {"permission": permission},
                "company": row.payload.get("company", ""),
                "document_name": row.payload["document_name"],
                "document_no": row.payload.get("document_no"),
            })
    return skipped


def _plan_authorized_rows(candidates, project, panels, errors, identities, *, lock_existing, can_add, can_edit):
    """Remove invalid groups first. Rebuild shared cover and ATA evidence after each exclusion."""
    skipped = []
    while True:
        panel_errors = []
        rows, panel_warnings = _plan_panel_states(panels, candidates, panel_errors, identities)
        planned, cover_errors, cover_warnings, snapshot = plan_covers(rows, project, lock_existing=lock_existing)
        if cover_errors:
            errors.extend(cover_errors)
            excluded = cover_errors
        else:
            errors.extend(panel_errors)
            denied = _permission_skips(rows, can_add=can_add, can_edit=can_edit)
            if not denied:
                return planned, panel_warnings + cover_warnings, snapshot, tuple(skipped)
            skipped.extend(denied)
            excluded = panel_errors + denied
        rejected = {(item["row"], item["positions"][0]["line"]) for item in excluded}
        candidates = [(row, selection) for row, selection in candidates
                      if (row.row_number, row.positions[0]["line"]) not in rejected]


def prepare_tabular_plan(
    source_rows, project, request, *, mapping, lock_existing=False, doors=False,
) -> ImportPlan:
    """Validate, match and plan an immutable source before applying any writes."""
    report_import_progress(request, "matching")
    panels = ImportPanels(project, lock_existing=lock_existing)
    parts = []
    errors = []
    cover_sources = defaultdict(set)
    cover_labels = {}
    row_limit = max(int(settings.AWCENTER_MAX_COMPDOC_IMPORT_ROWS), 1)
    source_count = 0
    editable = "workbook_project" in mapping
    for number, source in source_rows:
        source_count += 1
        expanded = expand(number, source, row_limit - len(parts), grouped=not editable)
        parts.extend(expanded)
        cover = expanded[0].key("cover_page_no")
        if cover:
            cover_sources[cover].add(number)
            label = str(expanded[0].values["cover_page_no"]).strip()
            cover_labels[cover] = min(label, cover_labels.get(cover, label))
    candidates, identities = _prepare_candidates(
        parts, project, request, errors, lock_existing=lock_existing, editable=editable,
    )
    report_import_progress(request, "checking")
    if lock_existing:
        require_project_features(project, "doors" if doors else "office")
        require_compliance_permission(request.user, project, "read")
        require_compliance_permission(request.user, project, "integrate" if doors else "add")
    planned, warnings, snapshot, skipped = _plan_authorized_rows(
        candidates, project, panels, errors, identities, lock_existing=lock_existing,
        can_add=has_compliance_permission(request.user, project, "add"),
        can_edit=has_compliance_permission(request.user, project, "edit"),
    )
    repeated = tuple({"row": min(numbers), "source_rows": sorted(numbers), "code": "IMPORT_SHARED_COVER_NUMBER",
                      "fields": {"cover_page_no": cover_labels[cover]}}
                     for cover, numbers in sorted(cover_sources.items()) if len(numbers) > 1)
    # Only accepted documents contribute suggestions. A single physical source
    # row can produce several documents but its edits should be shown just once.
    corrections = {(item["row"], item["code"]): item for row in planned for item in row.corrections}
    warnings = tuple(corrections[key] for key in sorted(corrections)) + warnings + repeated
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
        planned, tuple(sorted(errors, key=lambda item: item["row"])), mapping,
        panels.changes(row.panel_state for row in planned), panels.snapshot, changes,
        tuple(sorted({number for row in planned if row.status_value == "unknown" for number in row.source_rows})),
        warnings, source_count, snapshot, skipped,
    )


def _editable_status(value, target, labels, statuses_by_label):
    key = value.casefold()
    if target and key == workbook_status_label(target.status, labels).casefold():
        return target.status
    if len(matches := statuses_by_label[key]) == 1:
        return matches[0]
    raise ValidationError({"status": "Enter a unique status label from this project's status list."})


def _document_payload(values, *, editable=False):
    name = values.get("document_name")
    if not name:
        raise ValidationError({"document_name": "Document name is required."})
    payload = {
        field: values[field] for field in MODEL_FIELDS
        if field in values and (editable or values[field] not in (None, ""))
    }
    if "company" in values:
        payload["company"] = values["company"] or ""
    if "document_issue" in values:
        payload["document_issue"] = values["document_issue"]
    cover = {"number": values.get("cover_page_no") or ""}
    if "cover_page_issue" in values:
        cover["issue"] = values["cover_page_issue"]
    payload["cover_page"] = cover
    for field in ("target_date", "revised_target_date", "release_date"):
        if field in values:
            payload[field] = values[field]
    status, status_label = normalize_status(values.get("status"))
    effective_date = values.get("effective_date")
    return {
        "payload": payload,
        "status": status,
        "status_label": status_label,
        "status_provided": bool(values.get("status")) if editable else "status" in values,
        "explicit_effective_date": effective_date is not None,
        "workflow_events": (PlannedWorkflowEvent(status, effective_date or timezone.localdate()),),
    }


def _import_moc_tokens(value):
    """Parse individual methods before merging all rows of the same document.

    Excel may return an integral float for a numeric cell in a sparse column.
    Text decimals and adjacent digits are not lists of compliance methods.
    """
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if text.upper() == "M":
        return ["M"]
    if re.fullmatch(r"[0-9](?:[\s,;/|\-]+[0-9])*", text):
        return re.findall(r"[0-9]", text)
    raise ValidationError({
        "moc": "Use a digit from 0 to 9, M, or separator-delimited single digits.",
    })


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
    text = str(value).strip()
    if text.startswith("["):
        try:
            items = json.loads(text)
        except (ValueError, RecursionError):
            pass
        else:
            if isinstance(items, list) and all(isinstance(item, str) for item in items):
                return items
    return [part.strip() for part in re.split(r"[;,\n]", text) if part.strip()]


def _read_editable_list(value):
    # Only CR/LF delimit entries. Punctuation and Unicode line separators can be literal text.
    return [line.strip() for line in re.split(r"\r\n|[\r\n]", str(value)) if line.strip()]


def _payload_identity(payload, panels):
    return identity_key(payload["document_name"], payload.get("document_no"), payload.get("company"), panels)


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
    if cover_data and cover_changed(target.cover_page, cover_data):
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
            "row": row.row_number, "positions": list(row.positions),
            "action": row.action,
            "target": str(row.target.pk) if row.target else None,
            "version": row.target.version if row.target else None,
            "identity": _payload_identity(row.payload, _state_panels(row.panel_state)),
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
            "errors": plan.errors, "warnings": plan.warnings, "covers": plan.cover_snapshot,
            "total_rows": plan.total_rows, "skipped": plan.skipped,
        },
        sort_keys=True, separators=(",", ":"), default=str,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def create_confirmation(uploaded_file, user, project, plan, column_mapping=None):
    return signing.dumps(
        {
            "version": 1,
            "sha256": calculate_upload_sha256(uploaded_file),
            "user_id": str(user.pk),
            "project": project.slug,
            "database_fingerprint": plan_fingerprint(plan),
            "column_mapping": column_mapping,
        },
        salt=CONFIRMATION_SALT,
        compress=True,
    )


def confirmation_error(code, message):
    # Expose the action code at the top level while retaining the form field error.
    return ValidationError({"code": code, "detail": message, "confirmation_token": message}, code=code)


def load_confirmation(token, *, salt):
    """Only expiry of a signed preview should trigger an automatic refresh."""
    if not token:
        raise confirmation_error(
            "COMPDOC_IMPORT_CONFIRMATION_REQUIRED", "Import preview confirmation is required.",
        )
    try:
        return signing.loads(
            token, salt=salt,
            max_age=max(int(settings.COMPDOC_IMPORT_PREVIEW_TTL_SECONDS), 1),
        )
    except signing.SignatureExpired as error:
        raise confirmation_error(
            "COMPDOC_IMPORT_PREVIEW_EXPIRED", "Import preview expired.",
        ) from error
    except signing.BadSignature as error:
        raise confirmation_error(
            "COMPDOC_IMPORT_PREVIEW_INVALID", "Import preview is invalid.",
        ) from error


def verify_confirmation(token, uploaded_file, user, project, column_mapping=None):
    payload = load_confirmation(token, salt=CONFIRMATION_SALT)
    identity_matches = all(
        (
            payload.get("version") == 1,
            payload.get("column_mapping") == column_mapping,
            payload.get("sha256") == calculate_upload_sha256(uploaded_file),
            payload.get("user_id") == str(user.pk),
            payload.get("project") == project.slug,
            SHA256_PATTERN.fullmatch(str(payload.get("database_fingerprint", ""))),
        )
    )
    if not identity_matches:
        raise confirmation_error(
            "COMPDOC_IMPORT_PREVIEW_MISMATCH", "Workbook does not match the reviewed preview.",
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
            "source_sha256": calculate_upload_sha256(uploaded_file),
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
            report_import_progress(request, "finalizing")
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
    audit.total_rows = plan.total_rows
    counts = plan.counts
    for field, value in counts.items():
        setattr(audit, field, value)
    audit.error_summary = list(plan.errors)[:100]
    audit.skipped_summary = list(plan.skipped)[:100]
    audit.warning_count = len(plan.warnings)
    audit.warning_summary = list(plan.warnings)[:100]
    audit.status = (
        ImportAudit.Status.PARTIAL
        if (plan.errors or plan.skipped) and plan.rows
        else ImportAudit.Status.FAILED
        if plan.errors or plan.skipped
        else ImportAudit.Status.SUCCESS
    )
    audit.completed_at = timezone.now()
    audit.duration_ms = max(int((audit.completed_at - audit.started_at).total_seconds() * 1000), 0)
    audit.save()


def _apply_plan(plan, project, request, audit):
    changes = tuple(row for row in plan.rows if row.action != "unchanged")
    report_import_progress(request, "saving", 0, len(changes))
    panels = apply_panel_changes(plan.panel_changes, project)
    statuses = {}
    for row in plan.rows:
        statuses.setdefault(row.status_value, row.status_label)
        for event in row.workflow_events:
            statuses.setdefault(event.status, event.status.replace("_", " ").title())
    for value, label in statuses.items():
        ensure_status(project, value, label)
    for index, row in enumerate(changes):
        if index:
            report_import_progress(request, "saving", index, len(changes))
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
            context={"request": request, "project": project, "confirmed_import": True},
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
            )
        for workflow_event in row.workflow_events:
            document, _event = transition_document(
                project=project,
                document_id=document.pk,
                expected_version=document.version,
                new_status=workflow_event.status,
                effective_date=workflow_event.effective_date,
                reason=f"Compliance import {audit.pk}",
                user=request.user,
                source=WorkflowEvent.Source.IMPORT,
            )
    report_import_progress(request, "saving", len(changes), len(changes))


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
