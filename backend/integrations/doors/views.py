"""Pure, request-scoped DOORS script generation endpoints."""

from datetime import date, datetime

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import error_response
from awcenter.file_security import OOXML_WORKBOOK_POLICY, validate_request_upload

from .script_builder import build_script
from .serializers import ScriptGenerationSerializer

MAX_WORKBOOK_COLUMNS = 1_000
MAX_WORKBOOK_ROWS = 10_000
MAX_CELL_CHARACTERS = 32_767
MAX_SCRIPT_BYTES = 5 * 1024 * 1024
MAX_SCRIPT_SOURCE_BYTES = 2 * 1024 * 1024


class ScriptGenerationError(ValueError):
    """Represent a safe, user-actionable workbook conversion failure."""

    def __init__(self, detail, code, *, row=None, column=None, mapping=None):
        super().__init__(detail)
        self.detail = detail
        self.code = code
        # Only one-based source positions. Workbook contents and DXL never leave this boundary.
        positions = {"row": row, "column": column, "mapping": mapping}
        self.location = {name: value for name, value in positions.items() if value is not None}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_script(request):
    """Create bounded, escaped DXL from the first sheet of an OOXML workbook."""

    excel_file = validate_request_upload(request, "file", OOXML_WORKBOOK_POLICY)
    serializer = ScriptGenerationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        result = generate_dxl_script(
            excel_file,
            serializer.validated_data["json"],
            serializer.validated_data["mode"],
        )
    except ScriptGenerationError as error:
        return error_response(error.detail, error.code, errors=error.location or None, response_status=400)
    return Response(result)


def generate_dxl_script(excel_file, mappings, mode="update"):
    """Read one bounded worksheet and return a deterministic JSON-safe result."""

    numbered = [dict(item, mapping_number=index) for index, item in enumerate(mappings, start=1)]
    ordered_mappings = sorted(numbered, key=lambda item: not item["search"])
    rows, excel_row_numbers, date_rows = read_mapped_rows(excel_file, ordered_mappings)
    script = build_script(ordered_mappings, rows, excel_row_numbers, mode, date_rows)
    if len(script.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise ScriptGenerationError(
            "The generated script exceeds the safety limit.",
            "DOORS_SCRIPT_SIZE_LIMIT",
        )
    return {
        "script": script,
        "row_count": len(rows),
        "mapping_count": len(ordered_mappings),
    }


def read_mapped_rows(excel_file, mappings):
    """Return bounded rows and worksheet positions without executing formulas."""

    from openpyxl import load_workbook
    from awcenter.spreadsheet_security import WORKBOOK_READ_ERRORS, workbook_read_detail

    try:
        excel_file.seek(0)
        workbook = load_workbook(
            excel_file,
            read_only=True,
            data_only=True,
            keep_links=False,
        )
    except WORKBOOK_READ_ERRORS as error:
        raise ScriptGenerationError(
            workbook_read_detail(error, "the DOORS input workbook"),
            "DOORS_WORKBOOK_INVALID",
        ) from error

    try:
        worksheet = workbook.worksheets[0]
        validate_sheet_dimensions(worksheet)
        headers = read_headers(worksheet)
        positions = resolve_mapping_positions(headers, mappings)
        rows = []
        date_rows = []
        excel_row_numbers = []
        source_bytes = 0
        maximum_column = max(positions) + 1
        for excel_row_number, source_row in enumerate(
            worksheet.iter_rows(
                min_row=2,
                max_row=worksheet.max_row,
                max_col=maximum_column,
                values_only=True,
            ),
            start=2,
        ):
            row = [
                normalize_cell(source_row[position], row=excel_row_number, column=position + 1)
                for position in positions
            ]
            if any(row):
                dates = [calendar_date(source_row[position]) for position in positions]
                source_bytes += sum(len(value.encode("utf-8")) for value in row + dates)
                if source_bytes > MAX_SCRIPT_SOURCE_BYTES:
                    raise ScriptGenerationError(
                        "The generated script exceeds the safety limit.",
                        "DOORS_SCRIPT_SIZE_LIMIT",
                        row=excel_row_number,
                    )
                rows.append(row)
                date_rows.append(dates)
                excel_row_numbers.append(excel_row_number)
        if not rows:
            raise ScriptGenerationError(
                "The workbook has no mapped data rows.",
                "DOORS_WORKBOOK_EMPTY",
            )
        return rows, excel_row_numbers, date_rows
    except ScriptGenerationError:
        raise
    except WORKBOOK_READ_ERRORS as error:
        raise ScriptGenerationError(
            workbook_read_detail(error, "the mapped DOORS worksheet"),
            "DOORS_WORKBOOK_INVALID",
        ) from error
    finally:
        workbook.close()
        excel_file.seek(0)


def validate_sheet_dimensions(worksheet):
    """Reject sheets whose declared dimensions exceed conversion limits."""

    if worksheet.max_column < 1 or worksheet.max_row < 1:
        raise ScriptGenerationError("The workbook is empty.", "DOORS_WORKBOOK_EMPTY")
    if (
        worksheet.max_column > MAX_WORKBOOK_COLUMNS
        or worksheet.max_row - 1 > MAX_WORKBOOK_ROWS
    ):
        raise ScriptGenerationError(
            "The workbook exceeds the script generation limits.",
            "DOORS_WORKBOOK_SIZE_LIMIT",
        )


def read_headers(worksheet):
    """Read and normalize the first row as unique column names."""

    header_row = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    headers = [str(value).strip() if value is not None else "" for value in header_row]
    present_headers = [header for header in headers if header]
    if not present_headers:
        raise ScriptGenerationError("The workbook has no headers.", "DOORS_WORKBOOK_EMPTY")
    seen = set()
    for column, header in enumerate(headers, start=1):
        if not header:
            continue
        if header.casefold() in seen:
            raise ScriptGenerationError(
                "Workbook column names must be unique.",
                "DOORS_WORKBOOK_HEADERS_INVALID",
                row=1, column=column,
            )
        seen.add(header.casefold())
    return headers


def resolve_mapping_positions(headers, mappings):
    """Resolve case-insensitive mappings to stable worksheet column indexes."""

    lookup = {header.casefold(): index for index, header in enumerate(headers) if header}
    positions = []
    for index, item in enumerate(mappings, start=1):
        position = lookup.get(item["excel"].casefold())
        if position is None:
            raise ScriptGenerationError(
                "The workbook headers do not match the submitted mappings.",
                "DOORS_SCRIPT_MAPPING_INVALID",
                mapping=item.get("mapping_number", index),
            )
        positions.append(position)
    return positions


def normalize_cell(value, *, row=None, column=None):
    """Convert a workbook scalar to one bounded DXL string value."""

    text = "" if value is None else str(value).strip()
    if len(text) > MAX_CELL_CHARACTERS:
        raise ScriptGenerationError(
            "A workbook cell exceeds the script generation limit.",
            "DOORS_WORKBOOK_CELL_LIMIT",
            row=row, column=column,
        )
    return text


def calendar_date(value):
    """Carry a date-only companion without changing strings sent to text targets.

    Invalid date text stays valid text. The generated script rejects it only
    when the module's actual attribute type requires a date.
    """

    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        return ""
    text = value.strip()
    for pattern in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            parsed = datetime.strptime(text, pattern).date()
        except ValueError:
            continue
        if parsed.strftime(pattern) == text:
            return parsed.isoformat()
    return ""
