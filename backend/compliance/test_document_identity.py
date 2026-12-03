"""Project-scoped document identity with independently optional numbers."""
from io import BytesIO

import pandas as pd
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment
from .models import ComplianceDocument, CoverPage


class DocumentIdentityTests(TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="ozgur")
        self.user = get_user_model().objects.create_user("identity-editor")
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user,
                                            domain="compliance", role="editor")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = "/api/projects/ozgur/compliance-documents/"

    def create(self, name="Document", cover="CP-1", **extra):
        return self.client.post(self.base, {
            "document_name": name, "cover_page": {"number": cover}, **extra,
        }, format="json")

    def preview(self, rows):
        output = BytesIO()
        pd.DataFrame(rows).to_excel(output, index=False)
        self.content = output.getvalue()
        return self.client.post(self.base + "imports/preview/", {"file": self.upload()}, format="multipart")

    def upload(self):
        return SimpleUploadedFile("identity.xlsx", self.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def confirm(self, preview):
        return self.client.post(self.base + "imports/confirm/", {
            "file": self.upload(), "confirmation_token": preview.data["confirmation_token"],
        }, format="multipart")

    def test_import_fills_partial_identity_and_exact_group_wins(self):
        for name, cover, number in (("Name only", "", None), ("By cover", "CP-2", None), ("By number", "", "003")):
            page = CoverPage.objects.create(project=self.project, number=cover)
            ComplianceDocument.objects.create(project=self.project, document_name=name, cover_page=page, document_no=number)
        preview = self.preview([
            {"Document Name": "Name only", "Cover Page No": "CP-1", "Document No": "001"},
            {"Document Name": "By cover", "Cover Page No": "CP-2", "Document No": "002"},
            {"Document Name": "By number", "Cover Page No": "CP-3", "Document No": "003"},
        ])
        self.assertEqual(preview.data["updated_count"], 3, preview.data)
        self.assertEqual(self.confirm(preview).status_code, 201)
        exact = self.preview([{"Document Name": "By cover", "Cover Page No": "CP-2", "Document No": "004"}])
        self.assertEqual(exact.data["created_count"], 1, exact.data)
        self.assertEqual(self.confirm(exact).status_code, 201)
        sparse = self.preview([{"Document Name": "By cover", "Cover Page No": "CP-2"}])
        self.assertEqual(sparse.data["invalid_documents"][0]["code"], "IMPORT_IDENTITY_CONFLICT")
        exact = self.preview([{"Document Name": "By cover", "Document No": "002"}])
        self.assertEqual(exact.data["unchanged_count"], 1, exact.data)

    def test_database_uses_normalized_group_even_with_independent_blank_covers(self):
        first = CoverPage.objects.create(project=self.project, number="")
        second = CoverPage.objects.create(project=self.project, number="")
        ComplianceDocument.objects.create(project=self.project, cover_page=first, document_name="Straße", document_no=" A ")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ComplianceDocument.objects.create(project=self.project, cover_page=second, document_name=" STRASSE ", document_no="a")
        ComplianceDocument.objects.create(project=self.project, cover_page=second, document_name="STRASSE", document_no="b")

    def test_case_variants_of_a_numbered_cover_reuse_one_cover(self):
        preview = self.preview([
            {"Document Name": "First", "Cover Page No": "CP-Test"},
            {"Document Name": "Second", "Cover Page No": "cp-test"},
        ])
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertEqual(CoverPage.objects.get().number, "CP-Test")
        created = self.create(name="Third", cover="CP-TEST")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(CoverPage.objects.count(), 1)

    def test_partial_save_updates_only_the_corresponding_identity_key(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-1")
        document = ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Stored")
        document.document_name = "Unsaved edit"
        document.document_no = "No-1"
        document.save(update_fields=["document_no"])
        document.refresh_from_db()
        self.assertEqual(document.document_name, "Stored")
        self.assertEqual(document.document_name_key, "stored")
        self.assertEqual(document.document_no_key, "no-1")

    def test_only_name_is_required(self):
        accepted = self.create()
        self.assertEqual(accepted.status_code, 201, accepted.data)
        self.assertEqual(accepted.data["status"], "unknown")
        self.assertIsNone(accepted.data["panel"])
        self.assertIsNone(accepted.data["document_no"])
        fields = self.client.get(self.base + "fields/").data["fields"]
        self.assertEqual({field["key"] for field in fields if field["required"]}, {"document_name"})
        for blank in ("", "  ", None):
            self.assertEqual(self.create(name=blank, cover="CP-2").status_code, 400)
            result = self.create(name=f"Other {blank!r}", cover=blank)
            self.assertEqual(result.status_code, 201, result.data)
            self.assertEqual(result.data["cover_page"]["number"], "")
        for payload in ({"document_name": "Missing cover"}, {"document_name": "Missing number", "cover_page": {}}):
            self.assertEqual(self.client.post(self.base, payload, format="json").status_code, 201)
        self.assertEqual(self.client.post(self.base, {"cover_page": {"number": "CP-3"}}, format="json").status_code, 400)

    def test_identity_is_a_project_scoped_triple_and_technical_numbers_may_repeat(self):
        self.assertEqual(self.create(document_no="TD-SHARED").status_code, 201)
        self.assertEqual(self.create(name="Other", document_no="TD-SHARED").status_code, 201)
        self.assertEqual(self.create(cover="CP-2", document_no="TD-SHARED").status_code, 201)
        self.assertEqual(self.create(document_no="TD-OTHER").status_code, 201)
        duplicate = self.create(document_no="TD-SHARED")
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        other = Project.objects.get(slug="aesa")
        ProjectRoleAssignment.objects.create(project=other, user=self.user, domain="compliance", role="editor")
        response = self.client.post("/api/projects/aesa/compliance-documents/", {
            "document_name": "Document", "cover_page": {"number": "CP-1"},
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_patch_can_clear_number_and_preserves_name_and_uniqueness(self):
        first = self.create().data
        second = self.create(name="Other").data
        url = self.base + second["id"] + "/"
        for payload in ({"document_name": " "}, {"document_name": first["document_name"]}):
            response = self.client.patch(url, {"version": 1, **payload}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
        response = self.client.patch(url, {"version": 1, "notes": "Optional edit"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.patch(url, {"version": 2, "cover_page": {"number": ""}}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["cover_page"]["number"], "")

    def test_model_validation_rejects_missing_name(self):
        CoverPage(project=self.project, number="").full_clean()
        legacy = CoverPage.objects.create(project=self.project, number="")
        document = ComplianceDocument(project=self.project, cover_page=legacy, document_name=" ")
        with self.assertRaises(ValidationError):
            document.full_clean()

    def test_import_accepts_name_only_and_rejects_missing_name(self):
        preview = self.preview([{"Document Name": "Document"}])
        self.assertEqual(preview.data["missing_columns"], [])
        self.assertEqual(preview.data["created_count"], 1)
        preview = self.preview([
            {"Document Name": "Valid", "Cover Page Number": "CP-1"},
            {"Document Name": "Blank", "Cover Page Number": " "},
            {"Document Name": " ", "Cover Page Number": "CP-2"},
        ])
        self.assertEqual(preview.data["created_count"], 2, preview.data)
        self.assertEqual(preview.data["rejected_count"], 1)
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertEqual(ComplianceDocument.objects.count(), 2)

    def test_import_creates_a_distinct_group_for_different_populated_technical_number(self):
        self.create(name="Existing", document_no="TD-SHARED")
        preview = self.preview([
            {"Document Name": "New", "Cover Page Number": "CP-1", "Technical Document No": "TD-SHARED"},
            {"Document Name": "Existing", "Cover Page Number": "CP-1", "Technical Document No": "TD-UPDATED"},
        ])
        self.assertEqual(preview.data["created_count"], 2, preview.data)
        self.assertEqual(preview.data["updated_count"], 0, preview.data)
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertEqual(ComplianceDocument.objects.count(), 3)
        self.assertEqual(set(ComplianceDocument.objects.filter(document_name="Existing").values_list(
            "document_no", flat=True,
        )), {"TD-SHARED", "TD-UPDATED"})
