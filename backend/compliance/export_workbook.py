"""Build the downloadable Compliance Documents workbook."""

import json
from collections import Counter
from datetime import date
from math import ceil

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, DataBarRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from awcenter.spreadsheet_security import FORMULA_PREFIXES

from .models import DocumentStatus
from .panel_assignments import document_panel_data
from .status_catalog import display_status_label


COLUMN_WIDTHS = {
    "id": 38, "record_version": 16, "document_name": 44, "panel": 24, "ata": 14,
    "panel_assignments": 42, "signature_panel": 26, "cover_page_no": 23, "cover_page_issue": 16,
    "document_no": 24, "document_issue": 16, "responsible": 25, "cat": 15, "moc": 10,
    "mom_no": 20, "requirements": 42, "status": 25, "effective_date": 18, "target_date": 18,
    "revised_target_date": 22, "release_date": 18, "notes": 52,
}
TECHNICAL_COLUMNS = {"id", "record_version", "panel_assignments"}
CENTERED_COLUMNS = {"ata", "cover_page_issue", "document_issue", "cat", "moc"}
DATE_FORMAT = "DD.MM.YYYY"
NAVY = "FF173047"
TEAL = "FF186B77"
INK = "FF243849"
MUTED = "FF54697E"
WHITE = "FFFFFFFF"
STATUS_FILLS = {
    "authority_approved": "FFE2F2E8",
    "authority_review": "FFFFF0CA",
    "airworthiness_review": "FFFCE8DA",
    "to_be_updated": "FFE4EEFC",
    "to_be_re-submitted": "FFE4EEFC",
}

HEADER_FONT = Font(name="Calibri", size=10, bold=True, color=WHITE)
BODY_FONT = Font(name="Calibri", size=10, color=INK)
IDENTITY_FONT = Font(name="Calibri", size=10, bold=True, color=NAVY)
HEADER_FILL = PatternFill("solid", fgColor=NAVY)
ACCENT_FILL = PatternFill("solid", fgColor=TEAL)
ROW_FILLS = (PatternFill("solid", fgColor=WHITE), PatternFill("solid", fgColor="FFF1F5F9"))
HEADER_ALIGNMENT = Alignment(horizontal="center", vertical="center", wrap_text=True)
TEXT_ALIGNMENT = Alignment(vertical="top", wrap_text=True)
CENTERED_ALIGNMENT = Alignment(horizontal="center", vertical="top", wrap_text=True)


class ExportCellLimitError(ValueError):
    pass


def create_compliance_workbook(documents, project):
    workbook = Workbook()
    register = workbook.active
    register.title = "Compliance Documents"
    register.append(list(COLUMN_WIDTHS))
    counts = Counter()
    for row_index, document in enumerate(documents, 2):
        _write_document(register, row_index, document)
        counts[document.status or "unknown"] += 1

    _format_register(register)
    _write_overview(workbook.create_sheet("Overview"), project, counts)
    return workbook


def _write_document(sheet, row_index, document):
    record = _export_document_row(document)
    fill = ROW_FILLS[row_index % 2]
    lines = 1
    for column, (field, width) in enumerate(COLUMN_WIDTHS.items(), 1):
        value = record[field]
        if isinstance(value, str) and len(value) > 32767:
            raise ExportCellLimitError(
                f"The {field} field of document {document.pk} exceeds the Excel cell limit."
            )
        cell = sheet.cell(row_index, column, value)
        _keep_literal_text(cell)
        cell.font = IDENTITY_FONT if field == "document_name" else BODY_FONT
        cell.fill = fill
        if isinstance(value, date):
            cell.number_format = DATE_FORMAT
            cell.alignment = CENTERED_ALIGNMENT
        else:
            cell.alignment = CENTERED_ALIGNMENT if field in CENTERED_COLUMNS else TEXT_ALIGNMENT
            if value and isinstance(value, str) and field not in TECHNICAL_COLUMNS:
                lines = max(lines, _estimated_lines(value, width))
    if lines > 1:
        sheet.row_dimensions[row_index].height = min(lines, 6) * 14 + 4


def _format_register(sheet):
    sheet.sheet_view.showGridLines = False
    sheet.sheet_format.defaultRowHeight = 18
    sheet.row_dimensions[1].height = 30
    sheet.freeze_panes = "D2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.print_title_rows = "1:1"
    sheet.print_title_cols = "C:C"
    sheet.print_area = sheet.dimensions
    sheet.page_setup.orientation = sheet.ORIENTATION_LANDSCAPE
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.oddFooter.right.text = "Page &P of &N"

    for column, (field, width) in enumerate(COLUMN_WIDTHS.items(), 1):
        letter = get_column_letter(column)
        dimension = sheet.column_dimensions[letter]
        dimension.width = width
        dimension.hidden = field in TECHNICAL_COLUMNS
        cell = sheet.cell(1, column)
        cell.font = HEADER_FONT
        cell.fill = ACCENT_FILL if field in {"document_name", "status"} else HEADER_FILL
        cell.alignment = HEADER_ALIGNMENT
        if field == "status" and sheet.max_row > 1:
            for status, color in STATUS_FILLS.items():
                sheet.conditional_formatting.add(
                    f"{letter}2:{letter}{sheet.max_row}",
                    # Excel reads the background color from differential fills.
                    CellIsRule(operator="equal", formula=[f'"{status}"'], fill=PatternFill(bgColor=color)),
                )


def _write_overview(sheet, project, counts):
    sheet.sheet_view.showGridLines = False
    sheet.sheet_format.defaultRowHeight = 18
    for column, width in (("A", 3), ("B", 48), ("C", 16), ("D", 25)):
        sheet.column_dimensions[column].width = width

    sheet["B2"] = "Compliance Documents"
    sheet["B2"].font = Font(name="Calibri", size=14, bold=True, color=NAVY)
    sheet.row_dimensions[2].height = 27
    for row, label in ((3, "Project"), (4, "Exported")):
        sheet.cell(row, 2, label).font = Font(name="Calibri", size=10, color=MUTED)
        sheet.merge_cells(start_row=row, start_column=3, end_row=row, end_column=4)
        sheet.cell(row, 3).font = BODY_FONT
    sheet["C3"] = project.name
    _keep_literal_text(sheet["C3"])
    sheet["C3"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    sheet.row_dimensions[3].height = max(18, _estimated_lines(project.name, 41) * 14 + 4)
    sheet["C4"] = timezone.localtime().replace(tzinfo=None)
    sheet["C4"].number_format = f"{DATE_FORMAT} HH:MM"
    sheet["C4"].alignment = Alignment(horizontal="left", vertical="center")

    total = sum(counts.values())
    sheet["B6"] = "Active documents"
    sheet["C6"] = total
    sheet["C6"].number_format = "#,##0"
    for cell in sheet["B6:D6"][0]:
        cell.fill = ACCENT_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center", horizontal="left")
    sheet["C6"].font = Font(name="Calibri", size=16, bold=True, color=WHITE)
    sheet["C6"].alignment = HEADER_ALIGNMENT
    sheet.row_dimensions[6].height = 32

    for column, label in enumerate(("Status", "Documents", "Share of export"), 2):
        cell = sheet.cell(8, column, label)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGNMENT
    sheet.row_dimensions[8].height = 24

    labels = {
        value: display_status_label(value, label)
        for value, label in DocumentStatus.objects.filter(project=project, value__in=counts).values_list("value", "label")
    }
    distribution = sorted(
        ((labels.get(value, value.replace("_", " ").title()), count) for value, count in counts.items()),
        key=lambda item: (-item[1], item[0].casefold(), item[0]),
    )
    for row, (label, count) in enumerate(distribution, 9):
        label_cell = sheet.cell(row, 2, label)
        _keep_literal_text(label_cell)
        sheet.cell(row, 3, count).number_format = "#,##0"
        sheet.cell(row, 4, count / total).number_format = "0.0%"
        for cell in sheet[f"B{row}:D{row}"][0]:
            cell.font = BODY_FONT
            cell.fill = ROW_FILLS[(row + 1) % 2]
            cell.alignment = TEXT_ALIGNMENT if cell.column == 2 else CENTERED_ALIGNMENT
        sheet.row_dimensions[row].height = max(18, _estimated_lines(label, 48) * 14 + 4)
    if distribution:
        sheet.conditional_formatting.add(
            f"D9:D{sheet.max_row}",
            DataBarRule(start_type="num", start_value=0, end_type="num", end_value=1, color="FF99D1D4"),
        )
    else:
        sheet["B9"] = "No active documents"
        sheet["B9"].font = BODY_FONT

    sheet.print_area = f"B2:D{sheet.max_row}"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.orientation = sheet.ORIENTATION_PORTRAIT
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_options.horizontalCentered = True


def _keep_literal_text(cell):
    if isinstance(cell.value, str):
        # Explicit OOXML text preserves formula-like strings and Excel error literals.
        cell.data_type = "s"
        cell.quotePrefix = cell.value.lstrip()[:1] in FORMULA_PREFIXES


def _estimated_lines(value, width):
    return sum(max(1, ceil(len(line) / (width - 3))) for line in value.split("\n"))


def _export_list(items):
    if any(any(char in value for char in ";,\n") or value.startswith("[") for value in items or ()):
        return json.dumps(items, ensure_ascii=False)
    return "; ".join(items or ())


def _export_document_row(document):
    state = document_panel_data(document)
    assignments = state["panel_assignments"]
    chapters = {code for item in assignments for code in item["ata_chapters"]}
    chapters.update(state["unassigned_ata_chapters"])
    exported_state = {
        **state,
        "panel_assignments": [
            {"name": item["name"], "ata_chapters": item["ata_chapters"]} for item in assignments
        ],
    }
    return {
        "id": str(document.pk),
        "record_version": document.version,
        "document_name": document.document_name,
        "panel": "\n".join(item["name"] for item in assignments),
        "ata": "\n".join(sorted(chapters)),
        "panel_assignments": json.dumps(exported_state, ensure_ascii=False, separators=(",", ":")),
        "signature_panel": _export_list(document.signature_panel),
        "cover_page_no": document.cover_page.number,
        "cover_page_issue": document.cover_page.issue,
        "document_no": document.document_no,
        "document_issue": document.document_issue,
        "responsible": document.responsible,
        "cat": document.cat,
        "moc": document.moc,
        "mom_no": document.mom_no,
        "requirements": _export_list(document.requirements),
        "status": document.status,
        "effective_date": document.current_effective_date,
        "target_date": document.target_date,
        "revised_target_date": document.revised_target_date,
        "release_date": document.release_date,
        "notes": document.notes,
    }
