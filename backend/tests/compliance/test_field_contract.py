"""Regression coverage for the canonical document fields and import boundaries."""

from tests.fixtures.workflow import seed_projects
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, SimpleTestCase
from openpyxl import load_workbook
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment

from compliance.compdoc_import import map_headers
from compliance.imports import IMPORT_FIELDS


class CanonicalImportFieldTests(SimpleTestCase):
    def test_exact_bilingual_headers_take_precedence_over_fuzzy_matches(self):
        self.assertEqual(
            map_headers([
                "Documnt Name", "DOKÜMAN İSMİ", "Uyum Dokümanı No", "Doküman Revizyonu",
                "Uyum Kapağı No", "Kapak Revizyonu", "Dosya Yolu",
            ], IMPORT_FIELDS),
            {
                "DOKÜMAN İSMİ": "document_name", "Uyum Dokümanı No": "document_no",
                "Doküman Revizyonu": "document_issue", "Uyum Kapağı No": "cover_page_no",
                "Kapak Revizyonu": "cover_page_issue",
            },
        )

    def test_legacy_source_headers_map_to_canonical_targets(self):
        self.assertEqual(
            map_headers([
                "tech_doc_no", "tech_doc_issue", "ubm_target_date",
                "ubm_revised_target_date", "ubm_delivery_date",
            ], IMPORT_FIELDS),
            {
                "tech_doc_no": "document_no", "tech_doc_issue": "document_issue",
                "ubm_target_date": "target_date",
                "ubm_revised_target_date": "revised_target_date",
                "ubm_delivery_date": "release_date",
            },
        )

    def test_removed_source_columns_cannot_capture_primary_fields(self):
        columns = [
            "tech_doc_no_2", "Tech Doc No 2", "tech_doc_issue_2", "Tech Doc Issue 2",
            "delivered_tech_doc_issue", "Delivered Issue", "Delivery Issue",
            "delivered_tech_doc_issue_2", "Delivered Tech Doc Issue 2",
            "number", "issue", "release_date",
        ]
        self.assertEqual(map_headers(columns, IMPORT_FIELDS), {
            "number": "document_no", "issue": "document_issue", "release_date": "release_date",
        })


class CanonicalDocumentApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_projects()
        cls.project = Project.objects.get(slug="hys")
        cls.user = get_user_model().objects.create_user("field-editor")
        ProjectRoleAssignment.objects.create(
            project=cls.project, user=cls.user, domain="compliance", role="editor",
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.url = "/api/projects/hys/compliance-documents/"

    def test_canonical_fields_round_trip_with_distinct_cover_page_fields(self):
        payload = {
            "document_name": "Canonical document", "cover_page": {"number": "CP-123", "issue": "C"},
            "document_no": "TD-123", "document_issue": "B", "target_date": "2026-10-01",
            "revised_target_date": "2026-11-01", "release_date": "2026-09-01",
        }
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        for field, value in payload.items():
            if field != "cover_page":
                self.assertEqual(response.data.get(field), value, field)
        self.assertEqual(response.data["cover_page"]["number"], "CP-123")
        self.assertEqual(response.data["cover_page"]["issue"], "C")
        for query in ({"search": "TD-123"}, {"document_no": "TD-123"},
                      {"document_issue": "B"}, {"revised_target_date": "2026-11-01"},
                      {"ordering": "-release_date"}):
            listed = self.client.get(self.url, query)
            self.assertEqual(listed.status_code, 200, listed.data)
            self.assertEqual(listed.data["count"], 1)
        detail = f'{self.url}{response.data["id"]}/'
        updated = self.client.patch(detail, {
            "version": response.data["version"], "document_issue": "D", "release_date": None,
        }, format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["document_issue"], "D")
        self.assertIsNone(updated.data["release_date"])
        self.assertEqual(self.client.patch(detail, {
            "version": 1, "document_no": "STALE",
        }, format="json").status_code, 409)

    def test_field_metadata_exposes_only_current_document_fields(self):
        response = self.client.get(f"{self.url}fields/")
        self.assertEqual(response.status_code, 200, response.data)
        fields = {field["key"]: field for field in response.data["fields"]}
        self.assertEqual(response.data["schema_version"], 5)
        self.assertEqual({key for key, field in fields.items() if field["required"]}, {"document_name"})
        self.assertTrue({
            "document_name", "document_no", "document_issue", "target_date", "revised_target_date", "release_date",
        } <= fields.keys())
        self.assertFalse({
            "name", "number", "issue", "path", "document_name_key", "cover_page_no_key",
            "document_no_key", "company_key", "panel_key", "panel_snapshot",
            "tech_doc_no", "tech_doc_issue", "ubm_target_date", "ubm_revised_target_date",
            "ubm_delivery_date", "tech_doc_no_2", "tech_doc_issue_2",
            "delivered_tech_doc_issue", "delivered_tech_doc_issue_2",
        } & fields.keys())
        self.assertEqual(fields["release_date"]["filter_kind"], "date")
        self.assertEqual(fields["company"]["filter_kind"], "text")

    def test_exported_canonical_fields_can_be_imported_without_manual_mapping(self):
        created = self.client.post(self.url, {
            "document_name": "Export and import document",
            "document_no": "TD-123",
            "document_issue": "B",
            "cover_page": {"number": "CP-123", "issue": "C"},
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertFalse({"name", "number", "issue", "path"} & created.data.keys())

        exported = self.client.get(f"{self.url}export/")
        self.assertEqual(exported.status_code, 200)
        workbook = load_workbook(BytesIO(exported.content), read_only=True)
        try:
            headers = set(next(workbook.active.values))
        finally:
            workbook.close()
        self.assertTrue({
            "Belge Adı", "Belge No", "Belge Revizyonu", "Kapak No", "Kapak Revizyonu",
        } <= headers)
        self.assertFalse({"name", "number", "issue", "path", "panel_assignments"} & headers)

        def exported_upload():
            return SimpleUploadedFile(
                "regression.xlsx", exported.content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

        preview = self.client.post(f"{self.url}imports/preview/", {"file": exported_upload()}, format="multipart")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["missing_columns"], [])
        self.assertEqual(preview.data["unchanged_count"], 1)
        self.assertEqual(preview.data["rejected_count"], 0)
        confirmed = self.client.post(f"{self.url}imports/confirm/", {
            "file": exported_upload(), "confirmation_token": preview.data["confirmation_token"],
        }, format="multipart")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(confirmed.data["unchanged_count"], 1)
