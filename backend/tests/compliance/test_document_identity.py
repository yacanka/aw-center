"""Project-scoped technical numbers and fallback identities for unnumbered documents."""
from tests.fixtures.workflow import CatalogTestMixin
from io import BytesIO
from itertools import permutations
from uuid import uuid4

import pandas as pd
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Panel, Project, ProjectRoleAssignment
from compliance.import_groups import Fragment, document_groups
from compliance.models import ComplianceDocument, CoverPage


class DocumentIdentityTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.user = get_user_model().objects.create_user("identity-editor")
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user,
                                            domain="compliance", role="editor")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = "/api/projects/hys/compliance-documents/"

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

    def test_company_scopes_numbers_and_drafts_and_preserves_the_display_name(self):
        for number in (None, "D-01"):
            for company in (" Ağaç ", "Other", ""):
                response = self.create(company=company, document_no=number)
                self.assertEqual(response.status_code, 201, response.data)
                self.assertEqual(response.data["company"], company.strip())
                self.assertNotIn("company_key", response.data)
            self.assertEqual(self.create(company="AĞAÇ", document_no=number).status_code, 400)
        for field in ("company", "search"):
            result = self.client.get(self.base, {field: "ĞA"})
            self.assertEqual(result.data["count"], 2)
            self.assertEqual({row["company"] for row in result.data["results"]}, {"Ağaç"})
        for company in ("One\nTwo", "x" * 129):
            self.assertEqual(self.create(name="Invalid", company=company).status_code, 400)

    def test_panels_scope_numbers_and_drafts_and_reject_conflicting_moves(self):
        for number in (None, "D-01"):
            for name in ("Systems", "Electrical", ""):
                panels = [{"name": name}] if name else []
                response = self.create(company="One", document_no=number, panel_assignments=panels)
                self.assertEqual(response.status_code, 201, response.data)
                self.assertNotIn("panel_key", response.data)
            duplicate = self.create(company="one", document_no=number, panel_assignments=[{"name": " SYSTEMS "}])
            self.assertEqual(duplicate.status_code, 400)
            self.assertIn("document_no" if number else "document_name", duplicate.data["errors"])
            url = self.base + response.data["id"] + "/"
            rejected = self.client.patch(url, {
                "version": 1, "panel_assignments": [{"name": "Electrical"}],
            }, format="json")
            self.assertEqual(rejected.status_code, 400, rejected.data)
            self.assertEqual(self.client.get(url).data["version"], 1)

    def test_full_panel_set_is_order_independent_and_stable_across_renames_and_ata_changes(self):
        systems = Panel.objects.create(project=self.project, name="Systems", ata="27-00")
        electrical = Panel.objects.create(project=self.project, name="Electrical")
        first = self.create(panel=electrical.pk)
        self.assertEqual(first.status_code, 201, first.data)
        both = self.create(panel_assignments=[{"panel": systems.pk}, {"panel": electrical.pk}])
        self.assertEqual(both.status_code, 201, both.data)
        systems.name = "Avionics"
        systems.save()
        duplicate = self.create(panel_assignments=[
            {"name": "electrical"}, {"name": "Avionics", "ata_chapters": ["27-00"]},
        ])
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        result = self.client.patch(self.base + both.data["id"] + "/", {
            "version": 1, "notes": "Keep memberships",
        }, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(len(result.data["panel_assignments"]), 2)

    def test_import_matches_panel_before_number_and_draft_promotion(self):
        rows = [{"Document Name": "Shared", "Company": "One", "Panel": panel}
                for panel in ("Systems", "Electrical")]
        preview = self.preview(rows)
        self.assertEqual(preview.data["created_count"], 2, preview.data)
        self.assertEqual(self.confirm(preview).status_code, 201)
        for row in rows:
            row["Document No"] = "01"
            row["Notes"] = row["Panel"]
        preview = self.preview(rows[::-1])
        self.assertEqual(preview.data["updated_count"], 2, preview.data)
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertEqual(self.preview(rows).data["unchanged_count"], 2)
        self.assertCountEqual(ComplianceDocument.objects.values_list("panel__name", "notes"), [
            ("Systems", "Systems"), ("Electrical", "Electrical"),
        ])
        missing = self.preview([{"Document Name": "Shared", "Company": "One", "Document No": "01"}])
        self.assertEqual(missing.data["rejected_count"], 1, missing.data)
        systems = ComplianceDocument.objects.get(panel__name="Systems")
        collision = self.preview([{**rows[1], "Record ID": str(systems.pk)}])
        self.assertEqual(collision.data["rejected_count"], 1, collision.data)
        self.assertEqual(collision.data["updated_count"], 0)
        new_panel = self.preview([{**rows[0], "Panel": "Structures"}])
        self.assertEqual(new_panel.data["created_count"], 1)
        self.assertEqual(self.confirm(new_panel).status_code, 201)
        systems.refresh_from_db()
        self.assertEqual(systems.panel.name, "Systems")

    def test_company_changes_preserve_identity_and_reject_collisions(self):
        first = self.create(company="One", document_no="01").data
        self.create(company="Two", document_no="01")
        url = self.base + first["id"] + "/"
        self.assertEqual(self.client.patch(url, {"company": " TWO ", "version": 1}, format="json").status_code, 400)
        result = self.client.patch(url, {"company": "Three", "version": 1}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        document = ComplianceDocument.objects.get(pk=first["id"])
        self.assertEqual((document.company_key, document.version), ("three", 2))
        self.assertCountEqual(document.history.values_list("company", flat=True), ["One", "Three"])

    def test_company_import_groups_drafts_and_numbers_independent_of_order(self):
        for company in ("One", "Two", ""):
            self.assertEqual(self.create(company=company).status_code, 201)
        rows = [
            {"Document Name": "Document", "Document No": "01", "Company": company}
            for company in ("one", " ONE ", "Two", "Three")
        ]
        preview = self.preview(rows)
        self.assertEqual((preview.data["created_count"], preview.data["updated_count"]), (1, 2))
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertCountEqual(ComplianceDocument.objects.values_list("company", "document_no"), [
            ("One", "01"), ("Two", "01"), ("Three", "01"), ("", None),
        ])
        self.assertEqual(self.preview(rows[::-1]).data["unchanged_count"], 3)
        no_column = self.preview([{"Document Name": "Document", "Document No": "01"}])
        self.assertEqual(no_column.data["updated_count"], 1)
        self.assertEqual(self.confirm(no_column).status_code, 201)
        self.assertEqual(self.preview(rows).data["unchanged_count"], 3)

    def test_company_shared_across_lines_and_stale_preview_cannot_change_a_different_target(self):
        rows = [
            {"Document Name": "A\nB", "Document No": "TBD\nD2", "Company": "One"},
            {"Document Name": "C\nD", "Document No": "D3\nD4", "Company": "One\nTwo"},
        ]
        preview = self.preview(rows)
        self.assertEqual(preview.data["created_count"], 2)
        self.assertEqual(preview.data["rejected_count"], 2)
        self.assertTrue(all("company" in item["fields"] for item in preview.data["invalid_documents"]))
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertCountEqual(ComplianceDocument.objects.values_list("company", "document_no"), [
            ("One", None), ("One", "D2"),
        ])
        preview = self.preview(rows[:1])
        target = ComplianceDocument.objects.get(document_no="D2")
        target.company = "Two"
        target.save(update_fields=["company"])
        self.assertEqual(self.confirm(preview).status_code, 409)
        self.assertEqual(ComplianceDocument.objects.get(company_key="two").pk, target.pk)

    def test_matching_is_independent_of_source_and_candidate_order(self):
        cover = CoverPage.objects.create(project=self.project, number="Shared")
        draft, numbered = [
            ComplianceDocument.objects.create(
                project=self.project, cover_page=cover, document_name="Same", document_no=number,
            ) for number in (None, "N1")
        ]
        cases = (
            (
                [{"id": str(draft.pk), "document_name": "Alias"},
                 {"document_no": "N2", "document_name": "Alias"}, {"document_name": "Alias"}],
                {(draft.pk, (1, 2, 3), False)},
            ),
            (
                [{"id": str(draft.pk), "document_no": "N2"}, {"document_name": "Same"},
                 {"document_no": "n1"}],
                {(draft.pk, (1,), False), (None, (2,), True), (numbered.pk, (3,), False)},
            ),
            (
                [{"id": str(draft.pk), "document_no": "N1"}, {"document_no": "n1"},
                 {"id": str(numbered.pk)}],
                {(None, (1, 2), True), (numbered.pk, (3,), True)},
            ),
        )
        for rows, expected in cases:
            for docs in permutations((draft, numbered)):
                for order in permutations(range(len(rows))):
                    with self.subTest(rows=rows, order=order, first=docs[0].pk):
                        parts = [Fragment(i + 1, 1, rows[i], None) for i in order]
                        actual = {
                            (target.pk if target else None, tuple(sorted(p.row for p in group)),
                             any(p.problem for p in group))
                            for group, target in document_groups(parts, docs)
                        }
                        self.assertEqual(actual, expected)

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

    def test_database_rejects_duplicate_number_or_unnumbered_name_across_covers(self):
        first = CoverPage.objects.create(project=self.project, number="")
        second = CoverPage.objects.create(project=self.project, number="")
        ComplianceDocument.objects.create(project=self.project, cover_page=first, document_name="Straße", document_no=" A ")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ComplianceDocument.objects.create(project=self.project, cover_page=second, document_name="Other", document_no="a")
        ComplianceDocument.objects.create(project=self.project, cover_page=second, document_name="STRASSE", document_no="b")
        ComplianceDocument.objects.create(project=self.project, cover_page=first, document_name="Straße")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ComplianceDocument.objects.create(project=self.project, cover_page=second, document_name=" STRASSE ", document_no="   ")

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

    def test_numbers_are_project_unique_independent_of_name_and_cover(self):
        self.assertEqual(self.create(document_no="TD-SHARED").status_code, 201)
        self.assertEqual(self.create(name="Other", document_no=" td-shared ").status_code, 400)
        self.assertEqual(self.create(cover="CP-2", document_no="TD-SHARED").status_code, 400)
        self.assertEqual(self.create(document_no="TD-OTHER").status_code, 201)
        self.assertEqual(self.create().status_code, 201)
        self.assertEqual(self.create(name=" DOCUMENT ", cover="CP-2").status_code, 400)
        other = Project.objects.get(slug="aesa")
        ProjectRoleAssignment.objects.create(project=other, user=self.user, domain="compliance", role="editor")
        response = self.client.post("/api/projects/aesa/compliance-documents/", {
            "document_name": "Document", "document_no": "TD-SHARED", "cover_page": {"number": "CP-1"},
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

    def test_patch_rejects_number_conflicts_and_can_clear_to_an_unused_name(self):
        numbered = self.create(name="Shared", document_no="N-1").data
        second = self.create(name="Shared", document_no="N-2").data
        self.create(name="Shared")
        url = self.base + second["id"] + "/"
        for number in (numbered["document_no"].lower(), "", None):
            rejected = self.client.patch(url, {"version": 1, "document_no": number}, format="json")
            self.assertEqual(rejected.status_code, 400, rejected.data)
        accepted = self.client.patch(url, {"version": 1, "document_no": None, "document_name": "New name"}, format="json")
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertEqual(accepted.data["version"], 2)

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

    def test_import_renames_by_number_and_creates_a_distinct_document_for_a_new_number(self):
        original = self.create(name="Existing", document_no="TD-SHARED").data
        preview = self.preview([
            {"Document Name": "New", "Cover Page Number": "CP-1", "Technical Document No": "TD-SHARED"},
            {"Document Name": "Existing", "Cover Page Number": "CP-1", "Technical Document No": "TD-UPDATED"},
        ])
        self.assertEqual(preview.data["created_count"], 1, preview.data)
        self.assertEqual(preview.data["updated_count"], 1, preview.data)
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertEqual(ComplianceDocument.objects.count(), 2)
        renamed = ComplianceDocument.objects.get(pk=original["id"])
        self.assertEqual((renamed.document_name, renamed.document_no, renamed.version), ("New", "TD-SHARED", 2))
        self.assertEqual(ComplianceDocument.objects.get(document_name="Existing").document_no, "TD-UPDATED")

    def test_two_unnumbered_uuid_renames_cannot_claim_one_name_in_the_same_import(self):
        first = self.create(name="First").data
        second = self.create(name="Second").data
        rows = [
            {"Document Name": "Free name", "Record ID": first["id"]},
            {"Document Name": " FREE NAME ", "Record ID": second["id"]},
            {"Document Name": "Independent"},
        ]
        preview = self.preview(rows)
        self.assertEqual(preview.data["updated_count"], 0, preview.data)
        self.assertEqual(preview.data["rejected_count"], 2)
        self.assertEqual(self.confirm(preview).status_code, 201)
        self.assertCountEqual(ComplianceDocument.objects.values_list("document_name", flat=True),
                              ["First", "Second", "Independent"])

    def test_sparse_fragment_stays_ambiguous_when_its_draft_becomes_numbered(self):
        first = self.create(name="Shared", document_no="D1", notes="Existing").data
        draft = self.create(name="Shared", notes="Draft").data
        rows = [
            {"Document Name": "Shared", "Document No": "D2"},
            {"Document Name": "Shared", "Notes": "Unattributed text"},
        ]
        for expected_updates in (1, 0):
            preview = self.preview(rows)
            self.assertEqual(preview.data["updated_count"], expected_updates, preview.data)
            self.assertEqual(preview.data["rejected_count"], 1, preview.data)
            self.assertEqual(preview.data["invalid_documents"][0]["code"], "IMPORT_IDENTITY_CONFLICT")
            self.assertEqual(self.confirm(preview).status_code, 201)
        promoted = ComplianceDocument.objects.get(pk=draft["id"])
        self.assertEqual((promoted.document_no, promoted.notes), ("D2", "Draft"))
        self.assertEqual(ComplianceDocument.objects.get(pk=first["id"]).notes, "Existing")

    def test_ambiguous_old_name_cannot_be_redirected_by_renaming_a_candidate(self):
        first = self.create(name="Shared", document_no="N1", notes="First").data
        second = self.create(name="Shared", document_no="N2", notes="Second").data
        rows = [
            {"Document Name": "Shared", "Notes": "Unknown recipient"},
            {"Document Name": "Renamed", "Document No": "N2"},
            {"Document Name": "Independent", "Document No": "N3"},
        ]
        for order in (rows, list(reversed(rows))):
            preview = self.preview(order)
            self.assertEqual(preview.data["updated_count"], 0, preview.data)
            self.assertEqual(preview.data["rejected_count"], 2, preview.data)
            self.assertEqual(self.confirm(preview).status_code, 201)
        for original in (first, second):
            persisted = ComplianceDocument.objects.get(pk=original["id"])
            self.assertEqual((persisted.document_name, persisted.notes, persisted.version),
                             ("Shared", original["notes"], 1))

    def test_one_draft_cannot_take_another_drafts_name_while_it_is_being_promoted(self):
        original = self.create(name="Shared").data
        other = self.create(name="Other").data
        rows = [
            {"Document Name": "Shared", "Document No": "D1"},
            {"Document Name": "Shared", "Record ID": other["id"]},
            {"Document Name": "Shared", "Notes": "Original draft's note"},
            {"Document Name": "Independent"},
        ]
        for order in (rows, list(reversed(rows))):
            preview = self.preview(order)
            self.assertEqual((preview.data["updated_count"], preview.data["rejected_count"]), (0, 3), preview.data)
            self.assertEqual(self.confirm(preview).status_code, 201)
        for before in (original, other):
            document = ComplianceDocument.objects.get(pk=before["id"])
            self.assertEqual((document.document_name, document.document_no, document.notes, document.version),
                             (before["document_name"], None, None, 1))

    def test_unresolved_uuid_cannot_promote_a_namesake_or_change_replay(self):
        renamed = self.create(name="Before").data
        rows = [
            {"Document Name": "After", "Record ID": renamed["id"]},
            {"Document Name": "After", "Record ID": str(uuid4()), "Document No": "BAD"},
        ]
        # An unknown UUID and another project's UUID must be indistinguishable.
        # Neither can authorize a partial import, regardless of row order.
        for batch in (rows, list(reversed(rows))):
            preview = self.preview(batch)
            self.assertEqual(preview.status_code, 400, preview.data)
            self.assertNotIn("confirmation_token", preview.data)
            document = ComplianceDocument.objects.get()
            self.assertEqual((document.document_name, document.document_no, document.version), ("Before", None, 1))

        rejected = self.preview(rows[1:])
        self.assertEqual(rejected.data["rejected_count"], 1, rejected.data)
        for expected in ("updated_count", "unchanged_count"):
            preview = self.preview(rows[:1])
            self.assertEqual(preview.data[expected], 1, preview.data)
            self.assertEqual(preview.data["rejected_count"], 0)
            self.assertEqual(self.confirm(preview).status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual((document.document_name, document.document_no, document.version), ("After", None, 2))

    def test_uuid_renames_a_draft_and_its_numbered_fragment_promotes_the_same_document(self):
        draft = self.create(name="Old name").data
        rows = [
            {"Document Name": "New name", "Record ID": draft["id"], "Notes": "Draft note"},
            {"Document Name": "New name", "Document No": "Assigned", "Document Issue": "A"},
        ]
        for order, expected in ((rows, "updated_count"), (list(reversed(rows)), "unchanged_count")):
            preview = self.preview(order)
            self.assertEqual((preview.data[expected], preview.data["created_count"], preview.data["rejected_count"]),
                             (1, 0, 0), preview.data)
            self.assertEqual(self.confirm(preview).status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(str(document.pk), draft["id"])
        self.assertEqual((document.document_no, document.document_issue, document.notes), ("Assigned", "A", "Draft note"))
