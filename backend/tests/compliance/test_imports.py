"""Preview/confirm import matching and concurrency acceptance tests."""

from tests.fixtures.workflow import CatalogTestMixin
import json
import re

from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import pandas as pd
from openpyxl import Workbook, load_workbook
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.models.signals import post_init
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError

from orgs.models import Panel, PanelAtaChapter, Person, Project, ProjectRoleAssignment, ResponsibleAssignment

from compliance.models import ComplianceDocument, CoverPage, DocumentStatus, ImportAudit, DocumentFollow, WorkflowEvent
from compliance.serializers import ComplianceDocumentSerializer
from compliance.imports import CONFIRMATION_SALT, execute_plan, plan_fingerprint, prepare_plan, prepare_tabular_plan, read_workbook


def workbook_bytes(sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets:
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


class ComplianceWorkbookSearchTests(SimpleTestCase):
    def test_complete_standard_sheet_takes_priority_over_coverless_tracking_sheet(self):
        content = workbook_bytes([
            ("Tracking", [
                ["Ad", "No", "Statü", "Hedef Tarih", "Eski Hedef", "Teslim Tarihi"],
                ["Tracking document", "TD-TRACK", "Issued"],
            ]),
            ("Documents", [
                ["Document Name", "Cover Page Number"],
                ["Standard document", "CP-STANDARD"],
            ]),
        ])

        rows, mapping = read_workbook(BytesIO(content))

        self.assertEqual(rows, ((2, {"document_name": "Standard document", "cover_page_no": "CP-STANDARD"}),))
        self.assertNotIn("generated_cover_page_source", mapping)

    def test_reads_turkish_headers_on_a_later_sheet(self):
        content = workbook_bytes([
            ("Summary", [["Export overview"]]),
            ("Documents", [
                ["Document list"], [],
                ["Documnt Name", "Uyum Dokümanı", "Uyum Dokümanı No", "Doküman Revizyonu",
                 "Uyum Kapağı No", "Kapak Revizyonu", "Dosya Yolu"],
                ["Unselected document", "Selected document", "TD-SELECTED", "B", "CP-SELECTED", "C", "private/path"],
            ]),
        ])

        rows, mapping = read_workbook(BytesIO(content))

        self.assertEqual(mapping["header_row"], 3)
        self.assertEqual(mapping["missing_columns"], [])
        self.assertEqual(mapping["unmapped_columns"], ["Documnt Name", "Dosya Yolu"])
        self.assertEqual(rows, ((4, {
            "document_name": "Selected document", "document_no": "TD-SELECTED", "document_issue": "B",
            "cover_page_no": "CP-SELECTED", "cover_page_issue": "C",
        }),))

    def test_reads_first_matching_sheet_with_header_in_each_of_first_five_rows(self):
        for header_row in range(1, 6):
            with self.subTest(header_row=header_row):
                content = workbook_bytes([
                    ("Empty", []),
                    ("Summary", [["Document Name"], ["Overview"]]),
                    ("References", [["Cover Page Number"], ["CP-SUMMARY"]]),
                    ("Documents", [[]] * (header_row - 1) + [
                        ["Documnt Name", "Cover Page Numbr"],
                        ["Selected document", "CP-SELECTED"],
                    ]),
                    ("Other documents", [
                        ["name", "cover_page_no"], ["Wrong document", "CP-WRONG"],
                    ]),
                ])
                rows, mapping = read_workbook(BytesIO(content))
                self.assertEqual(rows, ((header_row + 1, {
                    "document_name": "Selected document", "cover_page_no": "CP-SELECTED",
                }),))
                self.assertEqual(mapping["header_row"], header_row)
                self.assertEqual(mapping["missing_columns"], [])

    def test_skips_headers_after_fifth_row_and_continues_to_next_sheet(self):
        content = workbook_bytes([
            ("Too late", [[]] * 5 + [
                ["name", "cover_page_no"], ["Wrong document", "CP-WRONG"],
            ]),
            ("Documents", [["Export overview"], [],
                           ["name", "cover_page_no"], ["Selected document", "CP-SELECTED"]]),
        ])
        rows, mapping = read_workbook(BytesIO(content))
        self.assertEqual(rows, ((4, {
            "document_name": "Selected document", "cover_page_no": "CP-SELECTED",
        }),))
        self.assertEqual(mapping["header_row"], 3)

    def test_name_only_table_uses_best_header_without_combining_sheets(self):
        content = workbook_bytes([
            ("Summary", [["Document Name"], ["Overview"]]),
            ("Documents", [["Export overview"], [], ["Name", "Owner", "Panel"],
                           ["Document", "Person", "Flight Controls"]]),
            ("References", [["Cover Page Number"], ["CP-1"]]),
        ])
        rows, mapping = read_workbook(BytesIO(content))
        self.assertEqual(rows, ((4, {"document_name": "Document", "responsible": "Person", "panel": "Flight Controls"}),))
        self.assertEqual(mapping["header_row"], 3)
        self.assertEqual(mapping["source_columns"], ["Name", "Owner", "Panel"])
        self.assertEqual(mapping["missing_columns"], [])

    @override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=2)
    def test_stops_at_first_match_before_reading_oversized_later_sheet(self):
        content = workbook_bytes([
            ("Documents", [["name", "cover_page_no"], ["Selected document", "CP-SELECTED"]]),
            ("Other data", [["Unrelated data"]] * 20),
        ])
        rows, mapping = read_workbook(BytesIO(content))
        self.assertEqual(rows, ((2, {
            "document_name": "Selected document", "cover_page_no": "CP-SELECTED",
        }),))
        self.assertEqual(mapping["missing_columns"], [])

    @override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=2)
    def test_skips_oversized_unrelated_sheet_before_matching_documents(self):
        for coordinate in ("A24", "XFD6", "CW1"):
            with self.subTest(coordinate=coordinate):
                content = workbook_bytes([
                    ("Summary", [["Overview"]]),
                    ("Documents", [["name", "cover_page_no"], ["Selected document", "CP-SELECTED"]]),
                ])
                workbook = load_workbook(BytesIO(content))
                workbook["Summary"][coordinate] = "Unrelated data"
                output = BytesIO()
                workbook.save(output)
                workbook.close()
                rows, mapping = read_workbook(BytesIO(output.getvalue()))
                self.assertEqual(rows, ((2, {
                    "document_name": "Selected document", "cover_page_no": "CP-SELECTED",
                }),))
                self.assertEqual(mapping["missing_columns"], [])

    @override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=2)
    def test_later_sheets_keep_row_and_column_limits_before_data_reads(self):
        for coordinate, code in (("XFD2", "IMPORT_COLUMN_LIMIT"), ("XFD6", "IMPORT_COLUMN_LIMIT"),
                                 ("A24", "IMPORT_ROW_LIMIT")):
            for forged_dimension in (False, True):
                with self.subTest(coordinate=coordinate, forged_dimension=forged_dimension):
                    content = workbook_bytes([
                        ("Summary", [["Overview"]]),
                        ("Documents", [["name", "cover_page_no"], ["Document", "CP-1"]]),
                    ])
                    workbook = load_workbook(BytesIO(content))
                    workbook["Documents"][coordinate] = "Distant value"
                    output = BytesIO()
                    workbook.save(output)
                    workbook.close()
                    content = output.getvalue()
                    if forged_dimension:
                        rewritten = BytesIO()
                        with ZipFile(BytesIO(content)) as source, ZipFile(rewritten, "w") as target:
                            for entry in source.infolist():
                                data = source.read(entry.filename)
                                if entry.filename == "xl/worksheets/sheet2.xml":
                                    data = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:B2"', data)
                                target.writestr(entry, data)
                        content = rewritten.getvalue()
                    original_read = pd.read_excel
                    body_reads = []

                    def record_data_reads(*args, **kwargs):
                        if kwargs.get("nrows") != 0:
                            body_reads.append(True)
                        return original_read(*args, **kwargs)

                    with patch.object(pd, "read_excel", record_data_reads):
                        with self.assertRaises(ValidationError) as raised:
                            read_workbook(BytesIO(content))
                    self.assertEqual(raised.exception.get_codes()["file"], code)
                    self.assertEqual(body_reads, [])


class ComplianceImportTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.user = get_user_model().objects.create_user("import-editor")
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR,
            user=self.user,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.panel = Panel.objects.create(
            project=self.project,
            name="Flight Controls",
            ata="27-00",
        )

    def workbook(
        self,
        *,
        name="Imported Document",
        cover="CP-I",
        tech="TD-I",
        status=None,
        effective_date=None,
        target_date=None,
        revised_target_date=None,
        delivery_date=None,
        panel=None,
        ata=None,
        moc=None,
        record_id=None,
    ):
        output = BytesIO()
        row = {
            "Document Name": name,
            "Cover Page Number": cover,
            "Technical Document No": tech,
        }
        if record_id is not None:
            row["Record ID"] = str(record_id)
        if status is not None:
            row["Status"] = status
        if effective_date is not None:
            row["Effective Date"] = effective_date
        if target_date is not None:
            row["UBM Target Date"] = target_date
        if revised_target_date is not None:
            row["UBM Revised Target Date"] = revised_target_date
        if delivery_date is not None:
            row["UBM Delivery Date"] = delivery_date
        if panel is not None:
            row["Panel"] = panel
        if ata is not None:
            row["ATA Chapter"] = ata
        if moc is not None:
            row["MOC"] = moc
        pd.DataFrame([row]).to_excel(output, index=False)
        return output.getvalue()

    @staticmethod
    def upload(content):
        return SimpleUploadedFile(
            "compliance.xlsx",
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def preview(self, content):
        return self.client.post(
            "/api/projects/hys/compliance-documents/imports/preview/",
            {"file": self.upload(content)},
            format="multipart",
        )

    def confirm(self, content, token):
        return self.client.post(
            "/api/projects/hys/compliance-documents/imports/confirm/",
            {"file": self.upload(content), "confirmation_token": token},
            format="multipart",
        )

    def test_add_only_skips_updates_without_creating_their_panel_or_status(self):
        header = ["Document Name", "Document No", "Cover Page Number", "Notes", "Panel", "Status"]
        initial = [[f"Document {n}", f"D-{n}", f"CP-{n}", "same", "", ""] for n in range(15)]
        seed = workbook_bytes([("Data", [header, *initial])])
        self.assertEqual(self.confirm(seed, self.preview(seed).data["confirmation_token"]).data["created_count"], 15)
        header.append("Record ID")
        ids = dict(ComplianceDocument.objects.values_list("document_no", "id"))
        for row in initial[:5]:
            row[3:] = ["updated", "Skipped panel", "Skipped status", str(ids[row[1]])]
        rows = initial + [[f"New {n}", f"N-{n}", f"NEW-{n}", "new", "", ""] for n in range(20)]
        content = workbook_bytes([("Data", [header, *rows])])
        grants = ProjectRoleAssignment.objects.filter(project=self.project, user=self.user)
        original = self.preview(content).data
        self.assertEqual(original["updated_count"], 5)
        grants.update(can_edit=False)
        self.assertEqual(self.confirm(content, original["confirmation_token"]).status_code, 409)
        preview = self.preview(content).data
        confirmed = self.confirm(content, preview["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        for result in (preview, confirmed.data):
            self.assertEqual((result["created_count"], result["updated_count"], result["unchanged_count"]), (20, 0, 10))
            self.assertEqual((result["skipped_count"], result["rejected_count"]), (5, 0))
            self.assertEqual({item["fields"]["permission"] for item in result["skipped_summary"]}, {"edit"})
        audit = ImportAudit.objects.get(pk=confirmed.data["audit_id"])
        self.assertEqual((audit.skipped_count, audit.status), (5, ImportAudit.Status.PARTIAL))
        self.assertEqual(audit.skipped_summary, preview["skipped_summary"])
        self.assertFalse(Panel.objects.filter(name="Skipped panel").exists())
        self.assertFalse(DocumentStatus.objects.filter(label="Skipped status").exists())
        self.assertEqual(ComplianceDocument.objects.filter(notes="same", version=1).count(), 15)
        grants.update(can_edit=True, can_add=False)
        self.assertEqual(self.preview(content).status_code, 403)

    def test_add_only_cannot_change_shared_revision_from_new_document(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-1", issue="A")
        existing = ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Existing")
        ProjectRoleAssignment.objects.filter(user=self.user).update(can_edit=False)
        content = workbook_bytes([("Data", [
            ["Document Name", "Cover Page Number", "Cover Page Issue"],
            # A mapped blank also requests a change (clearing the existing revision).
            ["Unauthorized", "CP-1", "B"], ["Clear", "CP-1", None], ["Allowed", "CP-2", "A"],
        ])])
        preview = self.preview(content).data
        self.assertEqual((preview["created_count"], preview["skipped_count"]), (1, 2))
        self.assertEqual({entry["document_name"] for entry in preview["skipped_summary"]}, {"Unauthorized", "Clear"})
        response = self.confirm(content, preview["confirmation_token"])
        self.assertEqual(response.status_code, 201, response.data)
        existing.refresh_from_db()
        self.assertEqual((existing.cover_page.issue, existing.version), ("A", 1))
        self.assertFalse(ComplianceDocument.objects.filter(document_name__in=["Unauthorized", "Clear"]).exists())
        self.assertTrue(ComplianceDocument.objects.filter(document_name="Allowed", cover_page__number="CP-2").exists())

    def manual_request(self, content, mapping, token=None):
        action = "confirm" if token is not None else "preview"
        data = {"file": self.upload(content), "mapping": json.dumps(mapping)}
        if token is not None:
            data["confirmation_token"] = token
        return self.client.post(
            f"/api/projects/hys/compliance-documents/imports/{action}/",
            data,
            format="multipart",
        )

    def test_broken_worksheet_is_identified_during_preview_before_creating_an_audit(self):
        damaged = BytesIO()
        with ZipFile(BytesIO(self.workbook())) as source, ZipFile(damaged, "w") as target:
            for name in source.namelist():
                target.writestr(name, b"<private-marker" if name.endswith("/sheet1.xml") else source.read(name))
        response = self.preview(damaged.getvalue())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "COMPDOC_IMPORT_WORKBOOK_INVALID")
        self.assertIn("worksheet", response.data["detail"])
        self.assertIn("Excel", response.data["recovery_hint"])
        self.assertNotIn("private-marker", str(response.data))
        self.assertFalse(ImportAudit.objects.exists())

    def test_preview_and_confirmation_read_later_sheet_with_manual_mapping(self):
        content = workbook_bytes([
            ("Summary", [["Overview"]]),
            ("Documents", [["Export overview"], [], [], [],
                           ["Document Name", "Cover Page Number", "Custom Note"],
                           ["Selected document", "CP-SELECTED", "Imported note"]]),
        ])
        automatic = self.preview(content)
        self.assertEqual(automatic.status_code, 200)
        self.assertEqual(automatic.data["created_count"], 1)
        self.assertEqual(automatic.data["header_row"], 5)
        mapping = {"Document Name": "document_name", "Cover Page Number": "cover_page_no", "Custom Note": "notes"}
        preview = self.manual_request(content, mapping)
        self.assertEqual(preview.data["created_count"], 1)
        self.assertFalse(ComplianceDocument.objects.exists())
        confirmed = self.manual_request(content, mapping, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.document_name, "Selected document")
        self.assertEqual(document.cover_page.number, "CP-SELECTED")
        self.assertEqual(document.notes, "Imported note")
        self.assertEqual(ImportAudit.objects.get().header_row, 5)

    def test_excel_import_reports_document_progress_to_its_owner(self):
        base = "/api/projects/hys/compliance-documents/imports/"
        preview_id, confirm_id = uuid4(), uuid4()
        content = workbook_bytes([("Documents", [
            ["Document Name", "Document No"],
            ["First", "DOC-1"],
            ["Second", "DOC-2"],
        ])])
        with patch.object(cache, "set", wraps=cache.set) as publish:
            preview = self.client.post(
                base + "preview/", {"file": self.upload(content), "progress_id": str(preview_id)},
            )
            confirmed = self.client.post(base + "confirm/", {
                "file": self.upload(content),
                "confirmation_token": preview.data["confirmation_token"],
                "progress_id": str(confirm_id),
            })
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        updates = [call.args[1] for call in publish.call_args_list if ":import-progress:" in call.args[0]]
        self.assertTrue(any(
            p["phase"] == "validating" and p["processed"] == p["total"] == 2 for p in updates
        ))
        self.assertTrue(any(
            p["phase"] == "saving" and p["processed"] == p["total"] == 2 for p in updates
        ))

        url = base + f"progress/{confirm_id}/"
        self.assertEqual(self.client.get(url).data["progress"]["percentage"], 100)
        receipt = self.client.get(url, {"receipt": "1"}).data["receipt"]
        self.assertEqual(receipt["audit_id"], confirmed.data["audit_id"])
        self.assertEqual(receipt["created_count"], 2)
        self.assertNotIn("source_filename", receipt)
        self.assertNotIn("receipt", self.client.get(base + f"progress/{preview_id}/", {"receipt": "1"}).data)
        colleague = get_user_model().objects.create_user("other-import-editor")
        ProjectRoleAssignment.objects.create(
            project=self.project, domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR, user=colleague,
        )
        self.client.force_authenticate(colleague)
        self.assertIsNone(self.client.get(url).data["progress"])
        self.assertNotIn("receipt", self.client.get(url, {"receipt": "1"}).data)

    def test_tracking_dashboard_previews_confirms_and_reimports_unnumbered_documents(self):
        content = workbook_bytes([
            ("Summary", [["Ad", "Panel", "Durum", "MoC"], ["Dashboard overview"]]),
            ("Tracking", [
                [None, "Görüntülenen", 2],
                ["#", "Arama Filtreleme", "Panel", "Ad", "No", "Issue", "Statü", " HEDEF TARİH ",
                 "ESKİ HEDEF", "Teslim Tarihi", "Teslim", "Durum", "Gecikme", "Statü2", "MoC", "CAT", "Remarks AW"],
                [1, True, "Systems", "First document", "00041", "A", "Wrong status", date(2026, 8, 1),
                 date(2026, 7, 1), date(2026, 8, 3), "Evet", "Gecikti", "5 gün", "To be Updated", "M", "CAT 2", "NA"],
                [1, True, "Systems", "Second document", "00042", None, "To be Issued", date(2026, 8, 2)],
                [None] * 8 + ["."],
                [1, True, "Systems", "Document missing a number"],
            ]),
        ])

        preview = self.preview(content)
        self.assertEqual(preview.data["header_row"], 2)
        self.assertEqual(preview.data["created_count"], 3)
        self.assertEqual(preview.data["rejected_count"], 0)
        self.assertIn("Durum", preview.data["unmapped_columns"])
        self.assertIn("Statü", preview.data["unmapped_columns"])
        self.assertIn({"source": "Statü2", "target": "status"}, preview.data["mapped_columns"])
        self.assertFalse(CoverPage.objects.exists())

        manual_links = {item["source"]: item["target"] for item in preview.data["mapped_columns"]}
        no_number = self.manual_request(content, {key: value for key, value in manual_links.items() if key != "No"})
        self.assertEqual(no_number.data["missing_columns"], [])
        manual_preview = self.manual_request(content, manual_links)
        self.assertEqual(manual_preview.data["created_count"], 3)
        confirmed = self.manual_request(content, manual_links, manual_preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201)
        self.assertEqual(confirmed.data["created_count"], 3)
        first = ComplianceDocument.objects.get(document_name="First document")
        second = ComplianceDocument.objects.get(document_name="Second document")
        self.assertEqual(first.cover_page.number, "")
        self.assertEqual(second.cover_page.number, "")
        self.assertNotEqual(first.cover_page_id, second.cover_page_id)
        self.assertEqual(first.document_no, "00041")
        self.assertEqual(first.document_issue, "A")
        self.assertEqual(first.status, "to_be_updated")
        self.assertEqual(first.target_date, date(2026, 7, 1))
        self.assertEqual(first.current_target_date, date(2026, 8, 1))
        self.assertEqual(first.release_date, date(2026, 8, 3))
        self.assertEqual(first.panel.name, "Systems")
        self.assertEqual(first.moc, "M")
        self.assertEqual(first.cat, "2")
        self.assertEqual(first.notes, "NA")
        self.assertEqual(second.status, "unknown")
        self.assertEqual(second.target_date, date(2026, 8, 2))
        self.assertIsNone(second.revised_target_date)
        self.assertEqual(self.preview(content).data["unchanged_count"], 3)

    def test_tracking_import_treats_tbd_cells_as_blank(self):
        content = workbook_bytes([("Tracking", [
            ["Ad", "No", "Statü", "Hedef Tarih", "Eski Hedef", "Teslim Tarihi", "MoC", "Remarks AW"],
            ["Report", "TBD", "tbd", date(2026, 8, 2), " TBD ", "TBD", "Tbd", "TBD after review"],
            ["TBD"] * 8,
        ])])

        preview = self.preview(content)
        self.assertEqual((preview.data["created_count"], preview.data["rejected_count"]), (1, 0), preview.data)
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)

        document = ComplianceDocument.objects.get()
        self.assertIsNone(document.document_no)
        self.assertEqual(document.status, "unknown")
        self.assertEqual(document.target_date, date(2026, 8, 2))
        self.assertIsNone(document.revised_target_date)
        self.assertIsNone(document.release_date)
        self.assertEqual(document.notes, "TBD after review")

    def test_expands_number_issue_and_name_lines_as_one_source_row(self):
        content = workbook_bytes([("Documents", [
            ["Document Name", "Document No", "Issue", "Cover Page Issue", "CAT", "Notes"],
            ["First\nSecond", "001\n002", "Issue 5 Rev 2\nA", "Cover issue 7", "CAT 2", "shared"],
            ["Invalid", "TD-3\nTD-4", "A"],
            ["Atomic", "TD-5\n" + "X" * 65, "A\nB"],
        ])])
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 2, preview.data)
        self.assertEqual([(error["row"], error["positions"][0]["line"]) for error in preview.data["invalid_documents"]],
                         [(3, 1), (3, 2), (4, 1), (4, 2)])
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.assertEqual(list(ComplianceDocument.objects.order_by("document_name").values_list(
            "document_name", "document_no", "document_issue", "cover_page__issue", "cat", "notes",
        )), [("First", "001", "5", "7", "2", "shared"), ("Second", "002", "A", "7", "2", "shared")])

    def test_rejected_groups_keep_all_source_positions_and_do_not_seed_catalog(self):
        content = workbook_bytes([("Docs", [
            ["Document Name", "Document No", "Issue", "Panel", "Status"],
            ["Shared", "D1\nD2", "1", "Invalid panel", "Invalid status"],
            ["Shared", "D1", "1", " INVALID PANEL ", "Invalid status"],
            ["Valid", "D3", "2", "Accepted", "Issued"],
        ])])
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 1)
        self.assertEqual(preview.data["rejected_count"], 2)
        first, second = preview.data["invalid_documents"]
        self.assertEqual(first["source_rows"], [2, 3])
        self.assertEqual(second["positions"], [{"row": 2, "line": 2}])
        result = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(result.data["status"], "partial")
        self.assertEqual(ComplianceDocument.objects.get().document_no, "D3")
        self.assertFalse(Panel.objects.filter(name__icontains="invalid").exists())
        self.assertFalse(DocumentStatus.objects.filter(value="invalid_status").exists())

    def test_placeholder_lines_follow_document_names_and_preserve_issue_positions(self):
        content = workbook_bytes([("Docs", [
            ["Document Name", "Document No", "Issue"],
            ["A\nB\nC", "D1\n TBD \nD3", "1\n2\n3"],
            ["D\nE", "TBD\ntbd", "4\n5"],
        ])])
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 5, preview.data["invalid_documents"])
        self.confirm(content, preview.data["confirmation_token"])
        self.assertCountEqual(
            ComplianceDocument.objects.values_list("document_name", "document_no", "document_issue"),
            [("A", "D1", "1"), ("B", None, "2"), ("C", "D3", "3"), ("D", None, "4"), ("E", None, "5")],
        )
        self.assertEqual(self.preview(content).data["unchanged_count"], 5)

    def test_proposed_import_corrections_require_confirmation_and_keep_document_order(self):
        content = workbook_bytes([("Docs", [
            ["Document Name", "Document No", "Issue", "Panel", "ATA"],
            ["First\n \nSecond", "A1\nA2", "A\r\n\r\nB", "Structures", 190],
            ["Third\nFourth", "A3\n\nA4", "C\nD", "Structures", "190\n0290"],
        ])])
        preview = self.preview(content)
        self.assertEqual((preview.data["created_count"], preview.data["rejected_count"]), (4, 0), preview.data)
        self.assertFalse(ComplianceDocument.objects.exists())
        self.assertFalse(PanelAtaChapter.objects.filter(project=self.project, ata="01-90").exists())
        self.assertEqual(preview.data["warning_count"], 4)
        self.assertEqual({(item["row"], item["code"]): item["fields"] for item in preview.data["warnings"]}, {
            (2, "IMPORT_EMPTY_LINES_REMOVED"): {"document_name": [2], "document_issue": [2]},
            (2, "IMPORT_ATA_LEADING_ZERO"): {"ata": ["190 → 0190 (01-90)"]},
            (3, "IMPORT_EMPTY_LINES_REMOVED"): {"document_no": [2]},
            (3, "IMPORT_ATA_LEADING_ZERO"): {"ata": ["190 → 0190 (01-90)"]},
        })
        result = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["warnings"], preview.data["warnings"])
        self.assertEqual(ImportAudit.objects.get().warning_summary, preview.data["warnings"])
        self.assertEqual(list(ComplianceDocument.objects.order_by("document_no").values_list(
            "document_name", "document_no", "document_issue",
        )), [("First", "A1", "A"), ("Second", "A2", "B"), ("Third", "A3", "C"), ("Fourth", "A4", "D")])
        self.assertEqual(ComplianceDocument.objects.filter(ata_links__ata="01-90").count(), 4)
        self.assertEqual(ComplianceDocument.objects.filter(ata_links__ata="02-90").count(), 2)

    def test_import_corrections_do_not_hide_invalid_fields_or_shift_meaningful_blanks(self):
        content = workbook_bytes([("Docs", [
            ["Document Name", "Document No", "Issue", "Panel", "ATA"],
            ["A\nB\nC", "D1\n\nD3", "1\n2\n3", "Bad", "190"],
            ["D\nE", "D4\nD5", "4\n", "Bad", "190"],
            ["F\n\nG", "D6\nD7\n", "6\n7", "Bad", "190"],
            ["Other\n", "D8", "8", "Bad", "190\ninvalid 123"],
        ])])
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 0, preview.data)
        self.assertEqual({e["row"] for e in preview.data["invalid_documents"]}, {2, 3, 4, 5})
        self.assertEqual(preview.data["panel_changes"], [])
        self.assertEqual(preview.data["warnings"], [])

    def test_mixed_blank_number_and_multiline_cover_or_date_are_rejected(self):
        content = workbook_bytes([("Docs", [
            ["Document Name", "Document No", "Cover Page No", "Target Date"],
            ["A\nB\nC", "1\n\n3", "", ""],
            ["D", "4", "CP1\nCP2", ""],
            ["E", "5", "", "2026-01-01\n2026-01-02"],
        ])])
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 0)
        self.assertEqual({key for error in preview.data["invalid_documents"] for key in error["fields"]},
                         {"document_no", "cover_page_no", "target_date"})

    def test_blank_cover_ata_and_issue_clear_only_mapped_fields(self):
        header = ["Document Name", "Document No", "Issue", "Panel", "ATA", "Cover Page No"]
        initial = workbook_bytes([("Docs", [header, ["Report", "D1", "2", "06- Systems", "27", "CP-1"]])])
        self.confirm(initial, self.preview(initial).data["confirmation_token"])
        keep = workbook_bytes([("Docs", [header[:2], ["Report", "D1"]])])
        self.assertEqual(self.preview(keep).data["unchanged_count"], 1)
        record_id = str(ComplianceDocument.objects.get().pk)
        clear = workbook_bytes([("Docs", [header + ["Record ID"], ["Renamed", "D1", "", "01- New", "", "", record_id]])])
        self.confirm(clear, self.preview(clear).data["confirmation_token"])
        doc = ComplianceDocument.objects.get()
        self.assertEqual((doc.document_name, doc.document_issue, doc.cover_page.number), ("Renamed", None, ""))
        self.assertEqual(list(doc.panel_links.values_list("panel__name", flat=True)), ["New"])
        self.assertFalse(doc.ata_links.exists())
        self.assertEqual(self.preview(clear).data["unchanged_count"], 1)

    def test_mixed_project_workbook_cannot_confirm_a_partial_import(self):
        foreign_project = Project.objects.exclude(pk=self.project.pk).first()
        foreign = ComplianceDocument.objects.create(
            project=foreign_project, cover_page=CoverPage.objects.create(project=foreign_project),
            document_name="Foreign",
        )
        content = workbook_bytes([("Data", [
            ["Document Name", "Record ID"], ["Local", ""], ["Foreign", str(foreign.pk)],
        ])])
        response = self.preview(content)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertNotIn("confirmation_token", response.data)
        self.assertFalse(ComplianceDocument.objects.filter(project=self.project).exists())
        self.assertFalse(ImportAudit.objects.exists())

    def test_uuid_can_correct_a_free_number_and_collision_rejects_both_targets(self):
        page = CoverPage.objects.create(project=self.project, number="")
        first = ComplianceDocument.objects.create(project=self.project, cover_page=page, document_name="A", document_no="D1")
        second = ComplianceDocument.objects.create(project=self.project, cover_page=page, document_name="B", document_no="D2")
        header = ["Document Name", "Document No", "Record ID", "Notes"]
        change = workbook_bytes([("Docs", [header, ["A", "D9", str(first.pk), "corrected"]])])
        self.assertEqual(self.confirm(change, self.preview(change).data["confirmation_token"]).status_code, 201)
        first.refresh_from_db()
        self.assertEqual((first.document_no, first.notes), ("D9", "corrected"))
        collision = workbook_bytes([("Docs", [header, ["A", "D2", str(first.pk), "bad"],
                                                ["B", "", str(second.pk), "other proposal"]])])
        preview = self.preview(collision)
        self.assertEqual(preview.data["updated_count"], 0, preview.data)
        self.assertEqual(preview.data["rejected_count"], 2)

    def test_uuid_correction_groups_sparse_rows_and_takes_priority_over_draft_promotion(self):
        cover = CoverPage.objects.create(project=self.project, number="")
        numbered = ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="A", document_no="D1")
        header = ["Document Name", "Document No", "Record ID", "Panel"]
        records = [["A", "D9", str(numbered.pk), "Systems\nHydraulics"], ["A", "", "", "Hydraulics\nSystems"]]
        content = workbook_bytes([("Docs", [header, *records])])
        preview = self.preview(content)
        self.assertEqual((preview.data["updated_count"], preview.data["rejected_count"]), (1, 0))
        created = self.client.post("/api/projects/hys/compliance-documents/", {
            "document_name": "A", "panel_assignments": [{"name": "Systems"}, {"name": "Hydraulics"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        draft = ComplianceDocument.objects.get(pk=created.data["id"])
        records[1][1] = "D9"
        content = workbook_bytes([("Docs", [header, *reversed(records)])])
        confirmed = self.confirm(content, self.preview(content).data["confirmation_token"])
        self.assertEqual(confirmed.data["updated_count"], 1)
        draft.refresh_from_db()
        numbered.refresh_from_db()
        self.assertIsNone(draft.document_no)
        self.assertEqual(numbered.document_no, "D9")
        self.assertCountEqual(numbered.panel_links.values_list("panel__name", flat=True), ["Systems", "Hydraulics"])

    def test_promotion_considers_all_new_numbers_before_writing(self):
        page = CoverPage.objects.create(project=self.project, number="")
        document = ComplianceDocument.objects.create(project=self.project, cover_page=page, document_name="Shared")
        header = ["Document Name", "Document No"]
        ambiguous = workbook_bytes([("Docs", [header, ["Shared", "D1"], ["Shared", "D2"]])])
        preview = self.preview(ambiguous)
        self.assertEqual(preview.data["updated_count"], 0)
        self.assertEqual(preview.data["invalid_documents"][0]["source_rows"], [2, 3])
        single = workbook_bytes([("Docs", [header, ["Shared", ""], ["Shared", "D1"]])])
        preview = self.preview(single)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.confirm(single, preview.data["confirmation_token"])
        document.refresh_from_db()
        self.assertEqual(document.document_no, "D1")

    def test_confirmed_import_returns_integer_quality_counts_in_single_document_scopes(self):
        content = self.workbook(cover="", panel=self.panel.name, ata="27")
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 1)
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201)

        response = self.client.get("/api/projects/hys/compliance-documents/dashboard/")
        self.assertEqual(response.status_code, 200)
        summary = response.json()
        self.assertEqual(len(summary["panel_groups"]), 1)
        self.assertEqual(len(summary["panels"]), 1)
        expected = {
            "issue_count": 3, "unknown_status": 1, "blank_cover_page": 1, "missing_target": 1,
            "missing_panel": 0, "missing_ata": 0, "out_of_order_dates": 0,
            "missing_document_no": 0, "missing_document_issue": 0, "missing_release": 0,
            "missing_cover_issue": 0, "unexpected_release": 0, "future_release": 0,
            "moc_mismatch": 0, "cam_single": 0, "unchecked_moc": 0, "unchecked_stage": 1,
        }
        for scope, analytics in (
            ("project", summary),
            ("panel", summary["panel_groups"][0]["analytics"]),
            ("ATA", summary["panels"][0]["analytics"]),
        ):
            with self.subTest(scope=scope):
                self.assertEqual(analytics["total"], 1)
                quality = analytics["data_quality"]
                self.assertEqual(quality, expected)
                self.assertEqual({key: type(value) for key, value in quality.items()}, dict.fromkeys(expected, int))

    @override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=2)
    def test_expanded_document_count_obeys_the_import_limit(self):
        content = workbook_bytes([("Documents", [
            ["Document Name", "Document No", "Issue"],
            ["Shared name", "A\nB\nC", "1\n2\n3"],
        ])])
        with self.assertRaises(ValidationError) as raised:
            prepare_plan(BytesIO(content), self.project, SimpleNamespace(user=self.user))
        self.assertEqual(raised.exception.get_codes(), {"file": "IMPORT_ROW_LIMIT"})
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_resolves_confirmed_and_remaining_ata_and_records_ambiguity(self):
        content = workbook_bytes([("Documents", [
            ["Document Name", "Panel", "ATA"],
            ["Known and remaining", "Airframe\nElectrical", "21\n24\n25"],
            ["Ambiguous", "Airframe\nElectrical", "26"],
            ["Definite one", "Airframe", "21"],
            ["Catalog conflict", "Electrical", "27"],
        ])])
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 4, preview.data)
        self.assertEqual(preview.data["rejected_count"], 0)
        self.assertEqual([(item["row"], item["fields"]["ata"]) for item in preview.data["warnings"]],
                         [(3, ["26-00"]), (5, ["27-00"])])
        self.assertFalse(Panel.objects.filter(project=self.project, name="Airframe").exists())
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(confirmed.data["warning_count"], 2)
        self.assertEqual(ImportAudit.objects.get().warning_summary, list(preview.data["warnings"]))
        resolved = ComplianceDocument.objects.get(document_name="Known and remaining")
        self.assertEqual(list(resolved.ata_links.order_by("ata").values_list("ata", "panel_chapter__panel__name")), [
            ("21-00", "Airframe"), ("24-00", "Electrical"), ("25-00", "Electrical"),
        ])
        self.assertEqual(PanelAtaChapter.objects.get(ata="27-00", project=self.project).panel_id, self.panel.pk)
        ambiguous = ComplianceDocument.objects.get(document_name="Ambiguous")
        self.assertEqual(ambiguous.panel_links.count(), 2)
        self.assertIsNone(ambiguous.ata_links.get(ata="26-00").panel_chapter_id)
        exported = self.client.get("/api/projects/hys/compliance-documents/export/")
        roundtrip = self.preview(exported.content)
        self.assertEqual(roundtrip.data["unchanged_count"], 4, roundtrip.data)

    def test_chapter_changed_between_document_validation_and_save_is_rejected(self):
        chapter = self.panel.ata_chapters.get(ata="27-00")
        other = Panel.objects.create(project=self.project, name="Structures")
        serializer = ComplianceDocumentSerializer(
            data={"document_name": "Needs correct ATA", "panel_assignments": [{
                "panel": self.panel.pk, "ata_chapters": ["27-00"],
            }]},
            context={"project": self.project, "request": SimpleNamespace(user=self.user)},
        )
        serializer.is_valid(raise_exception=True)
        chapter.panel = other
        chapter.save()
        with self.assertRaises(ValidationError):
            serializer.save()
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_terminal_audit_save_failure_rolls_back_all_import_mutations(self):
        for partial in (False, True):
            with self.subTest(partial=partial):
                output = BytesIO()
                rows = [{"name": f"Atomic document {partial}", "cover_page_no": f"CP-ATOMIC-{partial}",
                         "panel": "New panel", "ata": 29, "status": "Reviewed"}]
                if partial:
                    rows.append({"name": "Rejected document", "cover_page_no": None})
                pd.DataFrame(rows).to_excel(output, index=False)
                uploaded = self.upload(output.getvalue())
                request = SimpleNamespace(user=self.user)
                fingerprint = plan_fingerprint(prepare_plan(uploaded, self.project, request))
                original_save = ImportAudit.save

                def fail_terminal_save(audit, *args, **kwargs):
                    if audit.status in (ImportAudit.Status.SUCCESS, ImportAudit.Status.PARTIAL):
                        raise RuntimeError("Synthetic audit storage failure")
                    return original_save(audit, *args, **kwargs)

                with patch.object(ImportAudit, "save", fail_terminal_save):
                    with self.assertRaises(RuntimeError):
                        execute_plan(uploaded, self.project, request, fingerprint)

                self.assertFalse(ComplianceDocument.objects.exists())
                self.assertFalse(CoverPage.objects.filter(number=f"CP-ATOMIC-{partial}").exists())
                self.assertFalse(Panel.objects.filter(project=self.project, ata="29-00").exists())
                self.assertFalse(WorkflowEvent.objects.exists())
                audit = ImportAudit.objects.latest("started_at")
                self.assertEqual(audit.status, ImportAudit.Status.FAILED)
                self.assertIsNotNone(audit.completed_at)

    @override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=2)
    def test_workbook_row_limit_bounds_reads_before_dataframe_allocation(self):
        output = BytesIO()
        pd.DataFrame([{"name": f"Document {index}", "cover_page_no": f"CP-{index}"}
                      for index in range(50)]).to_excel(output, index=False)
        original_read = pd.read_excel
        read_sizes = []

        def bounded_read(*args, **kwargs):
            frame = original_read(*args, **kwargs)
            read_sizes.append(len(frame))
            return frame

        with patch.object(pd, "read_excel", bounded_read):
            with self.assertRaises(ValidationError) as raised:
                prepare_plan(self.upload(output.getvalue()), self.project,
                             SimpleNamespace(user=self.user))
        self.assertEqual(raised.exception.get_codes()["file"], "IMPORT_ROW_LIMIT")
        self.assertLessEqual(max(read_sizes, default=0), 3)

    def test_sparse_wide_workbook_is_rejected_before_data_allocation(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["name", "cover_page_no"])
        for index in range(10):
            sheet.append([f"Document {index}", f"CP-{index}"])
        sheet["XFD2"] = "Sparse distant column"
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        for forged_dimension in (False, True):
            with self.subTest(forged_dimension=forged_dimension):
                content = output.getvalue()
                if forged_dimension:
                    rewritten = BytesIO()
                    with ZipFile(BytesIO(content)) as source:
                        with ZipFile(rewritten, "w") as target:
                            for entry in source.infolist():
                                data = source.read(entry.filename)
                                if entry.filename == "xl/worksheets/sheet1.xml":
                                    data = re.sub(rb'<dimension ref="[^"]+"',
                                                  b'<dimension ref="A1:B11"', data)
                                target.writestr(entry, data)
                    content = rewritten.getvalue()
                original_read = pd.read_excel
                body_reads = []

                def record_data_reads(*args, **kwargs):
                    if kwargs.get("nrows") != 0:
                        body_reads.append(True)
                    return original_read(*args, **kwargs)

                with patch.object(pd, "read_excel", record_data_reads):
                    with self.assertRaises(ValidationError) as raised:
                        prepare_plan(self.upload(content), self.project, SimpleNamespace(user=self.user))
                self.assertEqual(raised.exception.get_codes()["file"], "IMPORT_COLUMN_LIMIT")
                self.assertEqual(body_reads, [])

    def test_workbook_column_limit_accepts_boundary_with_unmapped_columns(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["name", "cover_page_no"] + [f"Extra {index}" for index in range(98)])
        sheet.append(["Boundary document", "CP-BOUNDARY"] + [None] * 97 + ["Extra value"])
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        plan = prepare_plan(self.upload(output.getvalue()), self.project, SimpleNamespace(user=self.user))
        self.assertEqual(plan.counts["created_count"], 1)
        self.assertEqual(plan.errors, ())
        self.assertEqual(len(plan.mapping["source_columns"]), 100)
        self.assertEqual(len(plan.mapping["unmapped_columns"]), 98)

    @override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=2)
    def test_sparse_far_row_is_rejected_instead_of_silently_truncated(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["name", "cover_page_no"])
        sheet["A24"] = "Distant document"
        sheet["B24"] = "CP-DISTANT"
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        for forged_dimension in (False, True):
            with self.subTest(forged_dimension=forged_dimension):
                content = output.getvalue()
                if forged_dimension:
                    rewritten = BytesIO()
                    with ZipFile(BytesIO(content)) as source:
                        with ZipFile(rewritten, "w") as target:
                            for entry in source.infolist():
                                data = source.read(entry.filename)
                                if entry.filename == "xl/worksheets/sheet1.xml":
                                    data = re.sub(rb'<dimension ref="[^"]+"',
                                                  b'<dimension ref="A1:B1"', data)
                                target.writestr(entry, data)
                    content = rewritten.getvalue()
                original_read = pd.read_excel
                body_reads = []

                def record_data_reads(*args, **kwargs):
                    if kwargs.get("nrows") != 0:
                        body_reads.append(True)
                    return original_read(*args, **kwargs)

                with patch.object(pd, "read_excel", record_data_reads):
                    with self.assertRaises(ValidationError) as raised:
                        prepare_plan(self.upload(content), self.project, SimpleNamespace(user=self.user))
                self.assertEqual(raised.exception.get_codes()["file"], "IMPORT_ROW_LIMIT")
                self.assertEqual(body_reads, [])

    @override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=2)
    def test_row_limit_accepts_full_boundary_with_each_supported_header_offset(self):
        for header_row in range(1, 6):
            with self.subTest(header_row=header_row):
                workbook = Workbook()
                sheet = workbook.active
                for _ in range(header_row - 1):
                    sheet.append(["AW Center export"])
                sheet.append(["name", "cover_page_no"])
                sheet.append(["First", "CP-1"])
                sheet.append(["Second", "CP-2"])
                output = BytesIO()
                workbook.save(output)
                workbook.close()
                plan = prepare_plan(self.upload(output.getvalue()), self.project,
                                    SimpleNamespace(user=self.user))
                self.assertEqual(plan.counts["created_count"], 2)
                self.assertEqual(plan.errors, ())
                self.assertEqual(plan.mapping["header_row"], header_row)

    def test_preview_identity_validation_queries_do_not_grow_per_row(self):
        request = SimpleNamespace(user=self.user)

        def plan_rows(count):
            return tuple((index + 2, {"document_name": f"Doc {index}", "cover_page_no": f"CP-{index}"})
                         for index in range(count))

        with CaptureQueriesContext(connection) as one:
            first = prepare_tabular_plan(plan_rows(1), self.project, request, mapping={})
        with CaptureQueriesContext(connection) as many:
            second = prepare_tabular_plan(plan_rows(20), self.project, request, mapping={})
        self.assertEqual(first.counts["created_count"], 1)
        self.assertEqual(second.counts["created_count"], 20)
        self.assertLessEqual(len(many), len(one) + 1)

    def test_preview_does_not_hydrate_unrelated_document_payloads(self):
        cover = CoverPage.objects.create(project=self.project, number="UNRELATED")
        for index in range(15):
            ComplianceDocument.objects.create(project=self.project, cover_page=cover,
                                              document_name=f"Unrelated {index}", notes="Long payload " * 100)
        hydrated = []

        def record_document(sender, instance, **kwargs):
            hydrated.append(instance.pk)

        post_init.connect(record_document, sender=ComplianceDocument)
        try:
            plan = prepare_tabular_plan(((2, {"document_name": "New document", "cover_page_no": "NEW"}),),
                                       self.project, SimpleNamespace(user=self.user), mapping={})
        finally:
            post_init.disconnect(record_document, sender=ComplianceDocument)
        self.assertEqual(plan.counts["created_count"], 1)
        self.assertEqual(hydrated, [])

    def test_confirmation_parses_once_before_lock_and_rechecks_changed_target(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I")
        document = ComplianceDocument.objects.create(project=self.project, cover_page=cover,
                                                      document_name="Imported Document")
        content = self.workbook(tech="New technical document")
        preview = self.preview(content)
        original_read = pd.read_excel
        locked = False
        data_reads = []

        def observe_project_lock(execute, sql, params, many, context):
            nonlocal locked
            if sql.lstrip().upper().startswith('UPDATE "ORGS_PROJECT"'):
                locked = True
            return execute(sql, params, many, context)

        def read_then_change_target(*args, **kwargs):
            frame = original_read(*args, **kwargs)
            if kwargs.get("nrows") != 0:
                data_reads.append(locked)
                # Simulate an edit completing after source parsing and before
                # confirmation obtains the project fence.
                ComplianceDocument.objects.filter(pk=document.pk).update(
                    document_name="Concurrent edit", version=document.version + 1,
                )
            return frame

        with connection.execute_wrapper(observe_project_lock):
            with patch.object(pd, "read_excel", read_then_change_target):
                response = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(data_reads, [False])
        self.assertTrue(locked)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "VERSION_CONFLICT")
        document.refresh_from_db()
        self.assertEqual(document.document_name, "Concurrent edit")
        self.assertIsNone(document.document_no)
        self.assertEqual(ImportAudit.objects.get().status, ImportAudit.Status.FAILED)

    def test_confirmation_rechecks_office_after_workbook_parsing(self):
        content = self.workbook()
        token = self.preview(content).data["confirmation_token"]
        read_excel = pd.read_excel

        def disable_office(*args, **kwargs):
            frame = read_excel(*args, **kwargs)
            self.project.module_links.filter(domain="office").delete()
            return frame

        with patch.object(pd, "read_excel", disable_office):
            response = self.confirm(content, token)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "PROJECT_FEATURE_DISABLED")
        self.assertFalse(ComplianceDocument.objects.exists())
        self.assertEqual(ImportAudit.objects.get().status, ImportAudit.Status.FAILED)

    def test_confirmation_source_rejection_still_records_failed_audit(self):
        output = BytesIO()
        pd.DataFrame([{"name": "First", "cover_page_no": "CP-1"},
                      {"name": "Second", "cover_page_no": "CP-2"}]).to_excel(output, index=False)
        uploaded = self.upload(output.getvalue())
        request = SimpleNamespace(user=self.user)
        fingerprint = plan_fingerprint(prepare_plan(uploaded, self.project, request))
        with override_settings(AWCENTER_MAX_COMPDOC_IMPORT_ROWS=1):
            with self.assertRaises(ValidationError):
                execute_plan(uploaded, self.project, request, fingerprint)
        self.assertEqual(ImportAudit.objects.count(), 1)
        audit = ImportAudit.objects.get()
        self.assertEqual(audit.status, ImportAudit.Status.FAILED)
        self.assertIsNotNone(audit.completed_at)
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_candidate_selection_preserves_unicode_casefold_and_project_scope(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-STRASSE")
        document = ComplianceDocument.objects.create(project=self.project, cover_page=cover,
                                                      document_name="Straße")
        other_project = Project.objects.exclude(pk=self.project.pk).first()
        other_cover = CoverPage.objects.create(project=other_project, number="CP-STRASSE")
        other_document = ComplianceDocument.objects.create(project=other_project,
                                                           cover_page=other_cover, document_name="STRASSE")
        plan = prepare_tabular_plan(((2, {"document_name": "STRASSE", "cover_page_no": "cp-straße"}),),
                                   self.project, SimpleNamespace(user=self.user), mapping={})
        self.assertEqual(plan.errors, ())
        self.assertEqual(plan.rows[0].target.pk, document.pk)
        self.assertNotEqual(plan.rows[0].target.pk, other_document.pk)
        foreign_id_plan = prepare_tabular_plan(
            ((2, {"id": str(other_document.pk), "document_name": "STRASSE", "cover_page_no": "cp-straße"}),),
            self.project, SimpleNamespace(user=self.user), mapping={},
        )
        self.assertEqual(foreign_id_plan.rows, ())
        self.assertEqual(foreign_id_plan.errors[0]["code"], "IMPORT_DOCUMENT_NOT_FOUND")

    def test_import_normalizes_integral_numeric_issues(self):
        for value, expected in ((1.0, "1"), (0.0, "0"), (-2.0, "-2")):
            with self.subTest(issue=value):
                plan = prepare_tabular_plan(
                    ((2, {"document_name": "Issue document", "cover_page_no": "CP-ISSUE",
                          "document_issue": value, "cover_page_issue": value}),),
                    self.project, SimpleNamespace(user=self.user), mapping={},
                )
                self.assertEqual(plan.errors, ())
                self.assertEqual(plan.rows[0].payload["document_issue"], expected)
                self.assertEqual(plan.rows[0].payload["cover_page"]["issue"], expected)

    def test_excel_sparse_numeric_issues_preview_confirm_and_reimport(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Document Name", "Cover Page Number", "Technical Document Issue", "Cover Page Issue"])
        for index, value in enumerate((1.0, 0.0, -2.0, 1.5, None)):
            sheet.append([f"Issue document {index}", f"CP-ISSUE-{index}", value, value])
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        content = output.getvalue()

        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 5, preview.data)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        for index, expected in enumerate(("1", "0", "-2", "1.5", None)):
            with self.subTest(issue=expected):
                document = ComplianceDocument.objects.select_related("cover_page").get(
                    document_name=f"Issue document {index}",
                )
                self.assertEqual(document.document_issue, expected)
                self.assertEqual(document.cover_page.issue, expected)

        repeated = self.preview(content)
        self.assertEqual(repeated.data["unchanged_count"], 5, repeated.data)

    def test_excel_issue_text_extracts_digits_with_manual_mapping(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Custom name", "Custom cover", "Custom issue", "Custom cover issue"])
        for index, value in enumerate(("A", "1A", "Rev 1.0", "001", "1.2")):
            sheet.append([f"Text issue {index}", f"CP-TEXT-{index}", value, value])
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        content = output.getvalue()
        mapping = {"Custom name": "document_name", "Custom cover": "cover_page_no",
                   "Custom issue": "document_issue", "Custom cover issue": "cover_page_issue"}

        preview = self.manual_request(content, mapping)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        confirmed = self.manual_request(content, mapping, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        for index, expected in enumerate(("A", "1", "1", "001", "1.2")):
            with self.subTest(issue=expected):
                document = ComplianceDocument.objects.select_related("cover_page").get(
                    document_name=f"Text issue {index}",
                )
                self.assertEqual(document.document_issue, expected)
                self.assertEqual(document.cover_page.issue, expected)

    def test_import_normalizes_single_and_multiple_mocs(self):
        cases = [
            ("0", "0"), ("9", "9"), (" M ", "M"), (0, "0"), (9, "9"),
            ("m", "M"), (" m ", "M"),
            (2.0, "2"), (" 2 ", "2"),
            ("1,2", "M"), ("1;2", "M"), ("1 2", "M"),
            ("1\t2", "M"), ("1\n2", "M"), ("1\r\n2", "M"),
            ("1/2", "M"), ("1|2", "M"), ("1-2", "M"),
            (" 1 / 2;\n3 ", "M"), ("1,,  2", "M"), ("1,1", "1"),
        ]
        for value, expected in cases:
            with self.subTest(moc=value):
                plan = prepare_tabular_plan(
                    ((2, {"document_name": "MOC document", "cover_page_no": "CP-M", "moc": value}),),
                    self.project, SimpleNamespace(user=self.user), mapping={},
                )
                self.assertEqual(plan.errors, ())
                self.assertEqual(plan.rows[0].payload["moc"], expected)

    def test_import_rejects_invalid_mocs_with_field_errors(self):
        for value in ("12", "1.2", "2.0", "A", "1,A", "1,", ",1", "1:M", "1:2", "M,1", 12, 1.2, True):
            with self.subTest(moc=value):
                plan = prepare_tabular_plan(
                    ((2, {"document_name": "Invalid MOC", "cover_page_no": "CP-M", "moc": value}),),
                    self.project, SimpleNamespace(user=self.user), mapping={},
                )
                self.assertEqual(plan.counts["rejected_count"], 1)
                self.assertIn("moc", plan.errors[0]["fields"])
                self.assertEqual(plan.rows, ())

    def test_excel_moc_preview_confirm_and_reimport(self):
        initial = self.workbook(moc=2.0)
        preview = self.preview(initial)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        self.assertEqual(self.confirm(initial, preview.data["confirmation_token"]).status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.moc, "2")
        self.assertEqual(document.moc_values, ["2"])

        multiple = self.workbook(moc="1,2\n3")
        preview = self.preview(multiple)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.assertEqual(self.confirm(multiple, preview.data["confirmation_token"]).status_code, 201)
        document.refresh_from_db()
        self.assertEqual(document.moc, "M")
        self.assertEqual(document.moc_values, ["1", "2", "3"])
        version = document.version
        history_count = document.history.count()

        for content in (multiple, self.workbook(moc="m"), self.workbook(moc=""), self.workbook()):
            with self.subTest(content_size=len(content)):
                preview = self.preview(content)
                self.assertEqual(preview.data["unchanged_count"], 1, preview.data)
                self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
                document.refresh_from_db()
                self.assertEqual(document.moc, "M")
                self.assertEqual(document.moc_values, ["1", "2", "3"])
                self.assertEqual(document.version, version)
                self.assertEqual(document.history.count(), history_count)

        changed = self.workbook(moc="6,4,6")
        preview = self.preview(changed)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.assertEqual(self.confirm(changed, preview.data["confirmation_token"]).status_code, 201)
        document.refresh_from_db()
        self.assertEqual((document.moc, document.moc_values), ("M", ["4", "6"]))
        self.assertEqual(document.version, version + 1)

    def test_excel_lowercase_moc_is_saved_as_uppercase(self):
        content = self.workbook(moc=" m ")
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 1, preview.data)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(ComplianceDocument.objects.get().moc, "M")

    def test_excel_multiple_mocs_are_saved_on_creation(self):
        content = self.workbook(moc="0 / 9")
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 1, preview.data)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.assertEqual(ComplianceDocument.objects.get().moc, "M")

    def test_manual_mapping_recovers_unrecognized_headers_and_audits_links(self):
        output = BytesIO()
        pd.DataFrame([{"Custom heading": "Manual document", "Custom notes": "Note", "Custom cover": "CP-M"}]).to_excel(output, index=False)
        content = output.getvalue()
        automatic = self.preview(content)
        self.assertEqual(automatic.status_code, 200)
        self.assertEqual(automatic.data["missing_columns"], ["document_name"])
        self.assertEqual(automatic.data["confirmation_token"], "")
        self.assertEqual(automatic.data["source_columns"], ["Custom heading", "Custom notes", "Custom cover"])
        mapping = {"Custom heading": "document_name", "Custom notes": "notes", "Custom cover": "cover_page_no"}
        preview = self.manual_request(content, mapping)
        self.assertEqual(preview.data["created_count"], 1)
        self.assertFalse(ComplianceDocument.objects.exists())
        confirmed = self.manual_request(content, mapping, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201)
        self.assertEqual(ComplianceDocument.objects.get().document_name, "Manual document")
        self.assertEqual(ImportAudit.objects.get().mapped_columns, preview.data["mapped_columns"])

    def test_manual_confirmation_rejects_changed_or_omitted_links(self):
        content = self.workbook()
        mapping = {"Document Name": "document_name", "Cover Page Number": "cover_page_no"}
        preview = self.manual_request(content, mapping)
        token = preview.data["confirmation_token"]
        changed = self.manual_request(content, {"Technical Document No": "document_name", "Cover Page Number": "cover_page_no"}, token)
        self.assertEqual(changed.status_code, 400)
        self.assertEqual(self.confirm(content, token).status_code, 400)
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_confirmation_requires_a_new_preview_after_document_fields_change(self):
        content = self.workbook()
        preview = self.preview(content)
        payload = signing.loads(preview.data["confirmation_token"], salt=CONFIRMATION_SALT)
        legacy_token = signing.dumps(payload, salt="awcenter.compliance-import.v2")

        response = self.confirm(content, legacy_token)

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["code"], "COMPDOC_IMPORT_PREVIEW_INVALID")
        self.assertIn("confirmation_token", response.data["errors"])
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_only_expired_signed_workbook_previews_can_be_refreshed(self):
        content = self.workbook()
        with patch.object(signing.TimestampSigner, "timestamp", return_value="1"):
            token = self.preview(content).data["confirmation_token"]
        for value, code in ((token, "COMPDOC_IMPORT_PREVIEW_EXPIRED"), ("", "COMPDOC_IMPORT_CONFIRMATION_REQUIRED")):
            with self.subTest(code=code):
                response = self.confirm(content, value)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], code)
                self.assertIn("confirmation_token", response.data["errors"])
        self.assertFalse(ComplianceDocument.objects.exists())
        self.assertFalse(ImportAudit.objects.exists())

    def test_manual_mapping_rejects_invalid_links_and_requires_name(self):
        content = self.workbook()
        for mapping in [[], {"Document Name": "project"}, {"Document Name": "path"}, {"Missing": "document_name"},
                        {"Document Name": "document_name", "Technical Document No": "document_name"}]:
            with self.subTest(mapping=mapping):
                self.assertEqual(self.manual_request(content, mapping).status_code, 400)
        missing = self.manual_request(content, {})
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(missing.data["confirmation_token"], "")
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_manual_mapping_ignores_unselected_column_with_target_field_name(self):
        output = BytesIO()
        pd.DataFrame([{"Title": "Selected", "document_name": "Ignored", "Cover": "CP-M"}]).to_excel(output, index=False)
        content = output.getvalue()
        mapping = {"Title": "document_name", "Cover": "cover_page_no"}
        preview = self.manual_request(content, mapping)
        self.assertEqual(preview.data["created_count"], 1)
        self.assertEqual(self.manual_request(content, mapping, preview.data["confirmation_token"]).status_code, 201)
        self.assertEqual(ComplianceDocument.objects.get().document_name, "Selected")

    def test_import_without_cover_column_creates_an_unnumbered_document(self):
        output = BytesIO()
        pd.DataFrame([{"Document Name": "Unnumbered", "Technical Document No": "TD-NEW"}]).to_excel(output, index=False)
        content = output.getvalue()
        preview = self.preview(content)
        self.assertEqual(preview.data["missing_columns"], [])
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.assertEqual(ComplianceDocument.objects.get().cover_page.number, "")

    def test_blank_covers_are_created_independently_and_keep_their_issue(self):
        output = BytesIO()
        pd.DataFrame([
            {"Document Name": "First", "Cover Page Number": "", "Cover Page Issue": "A"},
            {"Document Name": "Second", "Cover Page Number": "", "Cover Page Issue": "B"},
        ]).to_excel(output, index=False)
        content = output.getvalue()
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 2, preview.data)
        self.assertEqual(preview.data["rejected_count"], 0)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.assertEqual(list(CoverPage.objects.order_by("issue").values_list("number", "issue")), [("", "A"), ("", "B")])

    def test_import_by_uuid_renames_and_preserves_omitted_number(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-ALLOCATED")
        document = ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Before")
        row = {"id": str(document.pk), "Document Name": "After"}
        output = BytesIO()
        pd.DataFrame([row]).to_excel(output, index=False)
        content = output.getvalue()
        preview = self.preview(content)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        document.refresh_from_db()
        self.assertEqual(document.document_name, "After")
        self.assertEqual(document.cover_page_id, cover.pk)
        self.assertEqual(document.cover_page.number, "CP-ALLOCATED")

    def test_preview_then_confirm_creates_document_and_audit(self):
        content = self.workbook()
        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(preview.data["created_count"], 1)
        self.assertEqual(confirmed.status_code, 201)
        self.assertEqual(ComplianceDocument.objects.count(), 1)
        self.assertEqual(ImportAudit.objects.get().status, ImportAudit.Status.SUCCESS)

    def test_confirm_updates_existing_document_without_optional_panel(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I")
        document = ComplianceDocument.objects.create(
            project=self.project,
            cover_page=cover,
            document_name="Imported Document",
            document_no=None,
            panel=None,
        )
        content = self.workbook()

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(preview.data["updated_count"], 1)
        self.assertEqual(confirmed.status_code, 201)
        document.refresh_from_db()
        self.assertEqual(document.document_name, "Imported Document")
        self.assertIsNone(document.panel_id)

    def test_omitted_columns_preserve_panel_and_shared_cover_issue(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I", issue="A")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Imported Document", panel=self.panel,
        )
        sibling = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Not imported", panel=self.panel,
        )
        content = self.workbook()

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(confirmed.data["updated_count"], 1)
        document.refresh_from_db()
        cover.refresh_from_db()
        sibling.refresh_from_db()
        self.assertEqual(document.document_no, "TD-I")
        self.assertEqual(document.panel_id, self.panel.pk)
        self.assertEqual(cover.issue, "A")
        self.assertEqual(cover.version, 1)
        self.assertEqual(sibling.version, 1)

    def test_omitted_columns_do_not_make_an_unchanged_row_an_update(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I", issue="A")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Imported Document",
            document_no="TD-I", panel=self.panel,
        )
        content = self.workbook()

        preview = self.preview(content)

        self.assertEqual(preview.data["unchanged_count"], 1)
        self.assertEqual(preview.data["updated_count"], 0)
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        document.refresh_from_db()
        self.assertEqual(document.version, 1)

    def test_explicit_blank_columns_still_clear_panel_and_shared_cover_issue(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I", issue="A")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Imported Document", panel=self.panel,
        )
        sibling = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Not imported",
        )
        output = BytesIO()
        pd.DataFrame([{
            "Document Name": document.document_name, "Cover Page Number": cover.number,
            "Panel": None, "ATA Chapter": None, "Cover Page Issue": None,
            "Record ID": str(document.pk),
        }]).to_excel(output, index=False)
        content = output.getvalue()

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        document.refresh_from_db()
        cover.refresh_from_db()
        sibling.refresh_from_db()
        self.assertIsNone(document.panel_id)
        self.assertIsNone(cover.issue)
        self.assertEqual(cover.version, 2)
        self.assertEqual(sibling.version, 2)

    def test_confirmation_cannot_recreate_a_document_deleted_after_preview(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Imported Document", document_no="TD-I",
        )
        content = self.workbook(name="Revised name")
        preview = self.preview(content)
        self.assertEqual(preview.status_code, 200)
        document.delete()

        response = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "VERSION_CONFLICT")
        self.assertFalse(ComplianceDocument.objects.filter(project=self.project).exists())

    def test_new_matching_target_after_preview_returns_version_conflict(self):
        content = self.workbook()
        preview = self.preview(content)
        cover = CoverPage.objects.create(project=self.project, number="CP-I")
        ComplianceDocument.objects.create(
            project=self.project,
            cover_page=cover,
            document_name="Imported Document",
            document_no="TD-I",
        )

        response = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "VERSION_CONFLICT")
        audit = ImportAudit.objects.get()
        self.assertEqual(audit.status, ImportAudit.Status.FAILED)
        self.assertEqual(audit.error_summary[0]["code"], "VERSION_CONFLICT")

    def test_import_matches_existing_document_by_name_when_technical_number_is_added(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I")
        document = ComplianceDocument.objects.create(
            project=self.project,
            cover_page=cover,
            document_name="Imported Document",
            document_no=None,
        )
        content = self.workbook()

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(preview.data["updated_count"], 1)
        self.assertEqual(confirmed.status_code, 201)
        self.assertEqual(ComplianceDocument.objects.count(), 1)
        document.refresh_from_db()
        self.assertEqual(document.document_no, "TD-I")

    def test_workbook_change_after_preview_is_rejected(self):
        first = self.workbook(name="First")
        preview = self.preview(first)

        response = self.confirm(self.workbook(name="Second"), preview.data["confirmation_token"])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "COMPDOC_IMPORT_PREVIEW_MISMATCH")
        self.assertIn("confirmation_token", response.data["errors"])

    def test_preview_rejects_conflicting_names_for_one_document_id(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-DUP")
        document = ComplianceDocument.objects.create(
            project=self.project,
            cover_page=cover,
            document_name="Existing document",
            document_no="TD-DUP",
        )
        output = BytesIO()
        pd.DataFrame(
            [
                {
                    "id": str(document.pk),
                    "name": "First update",
                    "cover_page_no": "CP-DUP",
                },
                {
                    "id": str(document.pk),
                    "name": "Second update",
                    "cover_page_no": "CP-DUP",
                },
            ]
        ).to_excel(output, index=False)

        preview = self.preview(output.getvalue())

        self.assertEqual(preview.data["updated_count"], 0)
        self.assertEqual(preview.data["rejected_count"], 1)
        error, = preview.data["invalid_documents"]
        self.assertEqual(error["code"], "IMPORT_FIELD_CONFLICT")
        self.assertEqual(error["source_rows"], [2, 3])
        self.assertEqual(error["fields"]["document_name"], ["First update", "Second update"])

    def test_preview_rejects_conflicting_issues_for_a_shared_cover_page(self):
        output = BytesIO()
        pd.DataFrame(
            [
                {
                    "name": "First shared-cover document",
                    "cover_page_no": "CP-SHARED",
                    "cover_page_issue": "A",
                },
                {
                    "name": "Second shared-cover document",
                    "cover_page_no": "CP-SHARED",
                    "cover_page_issue": "B",
                },
            ]
        ).to_excel(output, index=False)

        preview = self.preview(output.getvalue())

        self.assertEqual(preview.data["created_count"], 0)
        self.assertEqual(preview.data["rejected_count"], 2)
        self.assertEqual(
            {item["code"] for item in preview.data["invalid_documents"]},
            {"IMPORT_CONFLICTING_COVER_PAGE_ISSUE"},
        )

    def test_import_canonicalizes_uppercase_explicit_document_id(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-ID")
        document = ComplianceDocument.objects.create(
            project=self.project,
            cover_page=cover,
            document_name="Before ID import",
        )
        output = BytesIO()
        pd.DataFrame(
            [
                {
                    "id": str(document.pk).upper(),
                    "name": "After ID import",
                    "cover_page_no": cover.number,
                }
            ]
        ).to_excel(output, index=False)
        content = output.getvalue()

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(preview.data["updated_count"], 1)
        self.assertEqual(confirmed.status_code, 201)
        document.refresh_from_db()
        self.assertEqual(document.document_name, "After ID import")

    def test_import_resolves_flexibly_formatted_ata_column(self):
        for index, ata_value in enumerate((27, 2700, "27-00", "27.00", "ATA 27"), start=1):
            with self.subTest(ata_value=ata_value):
                content = self.workbook(
                    name=f"ATA document {index}",
                    cover=f"CP-ATA-{index}",
                    tech=f"TD-ATA-{index}",
                    ata=ata_value,
                )

                preview = self.preview(content)
                confirmed = self.confirm(content, preview.data["confirmation_token"])

                self.assertIn(
                    {"source": "ATA Chapter", "target": "ata"},
                    preview.data["mapped_columns"],
                )
                self.assertEqual(confirmed.status_code, 201)
                self.assertEqual(
                    ComplianceDocument.objects.get(document_name=f"ATA document {index}").panel,
                    self.panel,
                )

    def test_numeric_panel_column_without_ata_creates_an_ata_less_panel(self):
        content = self.workbook(panel=27)

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(confirmed.status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.panel.name, "27")
        self.assertEqual(document.panel.ata, "")

    def test_ata_disambiguates_a_panel_name_with_multiple_chapters(self):
        PanelAtaChapter.objects.create(
            project=self.project,
            panel=self.panel,
            ata="28-00",
        )
        content = self.workbook(panel=self.panel.name, ata=28)

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(confirmed.status_code, 201)
        self.assertEqual(ComplianceDocument.objects.get().panel, self.panel)
        self.assertEqual(ComplianceDocument.objects.get().ata_links.get().ata, "28-00")

    def test_conflicting_ata_preserves_catalog_identity_and_stays_unassigned(self):
        Panel.objects.create(
            project=self.project,
            name="Electrical",
            ata="24-00",
        )
        content = self.workbook(panel="Electrical", ata=27)

        preview = self.preview(content)

        self.assertEqual(preview.data["rejected_count"], 0)
        self.assertEqual(preview.data["warning_count"], 1)
        self.panel.refresh_from_db()
        self.assertEqual(self.panel.name, "Flight Controls")
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201)
        self.panel.refresh_from_db()
        self.assertEqual(self.panel.name, "Flight Controls")
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.panel.name, "Electrical")
        self.assertIsNone(document.ata_links.get(ata="27-00").panel_chapter_id)
        self.assertEqual(Panel.objects.get(project=self.project, ata="24-00").name, "Electrical")

    def test_new_panel_is_only_created_on_confirmation(self):
        content = self.workbook(panel="Hydraulics", ata=29)
        preview = self.preview(content)
        self.assertEqual(preview.data["rejected_count"], 0)
        self.assertFalse(Panel.objects.filter(project=self.project, ata="29-00").exists())
        self.assertEqual(preview.data["panel_changes"], [{
            "ata": "29-00", "old_name": None, "new_name": "Hydraulics", "action": "create",
        }])
        confirmed = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201)
        panel = Panel.objects.get(project=self.project, ata="29-00")
        self.assertEqual(ComplianceDocument.objects.get().panel, panel)
        repeated = self.preview(content)
        self.assertEqual(repeated.data["unchanged_count"], 1)
        self.assertEqual(repeated.data["panel_changes"], [])

    def test_only_valid_source_rows_supply_panel_and_ata_evidence(self):
        output = BytesIO()
        pd.DataFrame([
            {"Document Name": "First", "Cover Page Number": "CP-P", "Panel": "Last valid name", "ATA Chapter": 29},
            {"Document Name": "Second", "Cover Page Number": "CP-P", "Panel": "Last valid name", "ATA Chapter": 29},
            {"Document Name": "Invalid", "Cover Page Number": "CP-P", "Panel": "Rejected name", "ATA Chapter": 29, "Notes": "x" * 5001},
            {"Document Name": "Invalid new", "Cover Page Number": "CP-P", "Panel": "Rejected new", "ATA Chapter": 30, "Notes": "x" * 5001},
        ]).to_excel(output, index=False)
        content = output.getvalue()
        preview = self.preview(content)
        self.assertEqual(preview.data["created_count"], 2)
        self.assertEqual(preview.data["rejected_count"], 2)
        response = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(response.status_code, 201)
        panel = Panel.objects.get(project=self.project, ata="29-00")
        self.assertEqual(panel.name, "Last valid name")
        self.assertEqual(ComplianceDocument.objects.filter(panel=panel).count(), 2)
        self.assertFalse(Panel.objects.filter(project=self.project, ata="30-00").exists())

    def test_panel_change_after_preview_requires_new_confirmation(self):
        content = self.workbook(panel="Renamed", ata=27)
        preview = self.preview(content)
        self.panel.name = "Changed concurrently"
        self.panel.save()
        response = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(response.status_code, 409)
        self.assertFalse(ComplianceDocument.objects.exists())
        self.panel.refresh_from_db()
        self.assertEqual(self.panel.name, "Changed concurrently")

    def test_new_panel_values_are_validated(self):
        for panel, ata in [("New", "invalid 123"), ("x" * 256, 29)]:
            with self.subTest(panel=panel, ata=ata):
                content = self.workbook(panel=panel, ata=ata)
                preview = self.preview(content)
                self.assertEqual(preview.data["rejected_count"], 1)
                self.assertEqual(preview.data["panel_changes"], [])
                self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.assertEqual(Panel.objects.filter(project=self.project).count(), 1)
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_extracts_supported_ata_codes_from_descriptions(self):
        for value, expected in (("12-34 ABC", "12-34"), ("ATA (1234) ABC", "12-34"),
                                ("Chapter 12 general", "12-00")):
            with self.subTest(value=value):
                content = self.workbook(panel="Imported panel", ata=value)
                preview = self.preview(content)
                self.assertEqual(preview.data["rejected_count"], 0, preview.data)
                self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
                self.assertEqual(ComplianceDocument.objects.get().ata_links.get().ata, expected)

    def test_ata_separators_are_normalized_per_line(self):
        separators = ["–", "—", "‑", "−", "/", ".", "_", ":", " ", " - ", "→", "***", " #+_ "]
        lines = [f"ATA 03{sep}{i:02d} Flight" for i, sep in enumerate(separators, 30)]
        content = self.workbook(panel="Systems", ata="\n".join([*lines, "21", "22"]))
        preview = self.preview(content)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        expected = [f"03-{i:02d}" for i in range(30, 30 + len(separators))]
        self.assertCountEqual(
            ComplianceDocument.objects.get().ata_links.values_list("ata", flat=True),
            [*expected, "21-00", "22-00"],
        )

    def test_digit_free_ata_labels_keep_their_spelling_and_panel(self):
        content = self.workbook(panel="Systems", ata=" Hardware \nSoftware\nNot applicable")
        preview = self.preview(content)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        links = ComplianceDocument.objects.get().ata_links
        self.assertCountEqual(links.values_list("ata", "panel_chapter__panel__name"), [
            ("Hardware", "Systems"), ("Software", "Systems"), ("Not applicable", "Systems"),
        ])
        self.assertEqual(self.preview(content).data["unchanged_count"], 1)

    def test_rejects_invalid_or_ambiguous_ata_values(self):
        for value in ("part A1234B", "invalid 27-100", "12-34-56", "12-34 and 56-78",
                      "03,30", "03; 30", "03→30→40", "03***100", "Hardware2", "a" * 129):
            with self.subTest(value=value):
                content = self.workbook(panel="Invalid panel", ata=value)
                preview = self.preview(content)
                self.assertEqual(preview.data["rejected_count"], 1, preview.data)
                self.assertEqual(preview.data["panel_changes"], [])
                self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_catalog_updates_are_project_scoped(self):
        other = Project.objects.exclude(pk=self.project.pk).first()
        panel = Panel.objects.create(project=other, ata="29-00", name="Other project")
        content = self.workbook(panel="Local", ata=29)
        preview = self.preview(content)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        panel.refresh_from_db()
        self.assertEqual(panel.name, "Other project")
        self.assertEqual(ComplianceDocument.objects.get().panel.project_id, self.project.pk)

    def test_conflicting_assignment_is_a_repeatable_document_update(self):
        content = self.workbook(panel="Flight Controls", ata=27)
        preview = self.preview(content)
        self.confirm(content, preview.data["confirmation_token"])
        document = ComplianceDocument.objects.get()
        version = document.version
        self.panel.discipline = "Preserved"
        self.panel.save()
        content = self.workbook(panel="Renamed", ata=27, record_id=document.pk)
        preview = self.preview(content)
        self.assertEqual(preview.data["updated_count"], 1)
        self.assertEqual(preview.data["warning_count"], 1)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.panel.refresh_from_db()
        document.refresh_from_db()
        self.assertEqual(self.panel.name, "Flight Controls")
        self.assertEqual(self.panel.discipline, "Preserved")
        self.assertEqual(document.version, version + 1)
        self.assertEqual(document.panel.name, "Renamed")
        self.assertEqual(self.preview(content).data["unchanged_count"], 1)

    def test_new_panel_attaches_to_existing_unassigned_document(self):
        content = self.workbook()
        preview = self.preview(content)
        self.confirm(content, preview.data["confirmation_token"])
        content = self.workbook(panel="New", ata=29, record_id=ComplianceDocument.objects.get().pk)
        preview = self.preview(content)
        self.assertEqual(preview.data["updated_count"], 1)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.assertEqual(ComplianceDocument.objects.get().panel.ata, "29-00")

    def test_new_panel_inserted_after_preview_rejects_confirmation(self):
        content = self.workbook(panel="New", ata=29)
        preview = self.preview(content)
        existing = Panel.objects.create(project=self.project, ata="29-00", name="Concurrent")
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 409)
        existing.refresh_from_db()
        self.assertEqual(existing.name, "Concurrent")
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_insert_between_revalidation_and_apply_conflicts_instead_of_overwriting(self):
        from compliance.imports import prepare_plan

        content = self.workbook(panel="Imported", ata=29)
        preview = self.preview(content)

        def prepare_with_competing_insert(*args, **kwargs):
            plan = prepare_plan(*args, **kwargs)
            Panel.objects.create(project=self.project, ata="29-00", name="Competing")
            return plan

        with patch("compliance.imports.prepare_plan", side_effect=prepare_with_competing_insert):
            response = self.confirm(content, preview.data["confirmation_token"])
        self.assertEqual(response.status_code, 409)
        self.assertFalse(ComplianceDocument.objects.exists())
        self.assertEqual(ImportAudit.objects.get().status, ImportAudit.Status.FAILED)

    def test_document_failure_rolls_back_panel_creation_and_rename(self):
        for ata in (27, 29):
            with self.subTest(ata=ata):
                content = self.workbook(panel="New", ata=ata)
                preview = self.preview(content)
                with patch("compliance.imports.ComplianceDocumentSerializer.create", side_effect=ValidationError("Failure")):
                    response = self.confirm(content, preview.data["confirmation_token"])
                self.assertEqual(response.status_code, 400)
                self.panel.refresh_from_db()
                self.assertEqual(self.panel.name, "Flight Controls")
                self.assertFalse(Panel.objects.filter(project=self.project, ata="29-00").exists())
                self.assertFalse(ComplianceDocument.objects.exists())

    def test_compliance_import_permission_does_not_grant_direct_organization_writes(self):
        denied = self.client.patch(
            f"/api/projects/hys/organization/panels/{self.panel.pk}/",
            {"name": "Direct rename"}, format="json",
        )
        self.assertEqual(denied.status_code, 403)
        content = self.workbook(panel="Imported rename", ata=27)
        preview = self.preview(content)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        self.panel.refresh_from_db()
        self.assertEqual(self.panel.name, "Flight Controls")
        self.assertEqual(ComplianceDocument.objects.get().panel.name, "Imported rename")
        role = ProjectRoleAssignment.objects.get(user=self.user, project=self.project)
        role.role = ProjectRoleAssignment.Role.VIEWER
        role.save()
        self.assertEqual(self.preview(content).status_code, 403)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 403)

    def test_personal_follows_survive_panel_changes_without_restricting_import(self):
        person = Person.objects.create(person_id="import-responsible", name="Responsible", email="responsible@example.test")
        assignment = ResponsibleAssignment.objects.create(panel=self.panel, person=person, responsibility_role="AS")
        content = self.workbook(panel="Flight Controls", ata=27)
        preview = self.preview(content)
        self.confirm(content, preview.data["confirmation_token"])
        document = ComplianceDocument.objects.get()
        follow = DocumentFollow.objects.create(user=self.user, document=document)
        content = self.workbook(panel="Renamed", ata=27, record_id=document.pk)
        preview = self.preview(content)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        assignment.refresh_from_db()
        self.assertEqual(assignment.panel_id, self.panel.pk)
        content = self.workbook(panel="New", ata=29, record_id=document.pk)
        preview = self.preview(content)
        self.assertEqual(preview.data["rejected_count"], 0)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        document.refresh_from_db()
        self.assertNotEqual(document.panel_id, self.panel.pk)
        self.assertTrue(DocumentFollow.objects.filter(pk=follow.pk, document=document).exists())

    def test_import_builds_to_be_issued_event_without_status_flow_column(self):
        content = self.workbook(
            status="To Be Issued",
            target_date=date(2026, 9, 10),
        )

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(confirmed.status_code, 201)
        document = ComplianceDocument.objects.get()
        event = document.workflow_events.get()
        self.assertEqual(document.status, "to_be_issued")
        self.assertEqual(document.target_date, date(2026, 9, 10))
        self.assertIsNone(document.release_date)
        self.assertEqual(
            (event.status, event.effective_date),
            ("to_be_issued", timezone.localdate()),
        )

    def test_import_appends_current_status_with_release_date(self):
        initial = self.workbook(
            status="To Be Issued",
            target_date=date(2026, 9, 10),
        )
        initial_preview = self.preview(initial)
        self.confirm(initial, initial_preview.data["confirmation_token"])
        delivered = self.workbook(
            status="Authority Review",
            target_date=date(2026, 9, 10),
            delivery_date=date(2026, 9, 18),
        )

        preview = self.preview(delivered)
        confirmed = self.confirm(delivered, preview.data["confirmation_token"])

        self.assertEqual(preview.data["updated_count"], 1)
        self.assertEqual(confirmed.status_code, 201)
        document = ComplianceDocument.objects.get()
        events = list(
            document.workflow_events.order_by("sequence").values_list("status", "effective_date")
        )
        self.assertEqual(
            events,
            [
                ("to_be_issued", timezone.localdate()),
                ("authority_review", timezone.localdate()),
            ],
        )
        self.assertEqual(document.status, "authority_review")
        self.assertEqual(document.release_date, date(2026, 9, 18))

    def test_dates_are_independent_of_each_other_and_workflow_history(self):
        content = self.workbook(
            status="Authority Review",
            target_date=date(2026, 9, 20),
            revised_target_date=date(2026, 9, 25),
            delivery_date=date(2026, 9, 18),
        )
        preview = self.preview(content)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.target_date, date(2026, 9, 20))
        self.assertEqual(document.revised_target_date, date(2026, 9, 25))
        self.assertEqual(document.release_date, date(2026, 9, 18))
        self.assertEqual(document.workflow_events.count(), 1)

        updated = self.workbook(
            status="Authority Review", target_date=date(2026, 10, 1),
            revised_target_date=date(2026, 9, 15), delivery_date=date(2026, 9, 10),
        )
        preview = self.preview(updated)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.assertEqual(self.confirm(updated, preview.data["confirmation_token"]).status_code, 201)
        document.refresh_from_db()
        self.assertEqual(document.target_date, date(2026, 10, 1))
        self.assertEqual(document.revised_target_date, date(2026, 9, 15))
        self.assertEqual(document.release_date, date(2026, 9, 10))
        self.assertEqual(document.workflow_events.count(), 1)

        cleared = self.workbook(status="Authority Review", revised_target_date="")
        preview = self.preview(cleared)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.assertEqual(self.confirm(cleared, preview.data["confirmation_token"]).status_code, 201)
        document.refresh_from_db()
        self.assertIsNone(document.revised_target_date)
        self.assertEqual(document.target_date, date(2026, 10, 1))
        self.assertEqual(document.release_date, date(2026, 9, 10))

    def test_delivery_date_without_target_is_accepted(self):
        content = self.workbook(status="To Be Issued", delivery_date=date(2026, 9, 18))
        preview = self.preview(content)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.status, "to_be_issued")
        self.assertIsNone(document.target_date)
        self.assertEqual(document.release_date, date(2026, 9, 18))

    def test_legacy_future_workflow_event_does_not_block_independent_dates(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Imported Document",
            status="to_be_issued", target_date=date(2028, 9, 20),
        )
        WorkflowEvent.objects.create(
            document=document, sequence=1, status="to_be_issued",
            effective_date=date(2028, 9, 20), source=WorkflowEvent.Source.IMPORT,
        )
        content = self.workbook(
            status="Authority Review", target_date=date(2028, 9, 20),
            delivery_date=date(2028, 9, 10),
        )

        preview = self.preview(content)
        self.assertEqual(preview.data["rejected_count"], 0, preview.data)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        document.refresh_from_db()
        self.assertEqual(document.release_date, date(2028, 9, 10))
        self.assertEqual(document.workflow_events.count(), 2)

    def test_explicit_out_of_order_transition_is_reported_in_preview(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-I")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Imported Document",
            status="to_be_issued",
        )
        WorkflowEvent.objects.create(
            document=document, sequence=1, status="to_be_issued",
            effective_date=date(2028, 9, 20), source=WorkflowEvent.Source.IMPORT,
        )
        response = self.preview(self.workbook(
            status="Authority Review", effective_date=date(2028, 9, 10),
            target_date=date(2028, 9, 20), delivery_date=date(2028, 9, 1),
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["rejected_count"], 1)
        self.assertIn("effective_date", response.data["invalid_documents"][0]["fields"])

    def test_date_only_import_preserves_existing_status(self):
        initial = self.workbook(status="Authority Review")
        preview = self.preview(initial)
        self.assertEqual(self.confirm(initial, preview.data["confirmation_token"]).status_code, 201)
        document = ComplianceDocument.objects.get()
        date_only = self.workbook(revised_target_date=date(2026, 9, 25))

        preview = self.preview(date_only)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.assertEqual(self.confirm(date_only, preview.data["confirmation_token"]).status_code, 201)
        document.refresh_from_db()
        self.assertEqual(document.status, "authority_review")
        self.assertEqual(document.revised_target_date, date(2026, 9, 25))
        self.assertEqual(document.workflow_events.count(), 1)
        unchanged = self.preview(date_only)
        self.assertEqual(unchanged.data["unchanged_count"], 1, unchanged.data)
