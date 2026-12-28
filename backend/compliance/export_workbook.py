"""Build the downloadable Compliance Documents workbook."""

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
from .workbook_format import (
    FORMAT_TAG, FORMAT_VERSION, IDENTITY_COLUMNS, MAX_PANEL_ROWS, METADATA_SHEET,
    PANEL_HEADERS, PANELS_SHEET, REGISTER_HEADERS, REGISTER_SHEET, TEXT_COLUMNS, workbook_status_label,
)


COLUMN_WIDTHS = {
    "id": 38, "record_version": 16, "document_name": 44, "document_reference": 20,
    "signature_panel": 26, "cover_page_no": 23, "cover_page_issue": 16,
    "document_no": 24, "document_issue": 16, "responsible": 25, "cat": 15, "moc": 10,
    "mom_no": 20, "requirements": 42, "status": 25, "effective_date": 18, "target_date": 18,
    "revised_target_date": 22, "release_date": 18, "notes": 52, "company": 28,
}
CENTERED_COLUMNS = {"cover_page_issue", "document_issue", "cat", "moc"}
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


class ExportPanelLimitError(ValueError):
    pass


def create_compliance_workbook(documents, project):
    workbook = Workbook()
    register = workbook.active
    register.title = REGISTER_SHEET
    register.append([REGISTER_HEADERS[field] for field in COLUMN_WIDTHS])
    panels = workbook.create_sheet(PANELS_SHEET)
    panels.append(PANEL_HEADERS)
    labels = dict(DocumentStatus.objects.filter(project=project).values_list("value", "label"))
    counts = Counter()
    panel_row = 2
    for row_index, document in enumerate(documents, 2):
        reference = f"B-{row_index - 1}"
        _write_document(register, row_index, document, reference, labels)
        panel_row = _write_panel_rows(panels, panel_row, reference, document_panel_data(document))
        counts[document.status or "unknown"] += 1

    _format_register(register, labels)
    _format_panels(panels)
    _write_overview(workbook.create_sheet("Overview"), project, counts, labels)
    _write_metadata(workbook.create_sheet(METADATA_SHEET), project)
    return workbook


def _write_document(sheet, row_index, document, reference, labels):
    record = _export_document_row(document, reference, labels)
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
            if field in TEXT_COLUMNS:
                cell.number_format = "@"
            cell.alignment = CENTERED_ALIGNMENT if field in CENTERED_COLUMNS else TEXT_ALIGNMENT
            if value and isinstance(value, str) and field not in IDENTITY_COLUMNS:
                lines = max(lines, _estimated_lines(value, width))
    if lines > 1:
        sheet.row_dimensions[row_index].height = min(lines, 6) * 14 + 4


def _format_register(sheet, labels):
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
        dimension.hidden = field in IDENTITY_COLUMNS
        cell = sheet.cell(1, column)
        cell.font = HEADER_FONT
        cell.fill = ACCENT_FILL if field in {"document_name", "status"} else HEADER_FILL
        cell.alignment = HEADER_ALIGNMENT
        if field == "status" and sheet.max_row > 1:
            for status, color in STATUS_FILLS.items():
                label = workbook_status_label(status, labels).replace('"', '""')
                sheet.conditional_formatting.add(
                    f"{letter}2:{letter}{sheet.max_row}",
                    # Excel reads the background color from differential fills.
                    CellIsRule(operator="equal", formula=[f'"{label}"'], fill=PatternFill(bgColor=color)),
                )


def _write_panel_row(sheet, row, reference, panel, ata):
    if row > MAX_PANEL_ROWS + 1:
        raise ExportPanelLimitError(f"The workbook exceeds the {MAX_PANEL_ROWS:,}-row panel assignment limit.")
    for column, value in enumerate((reference, panel, ata), 1):
        cell = sheet.cell(row, column, value)
        _keep_literal_text(cell)
        cell.number_format = "@"


def _write_panel_rows(sheet, row, reference, state):
    for panel in state["panel_assignments"]:
        for ata in panel["ata_chapters"] or (None,):
            _write_panel_row(sheet, row, reference, panel["name"], ata)
            row += 1
    for ata in state["unassigned_ata_chapters"]:
        _write_panel_row(sheet, row, reference, None, ata)
        row += 1
    return row


def _format_panels(sheet):
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column, width in enumerate((22, 45, 25), 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
        cell = sheet.cell(1, column)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGNMENT


def _write_metadata(sheet, project):
    sheet.append((FORMAT_TAG, FORMAT_VERSION))
    sheet.append(("Proje", project.slug))
    _keep_literal_text(sheet["B2"])
    sheet.sheet_state = "veryHidden"


def _write_overview(sheet, project, counts, labels):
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

    distribution = sorted(
        ((workbook_status_label(value, labels), count) for value, count in counts.items()),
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

    help_row = 11 + len(distribution)
    for offset, message in enumerate((
        "Belge düzenleme",
        "Belgeleri ilk sayfada düzenleyin. Boş bıraktığınız isteğe bağlı alanlar temizlenir.",
        "Her satıra tek şirket yazın. Company sütununu kaldırırsanız mevcut şirket bilgisi korunur.",
        "Gereksinimler ve İmza Panelleri hücrelerinde her öğeyi ayrı satıra yazın.",
        "Panel Atamaları sayfasında aynı Belge Referansını kullanın. Bir satıra bir Panel ve ATA girin.",
        "Bir belge satırını dosyadan çıkarırsanız belge AW Center'da kalır. O belgeye ait panel satırlarını da çıkarın.",
        "Durum Tarihi yeni durumun yürürlük tarihidir. Önceki durum tarihleri geçmişte saklanır.",
    )):
        row = help_row + offset
        sheet.merge_cells(start_row=row, start_column=2, end_row=row, end_column=4)
        cell = sheet.cell(row, 2, message)
        cell.font = HEADER_FONT if offset == 0 else BODY_FONT
        cell.alignment = TEXT_ALIGNMENT
        if offset == 0:
            cell.fill = HEADER_FILL
        sheet.row_dimensions[row].height = 28 if offset else 18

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


def _export_document_row(document, reference, labels):
    return {
        "id": str(document.pk),
        "record_version": str(document.version),
        "document_reference": reference,
        "document_name": document.document_name,
        "company": document.company,
        "signature_panel": "\n".join(document.signature_panel or ()),
        "cover_page_no": document.cover_page.number,
        "cover_page_issue": document.cover_page.issue,
        "document_no": document.document_no,
        "document_issue": document.document_issue,
        "responsible": document.responsible,
        "cat": document.cat,
        "moc": document.moc_text,
        "mom_no": document.mom_no,
        "requirements": "\n".join(document.requirements or ()),
        "status": workbook_status_label(document.status, labels),
        "effective_date": document.current_effective_date,
        "target_date": document.target_date,
        "revised_target_date": document.revised_target_date,
        "release_date": document.release_date,
        "notes": document.notes,
    }
