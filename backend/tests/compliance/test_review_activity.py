"""Review request and decision are separate chronological audit events."""

from tests.fixtures.workflow import CatalogTestMixin
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment
from compliance.models import ComplianceDocument, CoverPage, ReviewTask


class ReviewActivityTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.requester = get_user_model().objects.create_superuser("a10001")
        self.reviewer = get_user_model().objects.create_superuser("a10002")
        cover = CoverPage.objects.create(project=self.project, number="CP-REVIEW")
        self.document = ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Review document")
        self.task = ReviewTask.objects.create(document=self.document, kind="approval", assignee=self.reviewer,
            assignee_username=self.reviewer.username, requested_by=self.requester,
            requested_by_username=self.requester.username, request_note="Please approve this document.", source_version=1)
        self.requested_at = timezone.now() - timedelta(days=10)
        ReviewTask.objects.filter(pk=self.task.pk).update(created_at=self.requested_at)
        self.client = APIClient()
        self.client.force_authenticate(self.reviewer)
        self.url = f"/api/projects/hys/compliance-documents/{self.document.pk}/"

    def review_activity(self):
        response = self.client.get(self.url + "activity/")
        self.assertEqual(response.status_code, 200)
        return [item for item in response.data["results"] if item["type"] == "review"]

    def test_decision_keeps_request_evidence_and_uses_its_own_timestamp(self):
        decision = self.client.post(self.url + f"reviews/{self.task.pk}/decision/", {
            "status": "approved", "decision_note": "Approved the evidence.",
        }, format="json")
        self.assertEqual(decision.status_code, 200)
        rows = self.review_activity()
        self.assertEqual(len(rows), 2)
        decided, requested = rows
        self.assertEqual(decided["at"], decision.data["decided_at"])
        self.assertEqual(decided["data"]["decision_note"], "Approved the evidence.")
        self.assertEqual(decided["data"]["decided_by_username"], self.reviewer.username)
        self.assertEqual(requested["at"], decision.data["created_at"])
        self.assertEqual(requested["data"]["status"], "pending")
        self.assertEqual(requested["data"]["requested_by_username"], self.requester.username)
        self.assertEqual(requested["data"]["decision_note"], "")
        self.assertEqual(requested["data"]["decided_by_username"], "")

    def test_pending_task_has_only_its_request_event(self):
        rows = self.review_activity()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["status"], "pending")

    def test_recent_decision_on_an_old_task_remains_in_recent_activity(self):
        ReviewTask.objects.bulk_create([
            ReviewTask(document=self.document, kind="review", status="approved",
                assignee=self.reviewer, assignee_username=self.reviewer.username,
                requested_by=self.requester, requested_by_username=self.requester.username,
                request_note="Later request.", source_version=1)
            for _ in range(101)
        ])
        # Windows can assign an identical timestamp to this batch and the decision.
        self.document.review_tasks.exclude(pk=self.task.pk).update(
            created_at=self.requested_at + timedelta(days=1)
        )
        decision = self.client.post(self.url + f"reviews/{self.task.pk}/decision/", {
            "status": "approved", "decision_note": "Recent decision on older evidence.",
        }, format="json")
        self.assertEqual(decision.status_code, 200)
        rows = self.review_activity()
        self.assertTrue(any(row["at"] == decision.data["decided_at"] and
            row["data"]["id"] == str(self.task.pk) for row in rows))

    def test_older_pending_task_is_available_on_a_bounded_second_page(self):
        for _ in range(50):
            ReviewTask.objects.create(document=self.document, kind="review", status="approved",
                assignee=self.reviewer, assignee_username=self.reviewer.username,
                requested_by=self.requester, requested_by_username=self.requester.username,
                request_note="Later review.", source_version=1)
        response = self.client.get(self.url + "reviews/", {"page": 2, "page_size": 50})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 51)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["id"], str(self.task.pk))
        self.assertTrue(response.data["results"][0]["allowed_actions"]["approve"])


    def test_all_tied_review_events_across_pages_are_present_once(self):
        ReviewTask.objects.bulk_create([
            ReviewTask(document=self.document, request_note="Tied", source_version=1)
            for _ in range(135)
        ])
        reviews = self.document.review_tasks.all()
        reviews.update(created_at=self.requested_at)
        ids = []
        for page in range(1, 6):
            result = self.client.get(self.url + "activity/", {"page": page, "page_size": 30})
            self.assertEqual(result.status_code, 200)
            ids.extend(item["data"]["id"] for item in result.data["results"] if item["type"] == "review")
        self.assertEqual(ids, sorted((str(pk) for pk in reviews.values_list("pk", flat=True)), reverse=True))


    def test_cursor_remains_at_the_seen_boundary_after_a_newer_event(self):
        tasks = [ReviewTask(document=self.document, request_note="Tied", source_version=1) for _ in range(11)]
        ReviewTask.objects.bulk_create(tasks)
        reviews = self.document.review_tasks.all()
        reviews.update(created_at=self.requested_at)
        expected = set(str(pk) for pk in reviews.values_list("pk", flat=True))
        page = self.client.get(self.url + "activity/", {"page_size": 3}).data
        late = ReviewTask.objects.create(document=self.document, request_note="Newer arrival", source_version=1)
        seen = []
        while True:
            seen.extend(row["data"]["id"] for row in page["results"] if row["type"] == "review")
            if not page["next_cursor"]:
                break
            page = self.client.get(self.url + "activity/", {"page_size": 3, "cursor": page["next_cursor"]}).data
        self.assertEqual(len(seen), len(expected))
        self.assertEqual(set(seen), expected)
        self.assertNotIn(str(late.pk), seen)

    def test_open_review_permissions_are_resolved_once_per_page(self):
        self.document.review_tasks.all().delete()
        assigned = get_user_model().objects.create_user("assigned")
        viewer = get_user_model().objects.create_user("viewer")
        manager = get_user_model().objects.create_user("manager")
        for user, role in ((assigned, "viewer"), (viewer, "viewer"), (manager, "manager")):
            ProjectRoleAssignment.objects.create(project=self.project, domain="compliance", role=role, user=user)
        ReviewTask.objects.bulk_create([
            ReviewTask(document=self.document, assignee=reviewer, request_note="Open review", source_version=1)
            for reviewer in [assigned, *(get_user_model().objects.create_user(f"peer{i}") for i in range(9))]
        ])
        for user in (assigned, viewer, manager):
            with self.subTest(user=user):
                self.client.force_authenticate(user)
                counts = []
                for size in (1, 10):
                    with CaptureQueriesContext(connection) as queries:
                        response = self.client.get(self.url + "reviews/", {"page_size": size})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(len(response.data["results"]), size)
                    counts.append(len(queries))
                    for item in response.data["results"]:
                        self.assertEqual(item["allowed_actions"], {
                            "approve": user == manager or item["assignee"] == user.pk,
                            "request_changes": user == manager or item["assignee"] == user.pk,
                            "cancel": user == manager,
                        })
                self.assertEqual(*counts)
