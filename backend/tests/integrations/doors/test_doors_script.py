"""Contract tests for standalone Excel-to-DXL generation (no DOORS runtime)."""

import re
from datetime import date, datetime
from io import BytesIO
from unittest.mock import patch

from django.test import SimpleTestCase
from openpyxl import Workbook

from integrations.doors.serializers import ScriptGenerationSerializer
from integrations.doors.views import ScriptGenerationError, calendar_date, generate_dxl_script, read_headers


class DoorsScriptGenerationTests(SimpleTestCase):
    """Verify emitted matching, write, and duplicate prevention contracts."""

    mappings = [
        {"excel": "Text", "doors": "Object Text", "search": False},
        {"excel": "Key", "doors": "Identifier", "search": True},
        {"excel": "Group", "doors": "Group", "search": True},
    ]

    def generate(self, mode="update", rows=None, mappings=None):
        """Render the real builder from a small in-memory workbook."""

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["Key", "Group", "Text"])
        for row in rows if rows is not None else [["REQ-1", "A", "Updated"]]:
            worksheet.append(row)
        source = BytesIO()
        workbook.save(source)
        workbook.close()
        return generate_dxl_script(source, mappings or self.mappings, mode)

    def test_all_unique_values_are_required_for_a_match(self):
        script = self.generate()["script"]
        self.assertIn(
            'awc_attribute_matches(candidate, "Identifier", awc_arr_1[row], awc_dates_1[row], false)', script
        )
        self.assertIn(
            '&& awc_attribute_matches(candidate, "Group", awc_arr_2[row], awc_dates_2[row], false)', script
        )
        self.assertNotIn('|| awc_attribute_matches', script)

    @patch("integrations.doors.views.MAX_CELL_CHARACTERS", 3)
    def test_error_uses_original_excel_row_after_blank_rows_and_column_after_sorting(self):
        with self.assertRaises(ScriptGenerationError) as failure:
            self.generate(rows=[["", "", ""], ["1", "A", "Private input"]])
        self.assertEqual(failure.exception.location, {"row": 3, "column": 3})
        self.assertNotIn("Private input", str(failure.exception))

    def test_missing_mapping_uses_submitted_position_before_sorting(self):
        with self.assertRaises(ScriptGenerationError) as failure:
            self.generate(mappings=[self.mappings[0], {**self.mappings[1], "excel": "missing"}])
        self.assertEqual(failure.exception.location, {"mapping": 2})

    def test_duplicate_headers_keep_the_real_worksheet_column(self):
        workbook = Workbook()
        self.addCleanup(workbook.close)
        workbook.active.append(["Name", "", "name"])
        with self.assertRaises(ScriptGenerationError) as failure:
            read_headers(workbook.active)
        self.assertEqual(failure.exception.location, {"row": 1, "column": 3})

    def test_update_visits_all_matches_and_keeps_keys_read_only(self):
        script = self.generate()["script"]
        self.assertIn("for o in entire(refModule) do", script)
        self.assertRegex(script, r"if \(!awc_matches\(o, i\)\)\s*\{\s*continue\s*\}")
        self.assertNotIn("break", script)
        self.assertIn('SetObjectAttribute(o, "Object Text", awc_arr_3[i], awc_dates_3[i])', script)
        self.assertNotIn('SetObjectAttribute(o, "Identifier",', script)
        self.assertNotIn('SetObjectAttribute(o, "Group",', script)
        self.assertIn("Object not found", script)

    def test_create_checks_duplicates_before_appending_and_writes_keys(self):
        script = self.generate("create")["script"]
        self.assertIn("Object already exists; row skipped", script)
        operation = script[script.index("for (i ="):]
        self.assertLess(
            operation.index("if (awc_found)"),
            operation.index("o = awc_append_object(refModule, awc_tail, awc_excel_rows[i])"),
        )
        self.assertRegex(script, r"if \(null awc_tail\)\s*\{\s*o = create\(source\)\s*\}")
        self.assertRegex(script, r"else\s*\{\s*o = create after awc_tail\s*\}")
        self.assertRegex(script, r"if \(level\(awc_candidate\) == 1\)\s*\{\s*awc_tail = awc_candidate\s*\}")
        self.assertIn('SetObjectAttribute(o, "Identifier", awc_arr_1[i], awc_dates_1[i])', script)
        self.assertIn('SetObjectAttribute(o, "Group", awc_arr_2[i], awc_dates_2[i])', script)
        self.assertIn('SetObjectAttribute(o, "Object Text", awc_arr_3[i], awc_dates_3[i])', script)
        # Duplicate detection rescans the live module for each Excel row.
        self.assertLess(
            script.index("for (i ="), script.index("for o in entire(refModule)")
        )

    def test_standalone_script_sets_the_dxl_cycle_limit_before_work(self):
        for mode in ("create", "update"):
            with self.subTest(mode=mode):
                script = self.generate(mode)["script"]
                first_statement = next(line for line in script.splitlines() if line and not line.startswith("//"))
                self.assertEqual(first_statement, "pragma runLim, 0")

    def test_create_finds_the_module_tail_once_and_advances_only_after_creation(self):
        for mappings in (self.mappings, self.mappings[:1]):
            with self.subTest(keyed=any(item["search"] for item in mappings)):
                script = self.generate("create", mappings=mappings)["script"]
                setup, operation = script.split("for (i =", 1)
                tail_finder, append_helper = setup.split("Object awc_append_object(", 1)
                self.assertIn("for awc_candidate in entire(source) do", tail_finder)
                self.assertNotIn("entire(source)", append_helper)
                self.assertIn("Object awc_tail = awc_find_tail(refModule)", setup)
                self.assertNotIn("awc_find_tail", operation)
                self.assertIn('awc_stop("Excel row " excelRow ": Object creation failed")', setup)
                self.assertRegex(
                    operation,
                    r"o = awc_append_object\(refModule, awc_tail, awc_excel_rows\[i\]\)\s*awc_tail = o",
                )

    def test_create_without_keys_appends_each_nonempty_mapped_row_including_duplicates(self):
        result = self.generate(
            "create",
            rows=[["A", None, "Same"], ["B", None, None], ["C", None, "Same"]],
            mappings=self.mappings[:1],
        )
        self.assertEqual(result["row_count"], 2)
        script = result["script"]
        self.assertIn("int awc_excel_rows[] = {2,4}", script)
        self.assertIn('string awc_arr_1[] = {"Same","Same"}', script)
        self.assertIn('awc_validate_value(refModule, "Object Text"', script)
        self.assertRegex(
            script,
            r"for \(i = 0; i < 2; i\+\+\) \{\s*o = awc_append_object\(refModule, awc_tail, awc_excel_rows\[i\]\)",
        )
        self.assertIn('SetObjectAttribute(o, "Object Text", awc_arr_1[i], awc_dates_1[i])', script)
        for fragment in ("awc_matches", "Object already exists", "Empty Unique Attribute", "if ()"):
            self.assertNotIn(fragment, script)

    def test_empty_keys_warn_with_original_excel_row_numbers(self):
        for mode in ("update", "create"):
            with self.subTest(mode=mode):
                result = self.generate(mode, [[None, None, None], ["REQ-1", None, "Text"]])
                self.assertEqual(result["row_count"], 1)
                self.assertIn("int awc_excel_rows[] = {3}", result["script"])
                self.assertIn(
                    'if (awc_arr_1[i] == "" || awc_arr_2[i] == "")', result["script"]
                )
                self.assertIn("Empty Unique Attribute; row skipped", result["script"])

    def test_setter_is_self_contained_checked_and_does_not_save(self):
        script = self.generate()["script"]
        self.assertIn(
            "bool SetObjectAttribute(Object target, string attributeName, string value, string canonical)",
            script,
        )
        self.assertIn("find(module(target), attributeName)", script)
        self.assertIn("canWrite(target.attributeName)", script)
        self.assertIn("target.attributeName = value", script)
        self.assertIn("string awc_write_error = lastError", script)
        self.assertIn("Changes have not been saved automatically", script)
        self.assertNotIn("#include", script)
        self.assertNotIn("save(", script)

    def test_conditionals_use_statement_blocks_to_avoid_dxl_if_type_overloads(self):
        """Date/string assignments must not become typed if/else expressions."""

        for mode in ("update", "create"):
            with self.subTest(mode=mode):
                script = self.generate(mode, rows=[
                    ["REQ-1", "A", "16.10.2026"],
                    ["REQ-2", "B", None],
                    ["if", "else", '"if (true) {\\\nelse"'],
                ])["script"]
                # Inspect emitted control flow, ignoring workbook literals and comments.
                code = re.sub(
                    r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"',
                    '""', script, flags=re.DOTALL,
                )
                tokens = re.findall(r"[A-Za-z_]\w*|[^\s]", code)
                for index, token in enumerate(tokens):
                    if token not in {"if", "else"}:
                        continue
                    body = index + 1
                    if token == "if":
                        self.assertEqual(tokens[body], "(")
                        depth = 1
                        body += 1
                        while depth and body < len(tokens):
                            depth += (tokens[body] == "(") - (tokens[body] == ")")
                            body += 1
                        self.assertEqual(depth, 0, "Unbalanced DXL if condition")
                    self.assertEqual(
                        tokens[body], "{",
                        f"DXL {token} body must be a statement block: {tokens[index:body + 5]}",
                    )

    def test_preflight_validates_each_attribute_before_the_row_loop(self):
        script = self.generate()["script"]
        self.assertIn("if (!isEdit(refModule))", script)
        for name in ("Identifier", "Group", "Object Text"):
            self.assertLess(
                script.index(f'awc_require_attribute(refModule, "{name}")'),
                script.index("for (i ="),
            )

    def test_update_with_only_unique_mappings_has_no_writes(self):
        script = self.generate(mappings=self.mappings[1:])["script"]
        self.assertIn("No attribute updates were selected", script)
        self.assertNotIn("if (!SetObjectAttribute(o,", script)

    def test_serializer_defaults_to_update_and_rejects_duplicate_targets(self):
        serializer = ScriptGenerationSerializer(data={"json": self.mappings})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["mode"], "update")
        serializer = ScriptGenerationSerializer(data={
            "json": [
                {"excel": "Key", "doors": "Identifier", "search": True},
                {"excel": "Group", "doors": "identifier", "search": True},
            ]
        })
        self.assertFalse(serializer.is_valid())

    def test_mapping_match_modes_default_and_validate(self):
        serializer = ScriptGenerationSerializer(data={"json": self.mappings})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["json"][0]["match_mode"], "exact")
        for match_mode in ("contains", "regex"):
            serializer = ScriptGenerationSerializer(data={"json": [
                {"excel": "Key", "doors": "Identifier", "search": True,
                 "match_mode": match_mode},
            ]})
            self.assertEqual(serializer.is_valid(), match_mode == "contains")

    def test_mixed_match_modes_use_literal_contains_and_composite_and(self):
        mappings = [dict(item) for item in self.mappings]
        mappings[1]["match_mode"] = "contains"
        for mode in ("update", "create"):
            script = self.generate(mode, mappings=mappings)["script"]
            self.assertIn('awc_attribute_matches(candidate, "Identifier", awc_arr_1[row], awc_dates_1[row], true)', script)
            self.assertIn('&& awc_attribute_matches(candidate, "Group", awc_arr_2[row], awc_dates_2[row], false)', script)
            self.assertIn("findPlainText(actual, expected, offset, length, true)", script)

    def test_number_fields_are_search_only_in_update_mode(self):
        for name in ("Object Number", "Absolute Number"):
            for mode, search, valid in (("update", True, True), ("update", False, False), ("create", True, False)):
                with self.subTest(name=name, mode=mode, search=search):
                    serializer = ScriptGenerationSerializer(data={"mode": mode, "json": [
                        {"excel": "Key", "doors": "Identifier", "search": True},
                        {"excel": "Text", "doors": name, "search": search},
                    ]})
                    self.assertEqual(serializer.is_valid(), valid, serializer.errors)
        script = self.generate(mappings=[
            {"excel": "Key", "doors": "Object Number", "search": True},
            {"excel": "Text", "doors": "Object Heading", "search": False},
        ])["script"]
        self.assertIn('actual = number(candidate)', script)
        self.assertLess(script.index("canRead(candidate)"), script.index("actual = number(candidate)"))
        self.assertNotIn('SetObjectAttribute(o, "Object Number"', script)

    def test_dates_keep_text_values_and_emit_calendar_dates_for_typed_targets(self):
        for value, text, canonical in (
            (datetime(2026, 10, 16, 23, 59), "2026-10-16 23:59:00", "2026-10-16"),
            (date(2024, 2, 29), "2024-02-29 00:00:00", "2024-02-29"),
            ("16.10.2026", "16.10.2026", "2026-10-16"),
            ("2026-10-16", "2026-10-16", "2026-10-16"),
            ("29.02.2025", "29.02.2025", ""),
            ("01/02/2026", "01/02/2026", ""),
            (None, "", ""),
        ):
            with self.subTest(value=value):
                script = self.generate(rows=[["REQ-1", "A", value]])["script"]
                self.assertIn(f'string awc_arr_3[] = {{"{text}"}}', script)
                self.assertIn(f'string awc_dates_3[] = {{"{canonical}"}}', script)
        self.assertIn("definition.type", script)
        self.assertIn("attrDate", script)
        self.assertIn("target.attributeName = parsed", script)
        self.assertIn('date(canonical, "yyyy-MM-dd")', script)
        self.assertIn('stringOf(parsed, "yyyy-MM-dd") != canonical', script)
        self.assertLess(script.index("awc_validate_value(refModule"), script.index("for o in entire(refModule)"))

    def test_calendar_date_validates_formats_without_guessing_serials_or_locales(self):
        for value, expected in (
            (" 29.02.2024 ", "2024-02-29"),
            ("2024-02-29", "2024-02-29"),
            (datetime(2026, 10, 16, 23, 59), "2026-10-16"),
            (date(2026, 10, 16), "2026-10-16"),
            ("29.02.2025", ""),
            ("31.04.2026", ""),
            ("1.2.2026", ""),
            ("2026-2-01", ""),
            ("01/02/2026", ""),
            ("2026-10-16 00:00:00", ""),
            ('2026-10-16"; delete all', ""),
            (46311, ""),
            (None, ""),
        ):
            with self.subTest(value=value):
                self.assertEqual(calendar_date(value), expected)

    def test_date_preflight_checks_custom_type_ranges_before_writes(self):
        script = self.generate(rows=[["REQ-1", "A", "16.10.2026"]])["script"]
        self.assertIn("bool hasMinimum = attributeType.minValue", script)
        self.assertIn("Date minimum = attributeType.minValue", script)
        self.assertIn("belowMinimum = parsed < minimum", script)
        self.assertIn("Date maximum = attributeType.maxValue", script)
        self.assertIn("aboveMaximum = parsed > maximum", script)
        self.assertIn("Date is outside the attribute's allowed range", script)
        self.assertIn('"Excel row " excelRow " attribute " attributeName', script)
