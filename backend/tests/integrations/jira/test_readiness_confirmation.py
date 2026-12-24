"""API tests for audited DCC readiness acknowledgement."""

from unittest.mock import patch

from jobs.models import Job, JobStatus
from tests.fixtures.jira_access import grant_jira
from tests.jobs.base import JobTestCase
from tests.jobs.test_dcc_jobs import snapshot_contract
from orgs.models import Project, ProjectRoleAssignment
from tests.fixtures.workflow import CatalogTestMixin

PREVIEW_URL = "/api/integrations/jira/jobs/create-document/preview/"
WARNING_CODE = "DCC_PANEL_COVERAGE"


class DccReadinessConfirmationTests(CatalogTestMixin, JobTestCase):
    """Verify warning acknowledgement is required and audited atomically."""

    def setUp(self):
        super().setUp()
        grant_jira(self.user, "dcc")
        self.project = Project.objects.get(slug="hys")
        ProjectRoleAssignment.objects.create(
            user=self.user,
            project=self.project,
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR,
        )

    @patch("integrations.jira.job_views.prepare_dcc_preview")
    @patch("integrations.jira.job_views.capture_dcc_snapshot")
    @patch("integrations.jira.job_views.jira_connector_for")
    def test_confirmation_requires_and_audits_exact_warning_codes(
        self,
        connector_for,
        capture,
        prepare,
    ):
        """An unacknowledged warning cannot silently enter the worker queue."""

        capture.return_value = {
            **snapshot_contract([self.project.pk]), "project_version": self.project.version,
        }
        prepare.return_value = warning_summary()
        preview = self.client.post(
            PREVIEW_URL, {"url": "DCC-1"}, format="json",
            HTTP_IDEMPOTENCY_KEY="dcc-readiness-confirmation",
        )
        confirm_url = f"/api/integrations/jira/jobs/create-document/{preview.data['id']}/confirm/"
        capture.assert_called_once_with(connector_for.return_value, "DCC-1", self.user)

        blocked = self.client.post(confirm_url, {}, format="json")
        self.assertEqual(Job.objects.get(pk=preview.data["id"]).status, JobStatus.AWAITING_CONFIRMATION)
        confirmed = self.client.post(
            confirm_url, {"acknowledged_warning_codes": [WARNING_CODE]}, format="json"
        )
        replay = self.client.post(confirm_url, {}, format="json")

        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.data["code"], "DCC_READINESS_ACK_REQUIRED")
        self.assertEqual(confirmed.data["status"], JobStatus.QUEUED)
        self.assertEqual(replay.data["status"], JobStatus.QUEUED)
        job = Job.objects.get(pk=preview.data["id"])
        event = job.events.get(code="DCC_READINESS_ACKNOWLEDGED")
        self.assertEqual(event.details["warning_codes"], [WARNING_CODE])


def warning_summary():
    """Return a safe preview summary with one required acknowledgement."""

    return {
        "type": "dcc_preview", "issue_key": "DCC-1", "project": "HYS",
        "output_name": "DCC-1.docx", "panel_count": 0, "template_ready": True,
        "readiness_score": 80, "readiness_level": "review",
        "readiness_checks": [], "readiness_warning_codes": [WARNING_CODE],
        "requires_readiness_acknowledgement": True, "warning_count": 1,
    }
