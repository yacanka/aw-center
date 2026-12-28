import re
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from docx import Document
from docxtpl import DocxTemplate
from rest_framework.exceptions import ValidationError

from awcenter.spreadsheet_security import WORKBOOK_READ_ERRORS, workbook_read_detail
from jobs.artifacts import materialize_job_input, temporary_output
from jobs.contracts import JobExecutionFailure, JobExecutionResult
from jobs.execution import update_progress
from projects.configuration import ProjectConfigurationError
from projects.configuration import cover_rule

REQUIRED_COLUMNS = [
    "Cover Page Number", "Cover Page Issue", "ATA Chapter", "Disciplines",
    "Technical Document Name", "CAT", "Requirements", "MoC",
    "Technical Document Number", "Technical Document Issue", "AS Name", "CVE Name",
]
IDENTITY_COLUMNS = ("Cover Page Number", "Cover Page Issue")
MAX_SKIPPED_DETAILS = 50


def inspect_workbook_columns(file_source):
    """Return canonical column names and missing required fields."""

    import pandas as pd
    try:
        frame = pd.read_excel(file_source, nrows=0)
        columns = [str(column).strip() for column in frame.columns]
        missing = [column for column in REQUIRED_COLUMNS if column.casefold() not in casefolded(columns)]
        return columns, missing
    except WORKBOOK_READ_ERRORS as error:
        raise ValidationError({"detail": workbook_read_detail(error), "code": "EXCEL_INVALID"}) from error
    except ImportError as error:
        raise ValidationError({
            "detail": "The server cannot read the workbook format. Save it as an XLSX file.",
            "code": "EXCEL_INVALID",
        }) from error
    finally:
        if hasattr(file_source, "seek"):
            file_source.seek(0)


def execute_cover_page_creation(job):
    """Create a ZIP of cover-page documents from one validated workbook."""

    input_path = materialize_job_input(job)
    output_path = temporary_output(".zip")
    result_ready = False
    try:
        rows, summary = load_cover_rows(input_path)
        create_cover_page_archive(job.id, rows, output_path)
        result_ready = True
        message = "Cover pages created."
        if summary["skipped_count"]:
            message = f"Created {len(rows)} cover pages. Skipped {summary['skipped_count']} incomplete rows."
        return JobExecutionResult(output_path, "cover-pages.zip", message, summary)
    except ProjectConfigurationError as error:
        raise JobExecutionFailure(
            "Private project configuration is unavailable or invalid.",
            "PROJECT_CONFIGURATION_UNAVAILABLE", True,
        ) from error
    finally:
        input_path.unlink(missing_ok=True)
        if not result_ready:
            output_path.unlink(missing_ok=True)


def load_cover_rows(input_path):
    """Load, canonicalize, and bound cover-page workbook rows."""

    import pandas as pd
    try:
        frame = pd.read_excel(input_path)
    except WORKBOOK_READ_ERRORS as error:
        raise JobExecutionFailure(workbook_read_detail(error, "the cover page workbook"), "EXCEL_INVALID") from error
    frame = canonicalize_columns(frame).fillna("")
    missing = frame[list(IDENTITY_COLUMNS)].apply(lambda values: values.astype(str).str.strip().eq(""))
    incomplete = missing.any(axis=1)
    complete = frame.loc[~incomplete]
    if complete.empty:
        raise JobExecutionFailure("No complete cover-page rows were found.", "COVER_PAGE_ROWS_EMPTY")
    if len(complete) > settings.COVER_PAGE_MAX_ROWS:
        raise JobExecutionFailure("The workbook exceeds the cover-page row limit.", "COVER_PAGE_ROW_LIMIT")
    # The original zero-based index excludes the header. Only report coordinates and known labels.
    skipped = len(frame) - len(complete)
    return complete, {
        "type": "cover_pages",
        "created_count": len(complete),
        "skipped_count": skipped,
        "warning_count": skipped,
        "skipped_rows": [
            {"row": int(index) + 2, "missing": [key for key in IDENTITY_COLUMNS if fields[key]]}
            for index, fields in missing.loc[incomplete].head(MAX_SKIPPED_DETAILS).iterrows()
        ],
    }


def canonicalize_columns(frame):
    """Map case-insensitive workbook columns to the canonical contract."""

    lookup = {str(column).strip().casefold(): column for column in frame.columns}
    missing = [column for column in REQUIRED_COLUMNS if column.casefold() not in lookup]
    if missing:
        raise JobExecutionFailure(
            f"Missing required columns: {', '.join(missing)}", "COVER_PAGE_COLUMNS_MISSING"
        )
    return frame.rename(columns={lookup[column.casefold()]: column for column in REQUIRED_COLUMNS})


def create_cover_page_archive(job_id, rows, output_path):
    """Render each workbook row into a bounded ZIP archive."""

    template_bytes = load_template_bytes()
    total = len(rows)
    project_label = resolve_project_label(str(rows.iloc[0]["Cover Page Number"]))
    with ZipFile(output_path, mode="w", compression=ZIP_DEFLATED) as archive:
        for index, (_, source_row) in enumerate(rows.iterrows(), start=1):
            row = build_template_row(source_row, project_label)
            archive.writestr(cover_filename(row, index), render_cover_page(row, template_bytes))
            progress = 10 + int(index / total * 80)
            update_progress(job_id, progress, f"Created cover page {index}/{total}.")
            enforce_archive_limit(output_path)


def build_template_row(source_row, project_label):
    """Convert canonical columns into template-safe lowercase placeholders."""

    row = {str(key).strip().lower().replace(" ", "_"): str(value) for key, value in source_row.items()}
    row["requirements"] = row["requirements"].strip().replace("\n", ", ").replace(",, ", ", ")
    row["project_name"] = project_label
    return row


def render_cover_page(row, template_bytes):
    """Render a trusted custom template or a safe built-in fallback."""

    buffer = BytesIO()
    if template_bytes:
        template = DocxTemplate(BytesIO(template_bytes))
        template.render(row, autoescape=True)
        template.save(buffer)
    else:
        built_in_cover_page(row).save(buffer)
    return buffer.getvalue()


def built_in_cover_page(row):
    """Create a readable fallback cover page without an external template."""

    document = Document()
    document.add_heading("Compliance Document Cover Page", level=1)
    document.add_paragraph(row["project_name"])
    table = document.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for label, value in row.items():
        cells = table.add_row().cells
        cells[0].text = label.replace("_", " ").title()
        cells[1].text = str(value)
    return document


def load_template_bytes():
    """Load the configured trusted template when it exists."""

    template_path = Path(settings.COVER_PAGE_TEMPLATE_PATH)
    return template_path.read_bytes() if template_path.is_file() else None


def cover_filename(row, index):
    """Build a traversal-safe and duplicate-safe archive entry name."""

    identifier = re.sub(r"[^A-Za-z0-9._-]+", "_", row["cover_page_number"]).strip("._")
    return f"{index:04d}-{identifier[:80] or 'cover-page'}.docx"


def resolve_project_label(cover_page_number):
    """Resolve a configured project label from a cover-page identifier."""

    policy = cover_rule()
    if policy["match_text"].upper() in cover_page_number.upper():
        return policy["match_label"]
    return policy["default_label"]


def enforce_archive_limit(output_path):
    """Stop archive growth before it consumes unbounded private storage."""

    if output_path.stat().st_size > settings.JOB_MAX_OUTPUT_BYTES:
        raise JobExecutionFailure("Generated archive exceeds the safety limit.", "JOB_OUTPUT_TOO_LARGE")


def casefolded(values):
    """Return a case-insensitive set of string values."""

    return {value.casefold() for value in values}
