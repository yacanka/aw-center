"""Regression tests for role-scoped preview-confirmed DCC document jobs."""

from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.utils import timezone

from jobs.models import Job, JobStatus
from tests.fixtures.jira_access import grant_jira
from tests.jobs.base import JobTestCase
from jobs.worker import claim_next_job
from orgs.models import Project, ProjectRoleAssignment

from tests.jobs.test_dcc_jobs import snapshot_contract
from tests.fixtures.workflow import CatalogTestMixin

PREVIEW_URL = "/api/integrations/jira/jobs/create-document/preview/"


class DccPreviewApiTests(CatalogTestMixin, JobTestCase):
    def setUp(self):
        super().setUp()
        grant_jira(self.user, "dcc")
        grant_jira(self.other_user, "dcc")
        self.project = Project.objects.get(slug="hys")
        self.assignment = ProjectRoleAssignment.objects.create(
            user=self.user,
            project=self.project,
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR,
        )
        self.capture_patcher = patch("integrations.jira.job_views.capture_dcc_snapshot")
        self.prepare_patcher = patch("integrations.jira.job_views.prepare_dcc_preview")
        self.connector_patcher = patch("integrations.jira.job_views.jira_connector_for")
        self.capture = self.capture_patcher.start()
        self.prepare = self.prepare_patcher.start()
        self.connector_for = self.connector_patcher.start()
        self.addCleanup(self.capture_patcher.stop)
        self.addCleanup(self.prepare_patcher.stop)
        self.addCleanup(self.connector_patcher.stop)
        self.capture.return_value = {
            **snapshot_contract([self.project.pk]), "project_version": self.project.version,
        }
        self.prepare.return_value = preview_summary()

    def preview(self, key, issue="DCC-1", payload=None):
        return self.client.post(
            PREVIEW_URL,
            payload or {"url": issue},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_preview_is_private_awaiting_confirmation_and_credential_free(self):
        response = self.preview("dcc-preview-request-1")

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.status, JobStatus.AWAITING_CONFIRMATION)
        self.assertEqual(job.parameters["project_ids"], [self.project.pk])
        self.assertNotIn("JSESSIONID", str(job.parameters))
        with job.input_file.open("rb") as source:
            self.assertNotIn(b"JSESSIONID", source.read())
        self.assertIsNone(claim_next_job("preview-worker"))
        self.capture.assert_called_once_with(
            self.connector_for.return_value,
            "DCC-1",
            self.user,
        )

    def test_confirmation_rejects_stale_project_before_queueing(self):
        preview = self.preview("dcc-stale-revision")
        self.project.version += 1
        self.project.save(update_fields=["version"])
        url = f"/api/integrations/jira/jobs/create-document/{preview.data['id']}/confirm/"
        blocked = self.client.post(url, {}, format="json")
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.data["code"], "DCC_PROJECT_CHANGED")
        self.assertEqual(Job.objects.get(pk=preview.data["id"]).status, JobStatus.AWAITING_CONFIRMATION)

    def test_confirmation_rechecks_dcc_access(self):
        preview = self.preview("dcc-preview-request-2")
        url = f"/api/integrations/jira/jobs/create-document/{preview.data['id']}/confirm/"
        self.user.user_permissions.clear()
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))

        blocked = self.client.post(url, {}, format="json")
        self.client.force_authenticate(grant_jira(self.user, "dcc"))
        confirmed = self.client.post(url, {}, format="json")

        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(confirmed.data["status"], JobStatus.QUEUED)

    def test_multi_project_confirmation_checks_each_revision_by_id(self):
        other = Project.objects.get(slug="blok30")
        ProjectRoleAssignment.objects.create(
            user=self.user, project=other, domain="jira", role="operator",
        )
        first, second = sorted([self.project, other], key=lambda p: -p.pk)
        first.version = 3
        first.save(update_fields=["version"])
        self.capture.return_value.update(
            project_ids=[first.pk, second.pk], project_slug=first.slug,
            project_version=first.version,
            project_versions={str(p.pk): p.version for p in (first, second)},
        )
        preview = self.preview("dcc-multi-order")
        url = f"/api/integrations/jira/jobs/create-document/{preview.data['id']}/confirm/"
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 200)
        preview = self.preview("dcc-multi-revision")
        second.version += 1
        second.save(update_fields=["version"])
        url = f"/api/integrations/jira/jobs/create-document/{preview.data['id']}/confirm/"
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 409)

    def test_preview_idempotency_replays_without_second_jira_read(self):
        first = self.preview("dcc-preview-request-3")
        replay = self.preview("dcc-preview-request-3")

        self.assertEqual(first.data["id"], replay.data["id"])
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(self.capture.call_count, 1)

    def test_legacy_session_payload_is_rejected(self):
        response = self.preview(
            "dcc-preview-request-4",
            payload={"url": "DCC-1", "JSESSIONID": "never-store"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "JIRA_SESSION_CANONICAL_REQUIRED")
        self.capture.assert_not_called()
        self.assertFalse(Job.objects.exists())

    def test_other_user_cannot_confirm_owned_preview(self):
        preview = self.preview("dcc-preview-request-5")
        ProjectRoleAssignment.objects.create(
            user=self.other_user,
            project=self.project,
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR,
        )
        self.client.force_authenticate(self.other_user)

        response = self.client.post(
            f"/api/integrations/jira/jobs/create-document/{preview.data['id']}/confirm/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_cleanup_removes_expired_unconfirmed_snapshot(self):
        response = self.preview("dcc-cleanup-request")
        job = Job.objects.get(pk=response.data["id"])
        storage, artifact = job.input_file.storage, job.input_file.name
        job.confirmation_expires_at = timezone.now() - timedelta(seconds=1)
        job.save(update_fields=["confirmation_expires_at"])

        with self.captureOnCommitCallbacks(execute=True):
            call_command("cleanup_jobs", days=30)

        self.assertFalse(Job.objects.filter(pk=job.id).exists())
        self.assertFalse(storage.exists(artifact))


def preview_summary():
    return {
        "type": "dcc_preview",
        "issue_key": "DCC-1",
        "project": "HYS",
        "output_name": "DCC-1.docx",
        "panel_count": 2,
        "template_ready": True,
        "source_updated_at": "2026-07-20",
        "missing_recommended_fields": [],
        "warning_count": 0,
    }
