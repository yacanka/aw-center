"""Browser contract examples are generated from authenticated HTTP responses on disposable data."""
from tests.fixtures.workflow import CatalogTestMixin
import json
from datetime import datetime, timedelta, timezone as tz
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from attention.models import ActionCenterDecision
from compliance.models import ComplianceDocument, CoverPage, NotificationLog, ReviewTask, TrackingProfile
from integrations.teamcenter.exceptions import TeamcenterAuthenticationError, TeamcenterConnectionError
from jobs.models import JobStatus
from orgs.models import Project
from users.dashboard_role import DASHBOARD_USER_GROUP

from tests.awcenter.test_action_center import (
    create_expiring_invitation, create_failed_job, create_jira_draft, create_job, create_partial_audit, grant_project_role,
)

FIXTURE = Path(__file__).resolve().parents[3] / "frontend/tests/fixtures/workflow-contract.json"
FROZEN = datetime(2026, 11, 24, 9, 0, tzinfo=tz.utc)


class AttentionContractTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.enterContext(patch("django.utils.timezone.now", return_value=FROZEN))
        self.user = get_user_model().objects.create_user("sample-operator", is_staff=True)
        self.user.user_permissions.add(Permission.objects.get(codename="add_user"))
        self.client = APIClient()
        self.client.force_login(self.user)
        self.audit = create_partial_audit()
        self.role = grant_project_role(self.user, self.audit.project, "compliance", "viewer")
        grant_project_role(self.user, self.audit.project, "jira", "viewer")
        self.doc = self.document(self.audit.project, 1)
        self.review = self.review_task(self.doc, "review", 1)
        self.approval = self.review_task(self.doc, "approval", 2)
        self.profile = TrackingProfile.objects.create(
            document=self.doc, docproof_status="revision_available", docproof_issue="REV.2", docproof_checked_at=FROZEN,
        )
        self.log = NotificationLog.objects.create(profile=self.profile, event_key="sample", message_id="sample",
                                                 event_type="overdue", status="failed")
        self.job = create_failed_job(self.user, "Sample failed job")
        self.source = create_job(self.user, "Sample minutes", JobStatus.SUCCEEDED, kind="jira.read_meeting_minutes")
        self.draft = create_jira_draft(self.user, self.source, "approved")
        self.invitation = create_expiring_invitation(self.user)

    def document(self, project, number):
        cover = CoverPage.objects.create(project=project, number=f"COVER-{number}")
        return ComplianceDocument.objects.create(project=project, cover_page=cover, owner=self.user,
            document_name=f"Document {number}", document_no=f"DOC-{number}", next_action_due_date=FROZEN.date())

    def review_task(self, doc, kind, days):
        return ReviewTask.objects.create(document=doc, assignee=self.user, kind=kind, source_version=doc.version,
                                         due_date=FROZEN.date() + timedelta(days=days))

    def test_browser_contract_and_decision_actions_on_every_returned_kind(self):
        response = self.client.get("/api/attention/", {"first_task": "true"})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload["items"]), 9)
        self.assertIn("workspace=reviews", payload["first_task"]["path"])
        self.assertNotIn("first_task", self.client.get("/api/attention/").json())
        examples = json.dumps(payload)
        # Normalize generated row identities to stable synthetic UUIDs in IDs and deep links.
        for index, obj in enumerate((self.doc, self.review, self.approval, self.profile, self.log, self.job,
                                     self.source, self.draft, self.audit, self.invitation), start=1):
            if isinstance(obj.pk, UUID):
                examples = examples.replace(str(obj.pk), str(UUID(int=index)))
        examples = examples.replace(f"invitation:{self.invitation.pk}", "invitation:10")
        normalized = json.loads(examples)
        normalized["items"].sort(key=lambda row: row["kind"])
        contract = {"attention": normalized, "integration_errors": self.integration_errors()}
        self.assertEqual(contract, json.loads(FIXTURE.read_text(encoding="utf-8")))
        for item in payload["items"]:
            for action in ("snooze", "dismiss"):
                with self.subTest(kind=item["kind"], action=action):
                    result = self.client.post("/api/attention/decisions/", {"item_id": item["id"], "action": action}, format="json")
                    self.assertEqual(result.status_code, 204, result.data)
        self.assertEqual(ActionCenterDecision.objects.filter(user=self.user).count(), 9)
        self.assertEqual(self.client.get("/api/attention/").json()["items"], [])

    def integration_errors(self):
        rows = []
        for enabled, error, status in [(False, None, 503), (True, TeamcenterAuthenticationError("private"), 502),
                                       (True, TeamcenterConnectionError("private"), 502)]:
            with override_settings(TEAMCENTER_BASE_URL="https://teamcenter.example.test" if enabled else ""), patch(
                "integrations.teamcenter.views.execute_with_client", side_effect=error,
            ):
                response = self.client.post("/api/integrations/teamcenter/document-issue/", {"document_number": "DOC-1"}, format="json", HTTP_X_REQUEST_ID="synthetic-contract")
            self.assertEqual(response.status_code, status)
            payload = response.json()
            self.assertNotIn("private", json.dumps(payload))
            rows.append({"status": status, "error": payload})
        return rows

    def test_revoked_project_rows_do_not_hide_authorized_assignments(self):
        revoked = Project.objects.get(slug="aesa")
        role = grant_project_role(self.user, revoked, "compliance", "viewer")
        for i in range(6):
            doc = self.document(revoked, 10+i)
            doc.next_action_due_date = FROZEN.date() - timedelta(days=2)
            doc.save()
            self.review_task(doc, "review", -2)
        role.delete()
        payload = self.client.get("/api/attention/", {"first_task": "true"}).json()
        self.assertIn("hys", payload["first_task"]["path"])
        self.assertIn(f"compliance-owner:{self.doc.pk}", [row["id"] for row in payload["items"]])
        self.assertIn(f"compliance-review:{self.review.pk}", [row["id"] for row in payload["items"]])
        self.assertNotIn("/compdocs/aesa", json.dumps(payload))
        self.role.delete()
        denied = self.client.get("/api/attention/", {"first_task": "true"}).json()
        self.assertIsNone(denied["first_task"])
        result = self.client.post("/api/attention/decisions/", {"item_id": f"compliance-owner:{self.doc.pk}", "action": "dismiss"}, format="json")
        self.assertEqual(result.status_code, 400)

    def test_dashboard_only_search_uses_live_scope_and_attention_is_restricted(self):
        self.user.groups.add(Group.objects.get_or_create(name=DASHBOARD_USER_GROUP)[0])
        self.assertEqual(self.client.get("/api/attention/").status_code, 403)
        url = "/api/projects/hys/compliance-documents/"
        for search in ("COVER-1", "DOC-1"):
            response = self.client.get(url, {"search": search, "page_size": 6})
            self.assertEqual([row["id"] for row in response.json()["results"]], [str(self.doc.pk)])
        self.role.delete()
        self.assertEqual(self.client.get(url, {"search": "COVER-1"}).status_code, 403)

    def test_owner_first_task_does_not_require_a_due_date(self):
        self.doc.review_tasks.all().delete()
        self.doc.next_action_due_date = None
        self.doc.save()
        first = self.client.get("/api/attention/", {"first_task": "true"}).json()["first_task"]
        self.assertEqual(first["path"], f"/compdocs/hys?document={self.doc.pk}&workspace=ownership")
