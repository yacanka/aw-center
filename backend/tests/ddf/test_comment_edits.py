"""Document edits and AI classifications have different write boundaries."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from rest_framework.exceptions import APIException
from rest_framework.test import APIClient

from ddf.models import DDF
from ddf.serializers import DDFSerializer


class DdfCommentEditTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("ddf-editor")
        self.owner.user_permissions.add(*Permission.objects.filter(
            codename__in=["view_ddf", "change_ddf", "add_ddf"],
        ))
        self.client = APIClient()
        self.client.force_authenticate(self.owner)
        self.document = DDF.objects.create(
            created_by=self.owner,
            project="Project",
            doc_name="Document",
            doc_no="DOC-1",
            doc_issue="A",
            date="2026-06-17",
            commentor="Reviewer",
            comments=[["1", "Section", "First", "", "Open", "Ref"], ["2", "", "Second"]],
            comment_types=["Bilgi Görüşü", "Teknik Görüş"],
        )
        self.url = f"/api/tools/ddf/{self.document.pk}/"

    @patch("ddf.views.request_assessment", return_value="Teknik Görüş, Editöryel Görüş")
    def test_full_form_open_before_assessment_cannot_restore_older_types(self, _assessment):
        form = self.client.get(self.url).json()
        result = self.client.post("/api/tools/ddf/assessment/", form, format="json")
        self.assertEqual(result.status_code, 200)
        response = self.client.put(self.url, {**form, "doc_name": "Updated"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.document.refresh_from_db()
        self.assertEqual(self.document.doc_name, "Updated")
        self.assertEqual(self.document.comments, form["comments"])
        self.assertEqual(self.document.comment_types, ["Teknik Görüş", "Editöryel Görüş"])
        self.assertEqual(response.data["comment_types"], self.document.comment_types)

    def test_only_assessment_can_assign_types(self):
        form = self.client.get(self.url).json()
        created = self.client.post("/api/tools/ddf/", form, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["comment_types"], [])
        response = self.client.patch(self.url, {"comment_types": []}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["comment_types"], self.document.comment_types)

    def test_edit_reorder_and_removal_each_invalidate_the_entire_assessment(self):
        original = self.document.comments
        for comments in (
            [original[0], ["2", "", "Rewritten"]],
            list(reversed(original)),
            original[1:],
            [],
        ):
            with self.subTest(count=len(comments)):
                self.document.save(update_fields=["comments", "comment_types"])
                response = self.client.patch(self.url, {"comments": comments}, format="json")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["comments"], comments)
                self.assertEqual(response.data["comment_types"], [])

    def test_late_edit_conflicts_without_changing_metadata_or_newer_comments(self):
        form = self.client.get(self.url).json()
        first = self.client.patch(self.url, {
            "comments": form["comments"][1:],
            "comments_revision": form["comments_revision"],
        }, format="json")
        self.assertEqual(first.status_code, 200)
        self.assertNotEqual(first.data["comments_revision"], form["comments_revision"])
        stale = self.client.put(self.url, {**form, "doc_name": "Stale"}, format="json")
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.data["code"], "DDF_COMMENTS_CONFLICT")
        self.assertNotIn("Second", str(stale.data))
        self.document.refresh_from_db()
        self.assertEqual(self.document.doc_name, "Document")
        self.assertEqual(self.document.comments, first.data["comments"])

    def test_late_serializer_cannot_overwrite_a_concurrent_comment_edit(self):
        delayed = DDFSerializer(self.document, data={"comments": []}, partial=True)
        delayed.is_valid(raise_exception=True)
        changed = [["1", "", "Changed"]]
        DDF.objects.filter(pk=self.document.pk).update(comments=changed, comment_types=[])
        with self.assertRaises(APIException) as conflict:
            delayed.save()
        self.assertEqual(conflict.exception.status_code, 409)
        self.document.refresh_from_db()
        self.assertEqual(self.document.comments, changed)

    @patch("ddf.views.request_assessment")
    def test_invalid_comment_shapes_cannot_be_written_or_sent_for_assessment(self, assessment):
        for malformed in (["text"], [["1", "short"]], [{"2": "object"}], [["1", "", {}]]):
            with self.subTest(comments=malformed):
                response = self.client.patch(self.url, {"comments": malformed}, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("comments", response.data["errors"])
                DDF.objects.filter(pk=self.document.pk).update(comments=malformed)
                checked = self.client.post("/api/tools/ddf/assessment/", {
                    "id": self.document.pk, "comments": malformed,
                }, format="json")
                self.assertEqual(checked.status_code, 400)
        assessment.assert_not_called()

    @patch("ddf.views.request_assessment")
    def test_empty_assessment_is_rejected_before_contacting_the_provider(self, assessment):
        for comments in ([], [["1", "", "  "]]):
            DDF.objects.filter(pk=self.document.pk).update(comments=comments)
            response = self.client.post("/api/tools/ddf/assessment/", {
                "id": self.document.pk, "comments": comments,
            }, format="json")
            self.assertEqual(response.status_code, 400)
        assessment.assert_not_called()

    @patch("ddf.views.request_assessment")
    def test_invalid_assessment_identity_never_reaches_the_provider(self, assessment):
        for payload in ([], {"id": "abc"}, {"id": []}, {"id": 2**65}):
            with self.subTest(payload=payload):
                response = self.client.post("/api/tools/ddf/assessment/", payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "VALIDATION_ERROR")
        assessment.assert_not_called()

    def test_metadata_edits_leave_unrecognized_legacy_comments_untouched(self):
        legacy = [{"date": "2026-08-01", "2": "Legacy", "custom": "Original"}]
        DDF.objects.filter(pk=self.document.pk).update(comments=legacy)
        response = self.client.patch(self.url, {"doc_name": "Updated"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["comments"], legacy)
        form = response.json()
        del form["comments_revision"]
        response = self.client.put(self.url, {**form, "doc_name": "Again"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["comments"], legacy)

    @patch("ddf.views.request_assessment", return_value="Teknik Görüş")
    def test_converted_legacy_row_is_ready_for_assessment(self, upstream):
        legacy = [{"date": "2026-08-01", "0": "1", "2": "Original"}]
        DDF.objects.filter(pk=self.document.pk).update(comments=legacy)
        revision = self.client.get(self.url).json()["comments_revision"]
        comments = [["1", "", "Original", ""]]
        saved = self.client.patch(self.url, {
            "comments": comments, "comments_revision": revision,
        }, format="json")
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.data["comment_types"], [])
        assessed = self.client.post("/api/tools/ddf/assessment/", {
            "id": self.document.pk, "comments": comments,
        }, format="json")
        self.assertEqual(assessed.status_code, 200)
        self.assertEqual(assessed.data, ["[Teknik Görüş] Original"])
        upstream.assert_called_once()
