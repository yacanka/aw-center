"""Contract for converting one spreadsheet row into traceable document fragments."""

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from compliance.import_groups import UNREADABLE_CELL, expand, provenance


class ImportFragmentTests(SimpleTestCase):
    def test_redundant_line_removal_preserves_tbd_and_original_number_positions(self):
        source = {
            "document_name": "One\nTwo\nThree", "document_no": "1\n\nTBD\n3",
            "document_issue": "A\nB\nC", "cover_page_no": "\nCover", "cover_page_issue": "A\n",
        }
        parts = expand(7, source, 4)
        self.assertEqual([p.line for p in parts], [1, 3, 4])
        self.assertEqual([p.values["document_no"] for p in parts], ["1", None, "3"])
        self.assertEqual([p.values["document_issue"] for p in parts], ["A", "B", "C"])
        for part in parts:
            self.assertIsNone(part.problem)
            self.assertEqual(part.removed_lines, {"document_no": [2], "cover_page_no": [1], "cover_page_issue": [2]})
            self.assertEqual((part.values["cover_page_no"], part.values["cover_page_issue"]), ("Cover", "A"))
        self.assertEqual(source["document_no"], "1\n\nTBD\n3")
        with self.assertRaises(ValidationError):
            expand(7, source, 3)

    def test_placeholder_numbers_preserve_positions_and_use_names_when_all_blank(self):
        for names, numbers, expected in (
            ("One", "TBD\n tBd ", [None]),
            ("One\nTwo", "tbd\r\n\r\nTBD", [None, None]),
            ("A\nB\nC", "TBD\nTBD-01\rTBD", [None, "TBD-01", None]),
            ("A\nB\nC", "001\n TBD \n003", ["001", None, "003"]),
        ):
            with self.subTest(numbers=numbers):
                parts = expand(2, {"document_name": names, "document_no": numbers}, 3)
                self.assertEqual([p.values["document_no"] for p in parts], expected)
                self.assertEqual([p.values["document_name"] for p in parts], names.splitlines())
                self.assertTrue(all(p.problem is None for p in parts))

    def test_single_document_workbook_accepts_repeated_placeholders_but_not_multiple_numbers(self):
        source = {"document_name": "One", "document_no": "TBD\ntbd", "company": " Example\n"}
        part, = expand(2, source, 1, grouped=False)
        self.assertIsNone(part.problem)
        self.assertIsNone(part.values["document_no"])
        self.assertEqual(part.values["company"], "Example")
        invalid, = expand(2, {**source, "document_no": "001\nTBD"}, 1, grouped=False)
        self.assertIn("document_no", invalid.problem)

    def test_shared_name_and_cover_expand_without_changing_input(self):
        source = {
            "document_name": " One ", "document_no": "001\r\n002", "document_issue": "1\n2",
            "cover_page_no": 12.0,
        }
        parts = expand(7, source, 2)
        self.assertEqual([p.values["document_name"] for p in parts], ["One", "One"])
        self.assertEqual([p.values["document_issue"] for p in parts], ["1", "2"])
        self.assertEqual([p.values["document_no"] for p in parts], ["001", "002"])
        self.assertEqual([p.values["cover_page_no"] for p in parts], ["12", "12"])
        self.assertEqual(provenance(parts)["positions"], [{"row": 7, "line": 1}, {"row": 7, "line": 2}])
        self.assertEqual(source["document_name"], " One ")
        self.assertTrue(all(p.problem is None for p in parts))

    def test_multiple_errors_retain_field_precedence_and_line_locations(self):
        parts = expand(3, {
            "id": "invalid", "document_name": "One\nTwo", "document_no": "1\n\n3",
            "document_issue": "A", "cover_page_issue": "X\nY", "responsible": UNREADABLE_CELL,
            "moc": "unsafe\x00",
        }, 3)
        self.assertEqual(len(parts), 3)
        for index, part in enumerate(parts, start=1):
            self.assertEqual((part.row, part.line), (3, index))
            self.assertEqual(set(part.problem), {
                "id", "document_no", "document_issue", "cover_page_issue", "responsible", "moc",
            })
            self.assertEqual(part.problem["id"], "Use a valid document UUID.")
            self.assertIsNone(part.values["responsible"])
            self.assertIsNone(part.values["moc"])
        self.assertIsNone(parts[2].values["document_name"])

    def test_limit_covers_names_numbers_and_issues_even_when_lengths_disagree(self):
        for field in ("document_name", "document_no", "document_issue"):
            with self.subTest(field=field), self.assertRaises(ValidationError) as raised:
                expand(1, {field: "a\nb"}, 1)
            self.assertEqual(raised.exception.get_codes()["file"], "IMPORT_ROW_LIMIT")

    def test_unnumbered_documents_distinguish_absent_issue_from_blank_issue(self):
        for extra in ({}, {"document_issue": ""}):
            parts = expand(1, {"document_name": "One\nTwo", **extra}, 2)
            self.assertEqual(len(parts), 2)
            for part in parts:
                self.assertIsNone(part.values["document_no"])
                self.assertEqual("document_issue" in part.values, bool(extra))
                self.assertIsNone(part.problem)
