"""Mail attachment previews and editable ECR reviews."""

from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from automations.ecr_publication_executor import execute_ecr_jira_publication
from automations.models import EcrWorkflow
from integrations.jira.sessions import clear_jira_session
from integrations.jira.workflow_models import JiraTrackedIssue
from jobs.models import Job
from orgs.models import Project, ProjectRoleAssignment
from tests.automations.test_ecr_workflow import (
    TEST_FERNET_KEY,
    active_job,
    connect_session,
    ecr_upload,
    grant_publisher,
    ready_connector,
)
from tests.fixtures.jira_access import grant_jira
from tests.fixtures.workflow import CatalogTestMixin
from tests.jobs.base import JobTestCase

BASE = "/api/workflows/ecr/"


@override_settings(
    JIRA_DEFAULT_PROJECT_KEY="DEMO",
    JIRA_URL="https://jira.example.test",
    INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=TEST_FERNET_KEY,
)
class EcrMailReviewTests(CatalogTestMixin, JobTestCase):
    def setUp(self):
        super().setUp()
        self.project = Project.objects.get(slug="hys")
        self.assignment = grant_publisher(self.user, self.project)

    def preview(self, **fields):
        return self.client.post(
            BASE + "preview/", {"file": ecr_upload(), **fields}, format="multipart"
        )

    def create(self):
        response = self.client.post(
            BASE, {"file": ecr_upload(), "project_slugs": [self.project.slug]},
            format="multipart", HTTP_IDEMPOTENCY_KEY="new-mail-review",
        )
        self.assertEqual(response.status_code, 201)
        return response.data

    def test_preview_matches_creation_without_storing_a_workflow_or_file(self):
        self.assignment.role = ProjectRoleAssignment.Role.OPERATOR
        self.assignment.save()
        response = self.preview()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(EcrWorkflow.objects.exists())
        self.assertFalse(any(self.media_directory.rglob("*.pdf")))
        self.assertEqual(response.data, {"snapshot": self.create()["snapshot"], "project_key": "DEMO"})

    @patch("automations.ecr_services.parse_ecr_pdf")
    def test_preview_checks_role_and_enabled_project_before_parsing(self, parse):
        self.client.force_authenticate(None)
        self.assertEqual(self.preview().status_code, 403)
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.preview().status_code, 403)
        self.client.force_authenticate(self.user)
        self.assignment.role = ProjectRoleAssignment.Role.VIEWER
        self.assignment.save()
        self.assertEqual(self.preview().status_code, 403)
        self.assignment.role = ProjectRoleAssignment.Role.PUBLISHER
        self.assignment.save()
        self.project.enabled = False
        self.project.save()
        self.assertEqual(self.preview().status_code, 403)
        parse.assert_not_called()

    def test_preview_reuses_upload_and_parser_boundaries(self):
        with override_settings(ECR_MAX_PDF_BYTES=100):
            self.assertEqual(self.preview().data["code"], "UPLOAD_TOO_LARGE")
        self.assertEqual(self.preview(JSESSIONID="invalid").data["code"], "JIRA_SESSION_CANONICAL_REQUIRED")
        invalid = SimpleUploadedFile("invalid.pdf", b"%PDF-1.4\ninvalid", content_type="application/pdf")
        self.assertEqual(self.preview(file=invalid).data["code"], "ECR_PDF_INVALID")
        self.assertFalse(EcrWorkflow.objects.exists())

    @patch("automations.ecr_views.jira_connector_for")
    def test_both_review_endpoints_reject_invalid_corrections_before_jira(self, connector):
        created = self.create()
        for correction in (
            [], {"summary": "unknown"}, {"title": " "}, {"ecr_number": ""},
            {"ata": 1}, {"project": ["invalid"]}, {"title": "x" * 256}, {"ata": "a" * 5001},
            {key: "x" * 5000 for key in ("ata", "subata", "project", "initiator", "effectivity", "originator")},
        ):
            for action in ("preflight", "approve"):
                with self.subTest(action=action, keys=list(correction)):
                    response = self.client.post(
                        f"{BASE}{created['id']}/{action}/",
                        {"version": created["version"], "project_key": "DEMO", "corrections": correction},
                        format="json",
                    )
                    self.assertEqual(response.status_code, 400)
        connector.assert_not_called()
        self.assertEqual(EcrWorkflow.objects.get().status, "review")

    def test_corrections_are_frozen_separately_from_source_and_used_by_publisher(self):
        grant_jira(self.user, "watcher")
        created = self.create()
        url = f"{BASE}{created['id']}/"
        changes = {"title": "Revised title", "ecr_number": "ECD-43", "effectivity": "1-12, 80 (4AV)"}
        payload = {"version": created["version"], "project_key": "CHN", "corrections": changes}
        connector = ready_connector(subtask_count=0)
        connector.get_create_fields.return_value.append({
            "id": "customfield_34115", "schema": {"type": "array", "items": "option"},
            "allowedValues": [{"id": "41", "value": "4AV 1-12"}, {"id": "42", "value": "4AV-80"}],
        })
        with patch("automations.ecr_views.jira_connector_for", return_value=connector):
            preview = self.client.post(url + "preflight/", payload, format="json")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["effectivity_suggestion"]["values"], ["41", "42"])
        self.assertNotIn("corrections", self.client.get(url).data["approval"])
        approval = self.client.post(url + "approve/", payload, format="json")
        self.assertEqual(approval.status_code, 200)
        self.assertEqual(approval.data["approval"]["corrections"], changes)
        self.assertEqual(approval.data["snapshot"], created["snapshot"])
        self.assertEqual(self.client.post(url + "approve/", payload, format="json").status_code, 409)
        connect_session(self.user)
        self.addCleanup(clear_jira_session, self.user)
        queued = self.client.post(
            url + "publish/", {"version": approval.data["version"]}, format="json",
            HTTP_IDEMPOTENCY_KEY="mail-review-publish",
        )
        self.assertEqual(queued.status_code, 201)
        job = Job.objects.get(pk=queued.data["publication"]["job_id"])
        with active_job(job), patch(
            "automations.ecr_publication_executor.jira_connector_for", return_value=connector,
        ):
            result = execute_ecr_jira_publication(job)
        result.path.unlink(missing_ok=True)
        fields = connector.create_issue.call_args.args[0]
        self.assertEqual(fields["summary"], changes["title"])
        self.assertIn("ECR number: ECD-43", fields["description"])
        self.assertEqual(JiraTrackedIssue.objects.get(owner=self.user).title, changes["title"])
        published = self.client.get(url).data
        self.assertEqual(published["approval"]["corrections"], changes)
        self.assertEqual(published["snapshot"], created["snapshot"])
