"""Regression tests for values lost between Excel cells and the document planner."""

import json
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from orgs.models import Panel, Project, ProjectRoleAssignment
from compliance.models import ComplianceDocument, CoverPage, DocumentStatus
from compliance.panel_assignments import document_panel_data, store_panel_data
from compliance.workbook_format import PANEL_HEADERS, PANELS_SHEET, REGISTER_HEADERS
from tests.fixtures.workflow import CatalogTestMixin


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

    def import_edited_export(self, **changes):
        # Exercise older editable exports, which carry the exact relation as JSON.
        document = ComplianceDocument.objects.get(project=self.project)
        state = document_panel_data(document)
        panels = state["panel_assignments"]
        record = {
            "id": str(document.pk), "record_version": document.version,
            "document_name": document.document_name, "document_no": document.document_no,
            "panel": "\n".join(item["name"] for item in panels),
            "ata": "\n".join(sorted({ata for item in panels for ata in item["ata_chapters"]}
                                     | set(state["unassigned_ata_chapters"]))),
            "panel_assignments": json.dumps({
                "panel_assignments": [{"name": item["name"], "ata_chapters": item["ata_chapters"]} for item in panels],
                "unassigned_ata_chapters": state["unassigned_ata_chapters"],
            }),
            **changes,
        }
        book = Workbook()
        sheet = book.active
        sheet.append(tuple(record))
        sheet.append(tuple(record.values()))
        content = BytesIO()
        book.save(content)
        return self.run_import(content.getvalue())

    def document_with_panel(self):
        panel = Panel.objects.create(project=self.project, name="06 - Systems", ata="27-00")
        doc = self.document("D1", "Report", panel=panel)
        store_panel_data(doc, document_panel_data(doc))
        return doc

    def test_visible_ata_edit_preserves_prefixed_panel_and_allows_clearing(self):
        doc = self.document_with_panel()
        result = self.import_edited_export(ata="ATA 03–30 Flight")
        self.assertEqual(result["updated_count"], 1)
        self.assertEqual(doc.ata_links.get().ata, "03-30")
        self.assertEqual(doc.ata_links.get().panel_chapter.panel_id, doc.panel_id)
        self.assertEqual(self.import_edited_export(ata=None)["updated_count"], 1)
        self.assertFalse(doc.ata_links.exists())
        self.assertEqual(doc.panel_links.get().panel_id, doc.panel_id)

    def test_editable_workbook_proposes_corrections_on_register_and_panel_sheets(self):
        doc = self.document_with_panel()
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        columns = {cell.value: cell.column for cell in book.active[1]}
        book.active.cell(2, columns[REGISTER_HEADERS["document_name"]]).value = "Report\n"
        book[PANELS_SHEET].cell(2, PANEL_HEADERS.index("ATA") + 1).value = 190
        content = BytesIO()
        book.save(content)
        result = self.run_import(content.getvalue())
        self.assertEqual(result["updated_count"], 1)
        self.assertEqual({w["code"] for w in result["warnings"]},
                         {"IMPORT_ATA_LEADING_ZERO", "IMPORT_EMPTY_LINES_REMOVED"})
        self.assertEqual(doc.ata_links.get().ata, "01-90")

    def test_visible_panel_edit_reports_conflicting_ata(self):
        doc = self.document_with_panel()
        result = self.import_edited_export(panel="Structures")
        self.assertEqual(result["updated_count"], 1)
        self.assertEqual(result["warnings"][0]["fields"], {"ata": ["27-00"]})
        self.assertEqual(doc.panel_links.get().panel.name, "Structures")
        self.assertIsNone(doc.ata_links.get(ata="27-00").panel_chapter_id)

    def test_invalid_visible_ata_cannot_fall_back_to_hidden_assignments(self):
        doc = self.document_with_panel()
        self.assertEqual(self.import_edited_export(ata="03;30")["rejected_count"], 1)
        self.assertEqual(doc.ata_links.get().ata, "27-00")

    def test_reordered_equivalent_codes_keep_unassigned_chapters(self):
        doc = self.document_with_panel()
        doc.ata_links.create(ata="21-00")
        result = self.import_edited_export(ata="ATA 27\n21–00")
        self.assertEqual(result["unchanged_count"], 1)
        self.assertIsNone(doc.ata_links.get(ata="21-00").panel_chapter_id)

    def test_both_visible_edits_replace_hidden_selection(self):
        doc = self.document_with_panel()
        result = self.import_edited_export(panel="Structures", ata="53")
        self.assertEqual(result["updated_count"], 1)
        self.assertEqual(doc.panel_links.get().panel.name, "Structures")
        self.assertEqual(doc.ata_links.get().ata, "53-00")
        self.assertEqual(doc.ata_links.get().panel_chapter.panel.name, "Structures")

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

    def test_multiple_methods_survive_export_edit_and_reimport(self):
        doc = self.document("001", "Methods", moc="M", moc_values=["4", "6"])
        content = self.client.get(self.base + "export/").content
        book = load_workbook(BytesIO(content))
        sheet = book.active
        columns = {cell.value: cell.column for cell in sheet[1]}
        self.assertEqual(sheet.cell(2, columns["MOC"]).value, "4, 6")
        self.assertEqual(self.run_import(content)["unchanged_count"], 1)
        sheet.cell(2, columns["MOC"]).value = "6 / 7"
        edited = BytesIO()
        book.save(edited)
        self.assertEqual(self.run_import(edited.getvalue())["updated_count"], 1)
        doc.refresh_from_db()
        self.assertEqual((doc.moc, doc.moc_values), ("M", ["6", "7"]))

    def test_editable_export_contains_literal_lists_and_clears_an_empty_optional_cell(self):
        doc = self.document("001", "Handbook", notes="before", requirements=["Clause; detail", "Other, detail"])
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        sheet = book.active
        columns = {cell.value: cell.column for cell in sheet[1]}
        self.assertIn("Panel Atamaları", book.sheetnames)
        self.assertEqual(sheet.cell(2, columns["Gereksinimler"]).value, "Clause; detail\nOther, detail")
        sheet.cell(2, columns["Notlar"]).value = None
        content = BytesIO()
        book.save(content)
        self.assertEqual(self.run_import(content.getvalue())["updated_count"], 1)
        doc.refresh_from_db()
        self.assertIsNone(doc.notes)
        self.assertEqual(doc.document_no, "001")
        self.assertEqual(doc.requirements, ["Clause; detail", "Other, detail"])

    def test_multiple_responsibles_round_trip_in_one_cell(self):
        doc = self.document("001", "Handbook", responsible="Team A")
        contacts = ["Team, A", "Team B", "External specialist " + "X" * 65]
        result = self.import_edited_export(responsible="; ".join(contacts[:2]) + "\n\n" + contacts[2])
        self.assertEqual(result["updated_count"], 1, result)
        doc.refresh_from_db()
        self.assertEqual(doc.responsible, "\n".join(contacts))
        content = self.client.get(self.base + "export/").content
        sheet = load_workbook(BytesIO(content)).active
        column = next(cell.column for cell in sheet[1] if cell.value == REGISTER_HEADERS["responsible"])
        self.assertEqual(sheet.cell(2, column).value, doc.responsible)
        self.assertEqual(self.run_import(content)["unchanged_count"], 1)
        self.assertEqual(ComplianceDocument.objects.filter(project=self.project).count(), 1)

    def test_editable_export_distinguishes_an_absent_column_from_an_empty_cell(self):
        doc = self.document("001", "Handbook", notes="before", responsible="Engineer")
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        sheet = book.active
        columns = {cell.value: cell.column for cell in sheet[1]}
        sheet.cell(2, columns[REGISTER_HEADERS["responsible"]]).value = None
        sheet.delete_cols(columns[REGISTER_HEADERS["notes"]])
        content = BytesIO()
        book.save(content)
        self.assertEqual(self.run_import(content.getvalue())["updated_count"], 1)
        doc.refresh_from_db()
        self.assertIsNone(doc.responsible)
        self.assertEqual(doc.notes, "before")

    def test_company_round_trip_distinguishes_uuid_edit_empty_and_absent_column(self):
        doc = self.document("D1", "Handbook", company="=North")
        original = self.client.get(self.base + "export/").content
        book = load_workbook(BytesIO(original))
        sheet = book.active
        column = next(cell.column for cell in sheet[1] if cell.value == "Company")
        company = sheet.cell(2, column)
        self.assertEqual((company.value, company.data_type, company.number_format), ("=North", "s", "@"))
        self.assertTrue(company.quotePrefix)
        self.assertEqual(self.run_import(original)["unchanged_count"], 1)

        company.value = "South"
        content = BytesIO()
        book.save(content)
        self.assertEqual(self.run_import(content.getvalue())["updated_count"], 1)
        doc.refresh_from_db()
        self.assertEqual((doc.company, doc.version), ("South", 2))
        self.assertEqual(doc.history.count(), 2)
        self.assertEqual(self.run_import(original)["invalid_documents"][0]["code"], "IMPORT_STALE_DOCUMENT")

        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        book.active.cell(2, column).value = None
        cleared = BytesIO()
        book.save(cleared)
        book.active.delete_cols(column)
        missing = BytesIO()
        book.save(missing)
        self.assertEqual(self.run_import(missing.getvalue())["unchanged_count"], 1)
        doc.refresh_from_db()
        self.assertEqual(doc.company, "South")
        self.assertEqual(self.run_import(cleared.getvalue())["updated_count"], 1)
        doc.refresh_from_db()
        self.assertEqual((doc.company, doc.version), ("", 3))
        self.assertEqual(ComplianceDocument.objects.count(), 1)

    def test_editable_company_change_cannot_overwrite_another_uuid(self):
        first = self.document("D1", "Report", company="North")
        second = self.document("D1", "Report", company="South")
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        columns = {cell.value: cell.column for cell in book.active[1]}
        for row in (2, 3):
            if book.active.cell(row, columns[REGISTER_HEADERS["id"]]).value == str(first.pk):
                book.active.cell(row, columns["Company"]).value = " south "
        content = BytesIO()
        book.save(content)
        result = self.run_import(content.getvalue())
        self.assertGreater(result["rejected_count"], 0)
        self.assertEqual(result["updated_count"], 0)
        self.assertCountEqual(ComplianceDocument.objects.values_list("pk", "company", "version"), [
            (first.pk, "North", 1), (second.pk, "South", 1),
        ])

    def test_editable_export_preserves_literal_tbd_and_uses_status_catalog_labels(self):
        DocumentStatus.objects.update_or_create(project=self.project, value="to_be_issued", defaults={"label": "To Be Issued"})
        DocumentStatus.objects.update_or_create(project=self.project, value="custom_review", defaults={"label": "QA Review"})
        doc = self.document("001", "Handbook", notes="TBD", status="to_be_issued")
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        sheet = book.active
        columns = {cell.value: cell.column for cell in sheet[1]}
        status = sheet.cell(2, columns[REGISTER_HEADERS["status"]])
        self.assertEqual(status.value, "In Design")
        status.value = "QA Review"
        content = BytesIO()
        book.save(content)
        self.assertEqual(self.run_import(content.getvalue())["updated_count"], 1)
        doc.refresh_from_db()
        self.assertEqual((doc.status, doc.notes), ("custom_review", "TBD"))
        self.assertFalse(DocumentStatus.objects.filter(project=self.project, value="qa_review").exists())

    def test_workbook_panel_pairs_follow_the_reference_after_document_rows_are_reordered(self):
        doc = self.document_with_panel()
        self.document("D2", "Second")
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        sheet = book.active
        first, second = tuple(sheet.values)[1:]
        for row, data in enumerate((second, first), 2):
            for col, value in enumerate(data, 1):
                sheet.cell(row, col).value = value
        assignments = book[PANELS_SHEET]
        self.assertEqual(tuple(assignments.values)[0], PANEL_HEADERS)
        key = assignments["A2"].value
        assignments["C2"] = "03-30"
        assignments.append((key, "Structures", None))
        assignments.append((key, None, "53-00"))
        content = BytesIO()
        book.save(content)
        self.assertEqual(self.run_import(content.getvalue())["updated_count"], 1)
        doc.refresh_from_db()
        self.assertEqual({item["name"]: item["ata_chapters"] for item in document_panel_data(doc)["panel_assignments"]},
                         {"06 - Systems": ["03-30"], "Structures": []})
        self.assertEqual(document_panel_data(doc)["unassigned_ata_chapters"], ["53-00"])

    def test_editable_export_shows_shared_cover_impact_from_one_changed_row(self):
        first = self.document("D1", "First")
        second = self.document("D2", "Second")
        first.cover_page.number = "CP-1"
        first.cover_page.issue = "R1"
        first.cover_page.save()
        second.cover_page = first.cover_page
        second.save()
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        sheet = book.active
        columns = {cell.value: cell.column for cell in sheet[1]}
        doc_column = columns[REGISTER_HEADERS["document_no"]]
        row = next(c.row for c in (sheet.cell(2, doc_column), sheet.cell(3, doc_column)) if c.value == "D1")
        sheet.cell(row, columns[REGISTER_HEADERS["cover_page_issue"]]).value = "R2"
        content = BytesIO()
        book.save(content)
        result = self.run_import(content.getvalue())
        self.assertEqual(result["rejected_count"], 0)
        first.cover_page.refresh_from_db()
        self.assertEqual(first.cover_page.issue, "R2")
        impact = next(warning for warning in result["warnings"] if warning["code"] == "IMPORT_SHARED_COVER_IMPACT")
        self.assertEqual(impact["fields"]["document_id"], str(second.pk))

    def test_editable_export_rejects_an_existing_row_without_its_record_version(self):
        doc = self.document("001", "Handbook", notes="before")
        book = load_workbook(BytesIO(self.client.get(self.base + "export/").content))
        sheet = book.active
        columns = {cell.value: cell.column for cell in sheet[1]}
        sheet.cell(2, columns[REGISTER_HEADERS["record_version"]]).value = None
        sheet.cell(2, columns[REGISTER_HEADERS["notes"]]).value = "after"
        content = BytesIO()
        book.save(content)
        self.assertEqual(self.run_import(content.getvalue())["rejected_count"], 1)
        doc.refresh_from_db()
        self.assertEqual(doc.notes, "before")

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
        book.active.cell(2, columns[REGISTER_HEADERS["notes"]]).value = "one edit"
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

    def test_export_preserves_long_list_items_without_special_escaping(self):
        items = [str(i) + ";" + ('\\' * 245) for i in range(100)]
        self.document("D5", "Long list", requirements=items)
        response = self.client.get(self.base + "export/")
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(BytesIO(response.content)).active
        columns = {cell.value: cell.column for cell in sheet[1]}
        self.assertEqual(sheet.cell(2, columns[REGISTER_HEADERS["requirements"]]).value, "\n".join(items))

    def test_export_refuses_to_truncate_an_oversized_cell(self):
        self.document("D5", "Long note", notes="A" * 32768)
        response = self.client.get(self.base + "export/")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.data["code"], "COMPDOC_EXPORT_CELL_LIMIT")
