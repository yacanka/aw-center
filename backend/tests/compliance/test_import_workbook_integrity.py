"""Regression tests for values lost between Excel cells and the document planner."""

from tests.fixtures.workflow import CatalogTestMixin
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from orgs.models import Panel, Project, ProjectRoleAssignment
from compliance.models import ComplianceDocument, CoverPage


class WorkbookIntegrityTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        editor = get_user_model().objects.create_user("roundtrip-editor")
        ProjectRoleAssignment.objects.create(project=self.project, user=editor, domain="compliance", role="editor")
        self.client = APIClient()
        self.client.force_authenticate(editor)
        self.base = "/api/projects/hys/compliance-documents/"

    def document(self, number, name, **fields):
        return ComplianceDocument.objects.create(
            project=self.project, document_no=number, document_name=name,
            cover_page=CoverPage.objects.create(project=self.project), **fields,
        )

    def run_import(self, content):
        def upload():
            return SimpleUploadedFile("records.xlsx", content,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        preview = self.client.post(self.base + "imports/preview/", {"file": upload()})
        self.assertEqual(preview.status_code, 200, preview.data)
        confirmed = self.client.post(self.base + "imports/confirm/", {
            "file": upload(), "confirmation_token": preview.data["confirmation_token"],
        })
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        return confirmed.data

    def test_excel_errors_and_uncached_formulas_cannot_trigger_fallback_or_clear_issue(self):
        first = self.document("D1", "Alpha", document_issue="7")
        second = self.document("D2", "Bravo", document_issue="8")
        book = Workbook()
        sheet = book.active
        sheet.append(["Document No", "Document Name", "Issue", "Notes", "Unmapped"])
        sheet.append(["=Z2", "Alpha", "9", "wrong target"])
        sheet.append(["D2", "Bravo", "#REF!", "same notes"])
        sheet.append(["D2", "Bravo", None, "same notes"])
        sheet.append(["D3", "Charlie", "3", "independent", "#REF!"])
        content = BytesIO()
        book.save(content)
        result = self.run_import(content.getvalue())
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.document_issue, first.version, second.document_issue, second.version), ("7", 1, "8", 1))
        self.assertEqual((result["created_count"], result["rejected_count"]), (1, 2))
        self.assertEqual([set(e["fields"]) for e in result["invalid_documents"]], [{"document_no"}, {"document_issue"}])
        self.assertEqual([e["source_rows"] for e in result["invalid_documents"]], [[2], [3, 4]])

    def test_literal_export_round_trip_preserves_identity_revision_and_list_items(self):
        doc = self.document("-001", "=Reference", document_issue="A2", cat="CAT 1",
                            requirements=["Rule; appendix", "Clause, detail"], notes="#REF!")
        content = self.client.get(self.base + "export/").content
        book = load_workbook(BytesIO(content), data_only=False)
        self.assertTrue(all(cell.data_type != "f" for cell in book.active[2]))
        result = self.run_import(content)
        doc.refresh_from_db()
        self.assertEqual((doc.document_no, doc.document_name, doc.document_issue, doc.cat, doc.notes),
                         ("-001", "=Reference", "A2", "CAT 1", "#REF!"))
        self.assertEqual(doc.requirements, ["Rule; appendix", "Clause, detail"])
        self.assertEqual((doc.version, result["unchanged_count"]), (1, 1))

    def test_old_export_cannot_undo_edits_made_before_preview(self):
        doc = self.document("D1", "Original", notes="before")
        content = self.client.get(self.base + "export/").content
        edited = self.client.patch(self.base + str(doc.pk) + "/", {"version": 1, "notes": "after"}, format="json")
        self.assertEqual(edited.status_code, 200, edited.data)
        result = self.run_import(content)
        doc.refresh_from_db()
        self.assertEqual((doc.notes, doc.version), ("after", 2))
        self.assertEqual(result["invalid_documents"][0]["code"], "IMPORT_STALE_DOCUMENT")

    def test_replaying_an_applied_export_is_unchanged(self):
        doc = self.document("D2", "Panel report")
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        columns = {cell.value: cell.column for cell in book.active[1]}
        book.active.cell(2, columns["notes"]).value = "one edit"
        file = BytesIO()
        book.save(file)
        self.assertEqual(self.run_import(file.getvalue())["updated_count"], 1)
        self.assertEqual(self.run_import(file.getvalue())["unchanged_count"], 1)
        doc.refresh_from_db()
        self.assertEqual(doc.version, 2)

    def test_old_export_cannot_remove_new_panel_membership_or_revert_shared_cover(self):
        doc = self.document("D3", "Systems")
        sibling = self.document("D4", "Equipment")
        doc.cover_page.number = "SHARED"
        doc.cover_page.issue = "1"
        doc.cover_page.save()
        sibling.cover_page = doc.cover_page
        sibling.save()
        content = self.client.get(self.base + "export/").content
        updated = self.client.patch(self.base + str(doc.pk) + "/", {
            "version": 1, "cover_page": {"number": "SHARED", "issue": "2", "version": doc.cover_page.version},
        }, format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        result = self.run_import(content)
        doc.cover_page.refresh_from_db()
        self.assertEqual(doc.cover_page.issue, "2")
        self.assertEqual([error["code"] for error in result["invalid_documents"]], ["IMPORT_STALE_DOCUMENT"] * 2)

        content = self.client.get(self.base + "export/").content
        panel = Panel.objects.create(project=self.project, name="Avionics")
        doc.refresh_from_db()
        updated = self.client.patch(self.base + str(doc.pk) + "/", {
            "version": doc.version, "panel_assignments": [{"panel": panel.pk, "ata_chapters": []}],
        }, format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        result = self.run_import(content)
        self.assertEqual([error["code"] for error in result["invalid_documents"]], ["IMPORT_STALE_DOCUMENT"])
        current = self.client.get(self.base + str(doc.pk) + "/")
        self.assertEqual(current.data["panel_assignments"][0]["name"], "Avionics")

    def test_export_refuses_to_truncate_a_serialized_list(self):
        # Valid individual list items can exceed Excel's cell limit after JSON escaping.
        items = [str(i) + ";" + ('\\' * 245) for i in range(100)]
        self.document("D5", "Long list", requirements=items)
        response = self.client.get(self.base + "export/")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.data["code"], "COMPDOC_EXPORT_CELL_LIMIT")
