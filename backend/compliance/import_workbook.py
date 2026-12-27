"""Decode AW Center's editable workbook to the existing import planner inputs."""

from collections import defaultdict

from rest_framework.exceptions import ValidationError

from awcenter.spreadsheet_security import SpreadsheetLimitError, validate_worksheet_bounds

from .compdoc_import import normalize_header
from .identity import identity_value
from .import_groups import UNREADABLE_CELL, number_text
from .import_panels import SourcePanels
from .workbook_format import (
    FORMAT_TAG, FORMAT_VERSION, IDENTITY_COLUMNS, MAX_PANEL_ROWS, METADATA_SHEET,
    PANEL_HEADERS, PANELS_SHEET, REGISTER_HEADERS, REGISTER_SHEET,
)


_REGISTER_FIELDS = {normalize_header(label): field for field, label in REGISTER_HEADERS.items()}
_WORKBOOK_ONLY_COLUMNS = IDENTITY_COLUMNS | {"document_reference"}
_EDITABLE_COLUMNS = REGISTER_HEADERS.keys() - _WORKBOOK_ONLY_COLUMNS
_MAX_COLUMNS = 100


def read_editable_workbook(workbook, row_limit, column_mapping, target_fields):
    """Return None for other workbooks, allowing the legacy reader to map them."""
    if METADATA_SHEET not in workbook.sheet_names and not {REGISTER_SHEET, PANELS_SHEET} <= set(workbook.sheet_names):
        return None
    project = _read_metadata(workbook)
    rows = _read_rows(workbook, REGISTER_SHEET, row_limit)
    headers = _read_register_header(next(rows, ()), column_mapping)
    missing = [] if any(field == "document_name" for _, field in headers) else ["document_name"]
    mapping = {
        "header_row": 1,
        "mapped_columns": [
            {"source": name, "target": field} for name, field in headers if field in _EDITABLE_COLUMNS
        ],
        "unmapped_columns": [name for name, field in headers if field is None and name],
        "missing_columns": missing,
        "source_columns": [name for name, field in headers if name and field not in _WORKBOOK_ONLY_COLUMNS],
        "target_fields": [field for field in target_fields if field["key"] in _EDITABLE_COLUMNS],
        "workbook_project": project,
    }
    if missing:
        return (), mapping
    profiles = _read_panel_rows(workbook)
    documents = tuple(_read_documents(rows, tuple(field for _, field in headers), profiles))
    if profiles:
        row = min(first_row for first_row, _ in profiles.values())
        raise _invalid(f"{PANELS_SHEET}, row {row}: the document reference is missing from {REGISTER_SHEET}.")
    return documents, mapping


def _invalid(detail):
    return ValidationError({"file": detail, "code": "COMPDOC_IMPORT_WORKBOOK_INVALID"})


def _read_metadata(workbook):
    if METADATA_SHEET not in workbook.sheet_names or REGISTER_SHEET not in workbook.sheet_names:
        raise _invalid("The editable workbook is missing a required sheet. Use a fresh Compliance Documents export.")
    rows = _read_rows(workbook, METADATA_SHEET, 1, max_columns=2)
    if next(rows, ()) != (FORMAT_TAG, FORMAT_VERSION):
        raise _invalid("The editable workbook version is unsupported.")
    row = next(rows, ())
    if len(row) != 2 or row[0] != "Proje" or not isinstance(row[1], str) or not row[1]:
        raise _invalid("The editable workbook is missing its project.")
    return row[1]


def _read_rows(workbook, sheet_name, data_rows, *, max_columns=_MAX_COLUMNS):
    unreadable = {}
    try:
        validate_worksheet_bounds(workbook, sheet_name=sheet_name, max_rows=data_rows + 1,
                                  max_columns=max_columns, unreadable_cells=unreadable)
    except SpreadsheetLimitError as error:
        limit = data_rows if error.limit_kind == "rows" else max_columns
        raise ValidationError({
            "file": f"{sheet_name} exceeds the {limit:,}-{error.limit_kind.rstrip('s')} import limit.",
        }, code=f"IMPORT_{error.limit_kind.rstrip('s').upper()}_LIMIT") from error
    sheet = workbook.book[sheet_name]
    sheet.reset_dimensions()
    for number, values in enumerate(sheet.values, 1):
        invalid_columns = unreadable.get(number, ())
        if invalid_columns:
            values = tuple(UNREADABLE_CELL if index in invalid_columns else value
                           for index, value in enumerate(values, 1))
        yield values


def _read_register_header(values, column_mapping):
    if UNREADABLE_CELL in values:
        raise _invalid(f"{REGISTER_SHEET}: invalid column headings.")
    names = [str(value).strip() if value is not None else "" for value in values]
    fields = [_REGISTER_FIELDS.get(normalize_header(name)) for name in names]
    known = {field for field in fields if field}
    named = [name for name in names if name]
    if len(known) != sum(bool(field) for field in fields) or len(set(named)) != len(named):
        raise _invalid(f"{REGISTER_SHEET}: each column heading must be unique.")
    if not IDENTITY_COLUMNS <= known:
        raise _invalid(f"{REGISTER_SHEET}: the workbook's record identity columns are missing.")
    choices = column_mapping if column_mapping is not None else dict(zip(names, fields))
    editable_sources = {name for name, field in zip(names, fields) if name and field not in _WORKBOOK_ONLY_COLUMNS}
    if column_mapping is not None and (set(choices) - editable_sources or set(choices.values()) - _EDITABLE_COLUMNS):
        raise ValidationError({"mapping": "Map only supported editable fields of this workbook."})
    # Preserve empty column positions and do not let manual mappings change record identity.
    return [(name, field if field in _WORKBOOK_ONLY_COLUMNS else choices.get(name))
            for name, field in zip(names, fields)]


def _read_panel_rows(workbook):
    if PANELS_SHEET not in workbook.sheet_names:
        return None
    rows = _read_rows(workbook, PANELS_SHEET, MAX_PANEL_ROWS)
    header = next(rows, ())
    if UNREADABLE_CELL in header:
        raise _invalid(f"{PANELS_SHEET}: invalid column headings.")
    headings = tuple(normalize_header(value) for value in header)
    required = tuple(normalize_header(value) for value in PANEL_HEADERS)
    if any(headings.count(name) != 1 for name in required):
        raise _invalid(f"{PANELS_SHEET}: keep its document reference, panel and ATA columns.")
    positions = tuple(headings.index(name) for name in required)
    data = defaultdict(list)
    for number, values in enumerate(rows, 2):
        reference, panel, ata = (values[i] if i < len(values) else None for i in positions)
        if UNREADABLE_CELL in (reference, panel, ata):
            raise _invalid(f"{PANELS_SHEET}, row {number}: fix the spreadsheet error or uncached formula.")
        if _blank(panel) and _blank(ata):
            continue
        key = _reference(reference)
        if not key:
            raise _invalid(f"{PANELS_SHEET}, row {number}: enter a document reference.")
        data[key].append((number, None if _blank(panel) else panel, None if _blank(ata) else ata))
    return {
        reference: (rows[0][0], _panel_profile(rows)) for reference, rows in data.items()
    }


def _panel_profile(rows):
    try:
        return SourcePanels.from_workbook_pairs((panel, ata) for _, panel, ata in rows)
    except ValidationError as error:
        row = rows[0][0]
        raise ValidationError({"file": f"{PANELS_SHEET}, starting at row {row}: fix its panel or ATA assignments.",
                               "fields": error.detail}) from error


def _blank(value):
    return value is None or isinstance(value, str) and not value.strip()


def _reference(value):
    return identity_value(number_text(value))


def _read_documents(rows, fields, profiles):
    used_references = set()
    empty_panels = SourcePanels.from_workbook_pairs(())
    for number, cells in enumerate(rows, 2):
        values = {field: cells[index] if index < len(cells) else None
                  for index, field in enumerate(fields) if field}
        reference = values.pop("document_reference", None)
        if all(_blank(value) for value in values.values()):
            continue
        if profiles is not None:
            if reference is UNREADABLE_CELL:
                raise _invalid(f"{REGISTER_SHEET}, row {number}: fix the document reference cell.")
            key = _reference(reference)
            if not key and not _blank(values.get("id")):
                raise _invalid(f"{REGISTER_SHEET}, row {number}: keep the existing document reference.")
            if key in used_references:
                raise _invalid(f"{REGISTER_SHEET}, row {number}: use a distinct document reference.")
            if key:
                used_references.add(key)
            _, values["panel_assignments"] = profiles.pop(key, (None, empty_panels))
        yield number, values
