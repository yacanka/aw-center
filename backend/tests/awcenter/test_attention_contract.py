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
from compliance.models import ComplianceDocument, CoverPage, DocumentFollow, RevisionCheck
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
        self.role.save(permissions=["read", "integrate"])
        grant_project_role(self.user, self.audit.project, "jira", "viewer")
        self.doc = self.document(self.audit.project, 1)
        self.follow = DocumentFollow.objects.create(id=UUID(int=2), document=self.doc, user=self.user)
        RevisionCheck.objects.create(
            follow=self.follow, target="document", provider="docproof", number=self.doc.document_no,
            registered_issue="A", published_issue="REV.2", checked_at=FROZEN,
        )
        self.job = create_failed_job(self.user, "Sample failed job")
        self.source = create_job(self.user, "Sample minutes", JobStatus.SUCCEEDED, kind="jira.read_meeting_minutes")
        self.draft = create_jira_draft(self.user, self.source, "approved")
        self.invitation = create_expiring_invitation(self.user)

    def document(self, project, number):
        cover = CoverPage.objects.create(project=project, number=f"COVER-{number}")
        return ComplianceDocument.objects.create(
            project=project, cover_page=cover, document_name=f"Document {number}", document_no=f"DOC-{number}",
            document_issue="A", target_date=FROZEN.date() - timedelta(days=1),
        )

    def test_browser_contract_and_decision_actions_on_every_returned_kind(self):
        response = self.client.get("/api/attention/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload["items"]), 6)
        self.assertNotIn("first_task", payload)
        examples = json.dumps(payload)
        # Normalize generated row identities to stable synthetic UUIDs in IDs and deep links.
        self.assertEqual(self.follow.pk, UUID(int=2))
        examples = examples.replace(str(self.doc.pk), str(UUID(int=1)))
        for index, obj in enumerate((self.job, self.source, self.draft, self.audit, self.invitation), start=6):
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
        self.assertEqual(ActionCenterDecision.objects.filter(user=self.user).count(), 6)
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

    def test_revoking_integration_hides_revision_but_preserves_due_alert(self):
        self.role.save(permissions=["read"])
        items = self.client.get("/api/attention/").json()["items"]
        kinds = {item["kind"] for item in items}
        self.assertIn("compliance_overdue", kinds)
        self.assertNotIn("compliance_revision", kinds)

    def test_revoked_project_rows_do_not_hide_authorized_follows(self):
        revoked = Project.objects.get(slug="aesa")
        role = grant_project_role(self.user, revoked, "compliance", "viewer")
        for i in range(6):
            DocumentFollow.objects.create(user=self.user, document=self.document(revoked, 10 + i))
        role.delete()
        payload = self.client.get("/api/attention/").json()
        items = {row["kind"]: row["id"] for row in payload["items"]}
        self.assertTrue({"compliance_overdue", "compliance_revision"} <= items.keys())
        self.assertNotIn("/compdocs/aesa", json.dumps(payload))
        self.role.delete()
        denied = self.client.get("/api/attention/").json()
        self.assertFalse(any(row["kind"].startswith("compliance_") for row in denied["items"]))
        result = self.client.post("/api/attention/decisions/", {
            "item_id": items["compliance_revision"], "action": "dismiss",
        }, format="json")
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
