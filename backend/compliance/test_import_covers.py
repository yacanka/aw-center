"""Shared-cover review, provenance and concurrency evidence across import groups."""

from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook
from rest_framework.test import APIClient

from orgs.models import Project
from .models import ComplianceDocument, CoverPage, ImportAudit, ReviewTask


class ImportCoverTests(TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.user = get_user_model().objects.create_superuser("a10001")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.url = "/api/projects/hys/compliance-documents/imports/"
        self.cover = CoverPage.objects.create(project=self.project, number="Cover", issue="A")
        self.docs = [
            ComplianceDocument.objects.create(
                project=self.project, cover_page=self.cover, document_name=name, document_no=name,
            ) for name in ("First", "Second", "Rejected", "Absent")
        ]

    def review(self, document):
        return ReviewTask.objects.create(
            document=document, kind=ReviewTask.Kind.REVIEW, assignee=self.user,
            assignee_username=self.user.username, requested_by=self.user,
            requested_by_username=self.user.username, request_note="Review prior issue.",
            source_version=document.version,
        )

    def workbook(self, rows, header=None):
        book = Workbook()
        sheet = book.active
        sheet.append(header or ["Document Name", "Technical Document No", "Cover Page Number", "Cover Page Issue", "MoC"])
        for row in rows:
            sheet.append(row)
        result = BytesIO()
        book.save(result)
        book.close()
        return result.getvalue()

    def post(self, content, token=None):
        data = {"file": SimpleUploadedFile(
            "groups.xlsx", content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )}
        if token:
            data["confirmation_token"] = token
        return self.client.post(self.url + ("confirm/" if token else "preview/"), data, format="multipart")

    def test_revision_updates_once_and_discloses_rejected_and_absent_siblings(self):
        review = self.review(self.docs[2])
        content = self.workbook([
            ("First", "First", "Cover", None),
            ("Second", "Second", "COVER", "Rev 2"),
            ("Rejected", "Rejected", "Cover", "Rev 3", "invalid"),
        ])
        preview = self.post(content)
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["rejected_count"], 1)
        impacts = [item for item in preview.data["warnings"] if item["code"] == "IMPORT_SHARED_COVER_IMPACT"]
        self.assertEqual({item["row"] for item in impacts}, {3})
        by_name = {item["fields"]["document_name"]: item["fields"] for item in impacts}
        self.assertEqual(by_name.keys(), {"Second", "Rejected", "Absent"})
        self.assertEqual(by_name["Rejected"]["pending_reviews"], [str(review.pk)])
        self.assertEqual(by_name["Rejected"]["document_id"], str(self.docs[2].pk))
        self.assertEqual(by_name["Rejected"]["version_after_cover_change"], 2)
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(confirmed.data["status"], "partial")
        self.assertEqual(ImportAudit.objects.get().warning_summary, confirmed.json()["warnings"])
        self.cover.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual((self.cover.issue, self.cover.version), ("2", 2))
        self.assertEqual(review.status, ReviewTask.Status.SUPERSEDED)
        self.assertEqual(set(ComplianceDocument.objects.values_list("version", flat=True)), {2})

    def test_new_sibling_review_invalidates_confirmation_before_writes(self):
        content = self.workbook([("First", "First", "Cover", "B")])
        preview = self.post(content)
        self.assertEqual(preview.status_code, 200, preview.data)
        review = self.review(self.docs[-1])
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 409, confirmed.data)
        self.cover.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual(self.cover.issue, "A")
        self.assertEqual(review.status, ReviewTask.Status.PENDING)

    def test_changed_absent_sibling_version_invalidates_confirmation(self):
        content = self.workbook([("First", "First", "Cover", "B")])
        preview = self.post(content)
        self.assertEqual(preview.status_code, 200, preview.data)
        changed = self.client.patch(f"/api/projects/hys/compliance-documents/{self.docs[-1].pk}/", {
            "version": 1, "notes": "Changed after preview",
        }, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 409, confirmed.data)
        self.cover.refresh_from_db()
        self.assertEqual(self.cover.issue, "A")

    def test_conflicting_new_cover_spellings_reject_all_dependent_groups(self):
        content = self.workbook([
            ("New One", "1", "Other", "Rev 1"),
            ("New Two", "2", "OTHER", "Rev 2"),
            ("New Three", "3", "other", None),
        ])
        preview = self.post(content)
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["rejected_count"], 3)
        first, second, third = preview.data["invalid_documents"]
        self.assertEqual({item["code"] for item in (first, second, third)}, {"IMPORT_CONFLICTING_COVER_PAGE_ISSUE"})
        self.assertEqual(first["fields"]["conflicting_issues"], ["1", "2"])
        self.assertEqual(first["fields"]["conflicting_cover_rows"], [2, 3, 4])
        self.assertEqual(second["fields"]["cover_page_issue"], "2")
        self.assertEqual(third["fields"]["conflict_report_at"], {"row": 2, "line": 1})

    def test_exact_legacy_cover_variant_receives_revision_and_current_cover_keeps_its_reviews(self):
        other = CoverPage.objects.create(project=self.project, number="COVER", issue="Z")
        review = self.review(self.docs[1])
        content = self.workbook([("First", "First", "COVER", "B")])
        preview = self.post(content)
        self.assertEqual(preview.data["rejected_count"], 0)
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.docs[0].refresh_from_db()
        self.cover.refresh_from_db()
        other.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual(self.docs[0].cover_page_id, other.pk)
        self.assertEqual((self.cover.issue, other.issue), ("A", "B"))
        self.assertEqual(review.status, ReviewTask.Status.PENDING)

    def test_ambiguous_legacy_variants_require_exact_spelling_even_on_current_member(self):
        CoverPage.objects.create(project=self.project, number="COVER", issue="Z")
        content = self.workbook([("First", "First", "cover", "B")])
        preview = self.post(content)
        self.assertEqual(preview.data["invalid_documents"][0]["code"], "IMPORT_COVER_CONFLICT")

    def test_group_cannot_choose_two_different_exact_legacy_covers(self):
        CoverPage.objects.create(project=self.project, number="COVER", issue="Z")
        content = self.workbook([("New", "N1", "COVER", "B"), ("New", "N1", "Cover", "B")])
        preview = self.post(content)
        self.assertEqual(preview.data["invalid_documents"][0]["code"], "IMPORT_COVER_CONFLICT")

    def test_detaching_number_preserves_omitted_issue_on_an_independent_blank_cover(self):
        content = self.workbook([("First", "First", None)],
                                header=["Document Name", "Technical Document No", "Cover Page Number"])
        preview = self.post(content)
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.docs[0].refresh_from_db()
        self.cover.refresh_from_db()
        self.assertEqual((self.docs[0].cover_page.number, self.docs[0].cover_page.issue), ("", "A"))
        self.assertEqual((self.cover.number, self.cover.issue, self.cover.version), ("Cover", "A", 1))
        self.assertEqual(self.post(content).data["unchanged_count"], 1)

    def test_replaced_destination_with_unmapped_issue_invalidates_confirmation(self):
        original = CoverPage.objects.create(project=self.project, number="Archived reference", issue="A")
        content = self.workbook([("New", "N1", original.number)],
                                header=["Document Name", "Technical Document No", "Cover Page Number"])
        preview = self.post(content)
        original.delete()
        CoverPage.objects.create(project=self.project, number="Archived reference", issue="B")
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 409, confirmed.data)
        self.assertFalse(ComplianceDocument.objects.filter(document_no="N1").exists())

    def test_numbering_one_member_of_legacy_shared_blank_cover_keeps_its_unmapped_issue(self):
        blank = CoverPage.objects.create(project=self.project, number="", issue="Draft")
        for name in ("Draft one", "Draft two"):
            ComplianceDocument.objects.create(project=self.project, cover_page=blank, document_name=name, document_no=name)
        content = self.workbook([("Draft one", "Draft one", "New number")],
                                header=["Document Name", "Technical Document No", "Cover Page Number"])
        preview = self.post(content)
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(CoverPage.objects.get(number="New number").issue, "Draft")
        blank.refresh_from_db()
        self.assertEqual((blank.number, blank.issue, blank.version), ("", "Draft", 1))

    def test_new_legacy_blank_cover_member_invalidates_planned_number_allocation(self):
        blank = CoverPage.objects.create(project=self.project, number="", issue="Draft")
        doc = ComplianceDocument.objects.create(project=self.project, cover_page=blank,
                                                document_name="Draft", document_no="D1")
        content = self.workbook([("Draft", "D1", "New number")],
                                header=["Document Name", "Technical Document No", "Cover Page Number"])
        preview = self.post(content)
        ComplianceDocument.objects.create(project=self.project, cover_page=blank, document_name="Joined")
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 409, confirmed.data)
        doc.refresh_from_db()
        self.assertEqual((doc.cover_page_id, doc.cover_page.number), (blank.pk, ""))

    def test_existing_destination_keeps_own_issue_when_issue_is_unmapped(self):
        destination = CoverPage.objects.create(project=self.project, number="Other", issue="Z")
        content = self.workbook([("First", "First", destination.number)],
                                header=["Document Name", "Technical Document No", "Cover Page Number"])
        preview = self.post(content)
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.docs[0].refresh_from_db()
        self.cover.refresh_from_db()
        self.assertEqual((self.docs[0].cover_page_id, self.docs[0].cover_page.issue), (destination.pk, "Z"))
        self.assertEqual((self.cover.issue, self.cover.version), ("A", 1))

    def test_blank_number_with_explicit_issue_sets_only_detached_cover(self):
        content = self.workbook([("First", "First", None, "B"), ("Second", "Second", None, None)])
        preview = self.post(content)
        confirmed = self.post(content, preview.data["confirmation_token"])
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        for doc, issue in zip(self.docs[:2], ("B", None)):
            doc.refresh_from_db()
            self.assertEqual((doc.cover_page.number, doc.cover_page.issue), ("", issue))
        self.assertNotEqual(self.docs[0].cover_page_id, self.docs[1].cover_page_id)
        self.cover.refresh_from_db()
        self.assertEqual((self.cover.issue, self.cover.version), ("A", 1))
