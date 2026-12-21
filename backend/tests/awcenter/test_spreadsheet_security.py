from io import BytesIO
import tracemalloc
from unittest.mock import Mock
from zipfile import ZIP_DEFLATED, ZipFile

from django.test import SimpleTestCase
from openpyxl import load_workbook
import pandas as pd

from awcenter.spreadsheet_security import (
    SpreadsheetLimitError,
    spreadsheet_safe_dataframe,
    spreadsheet_safe_value,
    validate_worksheet_bounds,
)


class SpreadsheetSecurityTests(SimpleTestCase):
    def test_formula_prefixes_are_written_as_text(self):
        dataframe = pd.DataFrame(
            [{"value": "=1+1"}, {"value": "  @SUM(A1:A2)"}, {"value": "ordinary"}]
        )
        output = BytesIO()

        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            spreadsheet_safe_dataframe(dataframe).to_excel(writer, index=False)

        worksheet = load_workbook(BytesIO(output.getvalue()), data_only=False).active
        self.assertEqual(worksheet["A2"].data_type, "s")
        self.assertEqual(worksheet["A3"].data_type, "s")
        self.assertEqual(worksheet["A4"].value, "ordinary")

    def test_non_text_values_are_not_changed(self):
        self.assertEqual(spreadsheet_safe_value(-5), -5)
        self.assertIsNone(spreadsheet_safe_value(None))


class WorksheetScannerTests(SimpleTestCase):
    def worksheet_package(self, rows):
        original = BytesIO()
        with pd.ExcelWriter(original, engine="openpyxl") as writer:
            pd.DataFrame({"value": ["Example"]}).to_excel(writer, index=False)
        xml = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               '<dimension ref="A1:A1"/><sheetData>' + rows + '</sheetData></worksheet>').encode()
        output = BytesIO()
        with ZipFile(original) as source, ZipFile(output, "w", ZIP_DEFLATED) as destination:
            for entry in source.infolist():
                destination.writestr(entry, xml if entry.filename == "xl/worksheets/sheet1.xml" else source.read(entry.filename))
        output.seek(0)
        return output

    def scanner_peak(self, count, content=""):
        rows = "".join(f'<row r="{index}">{content}</row>' for index in range(1, count + 1))
        with pd.ExcelFile(self.worksheet_package(rows)) as workbook:
            tracemalloc.start()
            try:
                validate_worksheet_bounds(workbook, max_columns=100)
                return tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()

    def test_completed_rows_do_not_accumulate_in_streaming_scanner(self):
        # Both samples exceed XML/decompressor chunk sizes, so this compares
        # retained rows rather than startup buffer growth for a tiny document.
        small_peak = self.scanner_peak(5000)
        large_peak = self.scanner_peak(20000)
        # XML parser chunk buffers may vary, but keeping every cleared row
        # attached to sheetData grows by over a megabyte for this input.
        self.assertLess(large_peak - small_peak, 256 * 1024)

    def test_completed_populated_rows_do_not_accumulate(self):
        content = '<c t="inlineStr"><is><t>Example</t></is></c><c><v>2</v></c>'
        small_peak = self.scanner_peak(1000, content)
        large_peak = self.scanner_peak(10000, content)
        self.assertLess(large_peak - small_peak, 256 * 1024)

    def test_sparse_cells_use_rectangular_area_and_exclude_only_headers(self):
        rows = '<row r="2"><c r="D2"/><c/></row><row><c r="A6"/></row>'
        limits = dict(max_columns=5, max_rows=6, max_cells=20, header_rows=2)
        with pd.ExcelFile(self.worksheet_package(rows)) as workbook:
            validate_worksheet_bounds(workbook, **limits)
            for key, kind in (("max_columns", "columns"), ("max_rows", "rows"), ("max_cells", "cells")):
                with self.subTest(key=key), self.assertRaises(SpreadsheetLimitError) as rejected:
                    validate_worksheet_bounds(workbook, **{**limits, key: limits[key] - 1})
                self.assertEqual(rejected.exception.limit_kind, kind)

    def test_header_scan_stops_at_sparse_row_before_reading_its_cells(self):
        rows = '<row><c/></row><row r="4"><c r="Z4"/></row>'
        with pd.ExcelFile(self.worksheet_package(rows)) as workbook:
            validate_worksheet_bounds(workbook, max_columns=1, max_rows=2, scan_rows=2)
            with self.assertRaises(SpreadsheetLimitError) as rejected:
                validate_worksheet_bounds(workbook, max_columns=1)
            self.assertEqual(rejected.exception.limit_kind, "columns")

    def test_xlrd_header_scan_only_checks_selected_rows(self):
        workbook = Mock(engine="xlrd")
        sheet = Mock(nrows=3, ncols=5, row_len=lambda index: (1, 2, 5)[index])
        workbook.book.sheet_by_name.return_value = sheet
        workbook.book.sheet_by_index.return_value = sheet
        validate_worksheet_bounds(workbook, sheet_name="Data", max_columns=2, scan_rows=2)
        workbook.book.sheet_by_name.assert_called_once_with("Data")
        with self.assertRaises(SpreadsheetLimitError) as rejected:
            validate_worksheet_bounds(workbook, max_columns=2)
        workbook.book.sheet_by_index.assert_called_once_with(0)
        self.assertEqual(rejected.exception.limit_kind, "columns")

    def test_streaming_scanner_keeps_dimension_and_text_guards(self):
        rows = '<row r="3"><c r="B3" t="inlineStr"><is><t>Example</t></is></c></row>'
        for bounds, kind in (({"max_columns": 1}, "columns"), ({"max_columns": 2, "max_rows": 2}, "rows"),
                             ({"max_columns": 2, "max_characters": 4}, "characters"),
                             ({"max_columns": 2, "max_cells": 1}, "cells")):
            with self.subTest(bounds=bounds), pd.ExcelFile(self.worksheet_package(rows)) as workbook:
                with self.assertRaises(SpreadsheetLimitError) as rejected:
                    validate_worksheet_bounds(workbook, **bounds)
                self.assertEqual(rejected.exception.limit_kind, kind)

    def test_error_detection_distinguishes_a_cached_formula_from_a_missing_result(self):
        rows = ('<row r="2"><c r="A2"><f>1+1</f><v>2</v></c>'
                '<c r="B2"><f>1+1</f><v/></c><c r="C2" t="e"><v>#REF!</v></c>'
                '<c r="D2" t="str"><f>IF(1,"","")</f><v/></c>'
                '<c r="E2" t="inlineStr"><is><t>#REF!</t></is></c></row>')
        unreadable = {}
        with pd.ExcelFile(self.worksheet_package(rows)) as workbook:
            validate_worksheet_bounds(workbook, max_columns=5, unreadable_cells=unreadable)
        self.assertEqual(unreadable, {2: {2, 3}})
