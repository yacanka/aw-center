"""Live metadata mapping and typed Excel import regressions."""

import json
from datetime import datetime
from unittest.mock import Mock, patch
from zipfile import BadZipFile

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import ValidationError

from integrations.jira.field_values import encode_value
from jobs.models import Job
from tests.fixtures.jira_access import grant_jira
from tests.jobs.base import JobTestCase
from orgs.models import Project

from integrations.jira.subtask_contracts import sanitize_subtask_fields
from integrations.jira.subtask_views import workbook_columns, workbook_items
from tests.integrations.jira.test_subtask_jobs import workbook_upload
from tests.fixtures.workflow import CatalogTestMixin


def field(identifier, kind, **extras):
    return {"id": identifier, "name": identifier, "schema": {"type": kind}, **extras}


class WorkbookFieldTests(SimpleTestCase):
    @patch("pandas.read_excel")
    def test_workbook_reader_distinguishes_damaged_file_and_missing_reader(self, read_excel):
        for error, expected in ((BadZipFile("private"), "damaged"), (ImportError("private"), "reader")):
            read_excel.side_effect = error
            with self.subTest(error=type(error)), self.assertRaises(ValidationError) as caught:
                workbook_columns(Mock())
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn("private", str(caught.exception))

    def test_summary_is_opt_in_and_target_fields_remain_protected(self):
        fields = [field(key, "string") for key in ("summary", "project", "parent", "issuetype", "description")]
        self.assertEqual([item["id"] for item in sanitize_subtask_fields(fields)], ["description"])
        self.assertEqual([item["id"] for item in sanitize_subtask_fields(fields, include_summary=True)], ["summary", "description"])

    def test_live_schema_decodes_dates_lists_references_and_preserves_text(self):
        fields = [
            field("summary", "string"),
            field("customfield_101", "array"),
            field("customfield_102", "date"),
            field("customfield_103", "option"),
            field("customfield_104", "string"),
            field("customfield_105", "boolean"),
        ]
        fields[1]["schema"]["items"] = "number"
        mapping = [{"column": item["id"], "field": item["id"]} for item in fields]
        rows = [["Review", '0; 2.5', datetime(2026, 9, 22), '{"id":"12"}', '[keep; text]', False]]
        items = workbook_items(workbook_upload([item["id"] for item in fields], rows), mapping, metadata=fields)
        values = items[0]["fields"]
        self.assertEqual(values["customfield_101"], ["0", "2.5"])
        self.assertEqual(encode_value(values["customfield_101"], fields[1]), [0, 2.5])
        self.assertEqual(values["customfield_102"], "2026-09-22")
        self.assertEqual(values["customfield_103"], {"id": "12"})
        self.assertEqual(values["customfield_104"], '[keep; text]')
        self.assertFalse(encode_value(values["customfield_105"], fields[5]))

    def test_json_arrays_preserve_delimiters_in_option_names(self):
        metadata = [field("summary", "string"), field("components", "array")]
        metadata[1]["schema"]["items"] = "component"
        rows = [["Review", '["Engine; Main", {"id":"12"}]']]
        items = workbook_items(workbook_upload(["Title", "Components"], rows), [
            {"column": "Title", "field": "summary"}, {"column": "Components", "field": "components"},
        ], metadata=metadata)
        self.assertEqual(items[0]["fields"]["components"], ["Engine; Main", {"id": "12"}])

    def test_invalid_date_and_json_identify_excel_row_and_column(self):
        for kind, value in (("date", "31.02.2026"), ("array", '["broken"'), ("datetime", datetime(2026, 9, 22))):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValidationError, "Excel row 2, column 'Value'"):
                workbook_items(workbook_upload(["Title", "Value"], [["Review", value]]), [
                    {"column": "Title", "field": "summary"}, {"column": "Value", "field": "customfield_101"},
                ], metadata=[field("summary", "string"), field("customfield_101", kind)])

    def test_empty_unavailable_columns_cannot_bypass_live_mapping_validation(self):
        with self.assertRaisesRegex(ValidationError, "unavailable fields: parent"):
            workbook_items(workbook_upload(["Title", "Parent"], [["Review", None]]), [
                {"column": "Title", "field": "summary"}, {"column": "Parent", "field": "parent"},
            ], metadata=[field("summary", "string")])


@override_settings(JIRA_URL="https://jira.example.test")
class WorkbookMappingApiTests(CatalogTestMixin, JobTestCase):
    def setUp(self):
        super().setUp()
        grant_jira(self.user, "subtasks")

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_field_inspection_requests_live_summary_for_workbook_only(self, inspect_target):
        inspect_target.return_value = (Mock(), "CHN-42", [], [field("summary", "string")])
        response = self.client.post('/api/integrations/jira/subtasks/fields/', {"issue": "CHN-42", "include_summary": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["fields"][0]["id"], "summary")
        self.assertTrue(inspect_target.call_args.kwargs["include_summary"])

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_workbook_queues_custom_fields_against_the_selected_task(self, inspect_target):
        metadata = [field("summary", "string"), field("customfield_123", "array", required=True)]
        metadata[1]["schema"]["items"] = "option"
        metadata[1]["allowedValues"] = [{"id": "12", "value": "Review"}]
        inspect_target.return_value = (Mock(), "CHN-42", [Project.objects.get(slug="hys")], metadata)
        response = self.client.post('/api/integrations/jira/subtasks/jobs/', {
            "issue": "CHN-42",
            "mapping": json.dumps([{"column": "Title", "field": "summary"}, {"column": "Category", "field": "customfield_123"}]),
            "file": workbook_upload(["Title", "Category"], [["Review", "Review"]]),
        }, format="multipart", HTTP_IDEMPOTENCY_KEY="workbook-live-fields")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(inspect_target.call_args.kwargs["include_summary"])
        with Job.objects.get(pk=response.data["id"]).input_file.open('rb') as stored:
            item = json.load(stored)["items"][0]
        self.assertEqual(item["fields"], {"customfield_123": ["Review"]})
        self.assertEqual(item["description"], '')

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_mixed_cell_errors_count_all_rows_and_limit_the_visible_list(self, inspect_target):
        metadata = [field("summary", "string"), field("duedate", "date")]
        inspect_target.return_value = (Mock(), "CHN-42", [], metadata)
        rows = [[None, "2026-10-20"], [None, None]] + [["Review", "invalid-day"]] * 21
        response = self.client.post("/api/integrations/jira/subtasks/jobs/", {
            "issue": "CHN-42",
            "mapping": json.dumps([{"column": "Title", "field": "summary"},
                                   {"column": "Due", "field": "duedate"}]),
            "file": workbook_upload(["Title", "Due"], rows),
        }, format="multipart", HTTP_IDEMPOTENCY_KEY="mixed-invalid-workbook")
        self.assertEqual(response.status_code, 400)
        errors = response.data["errors"]
        self.assertEqual(errors["row_count"], 22)
        self.assertEqual(len(errors["issues"]), 20)
        self.assertEqual(errors["issues"][0], {"row": 2, "column": "Title", "reason": "required"})
        self.assertEqual(errors["issues"][1], {"row": 4, "column": "Due", "reason": "invalid"})
        self.assertNotIn("invalid-day", str(response.data))
        self.assertFalse(Job.objects.exists())

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_workbook_errors_preserve_physical_rows_and_do_not_echo_values(self, inspect_target):
        metadata = [field("summary", "string"), field("customfield_123", "string", required=True)]
        inspect_target.return_value = (Mock(), "CHN-42", [Project.objects.get(slug="hys")], metadata)
        for missing, column in ((0, "Title"), (1, "Category")):
            with self.subTest(column=column):
                bad_row = ["omitted-cell-text", "omitted-cell-text"]
                bad_row[missing] = None
                rows = [["Good", "Ready"], [None, None], bad_row, [None, None], bad_row]
                response = self.client.post('/api/integrations/jira/subtasks/jobs/', {
                    "issue": "CHN-42",
                    "mapping": json.dumps([{"column": "Title", "field": "summary"},
                                           {"column": "Category", "field": "customfield_123"}]),
                    "file": workbook_upload(["Title", "Category"], rows),
                }, format="multipart", HTTP_IDEMPOTENCY_KEY="invalid-workbook")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "JIRA_WORKBOOK_ROWS_INVALID")
                self.assertEqual(response.data["errors"]["row_count"], 2)
                self.assertEqual(response.data["errors"]["issues"], [
                    {"row": row, "column": column, "reason": "required"} for row in (4, 6)
                ])
                self.assertNotIn("omitted-cell-text", str(response.data))
                self.assertFalse(Job.objects.exists())

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_changed_target_requirements_block_before_enqueue(self, inspect_target):
        metadata = [field("summary", "string"), field("customfield_123", "option", required=True)]
        inspect_target.return_value = (Mock(), "CHN-43", [Project.objects.get(slug="hys")], metadata)
        response = self.client.post('/api/integrations/jira/subtasks/jobs/', {
            "issue": "CHN-43", "mapping": json.dumps([{"column": "Title", "field": "summary"}]),
            "file": workbook_upload(["Title"], [["Review"]]),
        }, format="multipart", HTTP_IDEMPOTENCY_KEY="workbook-required-field")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Job.objects.exists())
