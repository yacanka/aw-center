"""Bound spreadsheet reads and neutralize untrusted output values."""

from dataclasses import dataclass
from xml.etree.ElementTree import ParseError, iterparse
from zipfile import BadZipFile

from lxml.etree import XMLSyntaxError
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
from openpyxl.utils.exceptions import InvalidFileException

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
FORMULA_PREFIXES = frozenset("=+-@")

# Restrict these catches to workbook parsing. File permissions, disk failures
# and resource exhaustion must reach the infrastructure error handlers.
WORKBOOK_READ_ERRORS = (
    BadZipFile, EOFError, IndexError, InvalidFileException, KeyError, ParseError, XMLSyntaxError, ValueError,
)


def workbook_read_detail(error, subject="the workbook"):
    """Explain the failed reading stage without exposing paths, XML or cell contents."""

    if isinstance(error, (ParseError, XMLSyntaxError)):
        return f"AW Center found damaged workbook or worksheet data in {subject}."
    if isinstance(error, (BadZipFile, EOFError)):
        return f"AW Center could not unpack {subject}. The Excel file is incomplete or damaged."
    if isinstance(error, (KeyError, IndexError)):
        return f"AW Center could not find a required worksheet or Excel component in {subject}."
    if isinstance(error, InvalidFileException):
        return f"Excel file format is unsupported for {subject}."
    return f"AW Center could not read the worksheet structure in {subject}."


class SpreadsheetLimitError(ValueError):
    """A worksheet exceeds the caller's processing budget."""

    def __init__(self, detail, limit_kind):
        super().__init__(detail)
        self.limit_kind = limit_kind


def validate_worksheet_bounds(workbook, *, max_columns, max_rows=None, sheet_name=0,
                              max_characters=None, max_cells=None, header_rows=1, scan_rows=None, unreadable_cells=None):
    """Validate the selected sheet before pandas allocates a rectangular frame.

    ``workbook`` is an open pandas ExcelFile. OOXML dimension hints cannot be
    trusted: pandas resets them, so actual cell coordinates must be checked.
    The helper never materializes worksheet rows and leaves resource ownership
    with the caller. Row limits include headers; cell limits exclude them.
    ``scan_rows`` restricts header discovery checks to the first physical rows;
    callers must validate the selected sheet fully before reading its data.
    """

    if workbook.engine == "xlrd":
        rows, columns = _xlrd_dimensions(workbook.book, sheet_name, scan_rows)
        _check_dimensions(rows, columns, max_rows, max_columns, max_cells, header_rows)
        return
    if workbook.engine != "openpyxl":
        raise ValueError("Unsupported spreadsheet reader.")
    sheet = (
        workbook.book[sheet_name] if isinstance(sheet_name, str)
        else workbook.book.worksheets[sheet_name]
    )
    # openpyxl retains the resolved archive member on read-only worksheets.
    # Using that member also respects workbook relationship/sheet ordering.
    with workbook.book._archive.open(sheet._worksheet_path) as stream:
        _scan_worksheet(
            stream, max_rows, max_columns, max_cells, header_rows,
            scan_rows, max_characters, unreadable_cells,
        )


def _xlrd_dimensions(book, sheet_name, scan_rows):
    sheet = (
        book.sheet_by_name(sheet_name) if isinstance(sheet_name, str)
        else book.sheet_by_index(sheet_name)
    )
    if scan_rows is None:
        return sheet.nrows, sheet.ncols
    rows = min(sheet.nrows, scan_rows)
    return rows, max((sheet.row_len(index) for index in range(rows)), default=0)


def _worksheet_events(stream):
    """Release each completed XML subtree as soon as its contents have been read."""
    parents = []
    for event, element in iterparse(stream, events=("start", "end")):
        if event == "start":
            parents.append(element)
        yield event, element
        if event == "end":
            element.clear()
            parents.pop()
            # clear() alone leaves every completed row attached to sheetData.
            if parents:
                parents[-1].remove(element)


@dataclass
class _WorksheetPosition:
    """Track both physical rows and sparse coordinates, ignoring dimension hints."""

    physical_rows: int = 0
    row: int = 0
    column: int = 0
    last_row: int = 0
    width: int = 0

    def start_row(self, element):
        self.physical_rows += 1
        self.row = int(element.get("r", self.physical_rows))
        self.column = 0
        self.last_row = max(self.last_row, self.physical_rows, self.row)

    def start_cell(self, element):
        coordinate = element.get("r")
        cell_row = self.row
        if coordinate:
            column, cell_row = coordinate_from_string(coordinate)
            self.column = column_index_from_string(column)
            self.last_row = max(self.last_row, cell_row)
        else:
            self.column += 1
        self.width = max(self.width, self.column)
        return cell_row


@dataclass
class _CellReadability:
    """Record formula and cache metadata before the XML children are detached."""

    row: int
    cell_type: str | None
    formula: bool = False
    cached: bool = False

    def finish_element(self, element, column, unreadable_cells):
        if element.tag == _NS + "f":
            self.formula = True
        elif element.tag == _NS + "v":
            self.cached = element.text is not None or self.cell_type == "str"
        elif element.tag == _NS + "c":
            if self.cell_type == "e" or (self.formula and not self.cached):
                unreadable_cells.setdefault(self.row, set()).add(column)


def _scan_worksheet(stream, max_rows, max_columns, max_cells, header_rows,
                    scan_rows, max_characters, unreadable_cells):
    readability = None
    position = _WorksheetPosition()
    characters = 0
    for event, element in _worksheet_events(stream):
        if event == "start":
            if element.tag == _NS + "row":
                position.start_row(element)
                if scan_rows is not None and position.last_row > scan_rows:
                    break
            elif element.tag == _NS + "c":
                cell_row = position.start_cell(element)
                if unreadable_cells is not None:
                    readability = _CellReadability(cell_row, element.get("t"))
            else:
                continue
            _check_dimensions(position.last_row, position.width, max_rows, max_columns, max_cells, header_rows)
        elif element.tag == _NS + "t":
            characters += len(element.text or "")
            if max_characters is not None and characters > max_characters:
                raise SpreadsheetLimitError("Worksheet text exceeds the processing limit.", "characters")
        elif readability is not None:
            readability.finish_element(element, position.column, unreadable_cells)


def _check_dimensions(rows, columns, max_rows, max_columns, max_cells, header_rows):
    if columns > max_columns:
        raise SpreadsheetLimitError("Worksheet columns exceed the processing limit.", "columns")
    if max_rows is not None and rows > max_rows:
        raise SpreadsheetLimitError("Worksheet rows exceed the processing limit.", "rows")
    if max_cells is not None and max(0, rows - header_rows) * columns > max_cells:
        raise SpreadsheetLimitError("Worksheet cells exceed the processing limit.", "cells")


def spreadsheet_safe_value(value):
    """Return text that spreadsheet applications cannot interpret as a formula."""

    if not isinstance(value, str):
        return value
    candidate = value.lstrip()
    if candidate and candidate[0] in FORMULA_PREFIXES:
        return f"'{value}"
    return value


def spreadsheet_safe_rows(rows):
    """Copy dictionary rows while neutralizing every untrusted string value."""

    return [
        {spreadsheet_safe_value(key): spreadsheet_safe_value(value) for key, value in row.items()}
        for row in rows
    ]


def spreadsheet_safe_dataframe(dataframe):
    """Copy a pandas-like DataFrame and neutralize its headings and cell values."""

    safe = dataframe.copy()
    safe.columns = [spreadsheet_safe_value(value) for value in safe.columns]
    return safe.map(spreadsheet_safe_value)
