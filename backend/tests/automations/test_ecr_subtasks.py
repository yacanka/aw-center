"""The final mail step applies one saved list per confirmed ECR parent."""

from unittest.mock import patch

from automations.models import EcrWorkflow, EcrWorkflowStatus
from integrations.jira.subtask_executor import execute_jira_subtask_batch
from integrations.jira.subtask_jobs import JOB_KIND
from jobs.models import Job, JobStatus
from jobs.worker import claim_next_job, execute_claimed_job
from orgs.models import Project, ProjectRoleAssignment
from tests.fixtures.jira_access import grant_jira
from tests.fixtures.workflow import CatalogTestMixin
from tests.jobs.base import JobTestCase


class EcrSubtaskTests(CatalogTestMixin, JobTestCase):
    def setUp(self):
        super().setUp()
        self.user = grant_jira(self.user, "subtasks")
        self.client.force_authenticate(self.user)
        self.project = Project.objects.get(slug="hys")
        self.role = ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="jira", role="publisher",
        )
        self.workflow = self.published("DEMO-1")
        self.url = self.endpoint(self.workflow)
        self.plan = {"items": [{"summary": "Review the change"}]}

    def published(self, issue):
        workflow = EcrWorkflow.objects.create(
            owner=self.user,
            marker_label=f"example-{issue}",
            status=EcrWorkflowStatus.PUBLISHED,
            publication_state={"parent_confirmed": True, "attachment_confirmed": True},
            jira_issue_key=issue,
        )
        workflow.projects.add(self.project)
        return workflow

    @staticmethod
    def endpoint(workflow):
        return f"/api/workflows/ecr/{workflow.pk}/subtasks/"

    def test_requires_owner_application_and_every_project_publisher_grant(self):
        self.client.force_authenticate(grant_jira(self.other_user, "subtasks"))
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.force_authenticate(self.user)
        self.user.user_permissions.clear()
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(grant_jira(self.user, "subtasks"))
        self.workflow.projects.add(Project.objects.get(slug="aesa"))
        self.assertEqual(self.client.post(self.url, self.plan, format="json").status_code, 403)
        self.assertFalse(Job.objects.exists())

    def test_blocks_early_or_unconfirmed_publication_and_legacy_credentials(self):
        self.workflow.status = EcrWorkflowStatus.PUBLISHING
        self.workflow.save()
        self.assertEqual(self.client.get(self.url).status_code, 409)
        self.workflow.status = EcrWorkflowStatus.PUBLISHED
        self.workflow.publication_state = {"parent_confirmed": True}
        self.workflow.save()
        self.assertEqual(self.client.post(self.url, self.plan, format="json").status_code, 409)
        self.workflow.publication_state["attachment_confirmed"] = True
        self.workflow.save()
        response = self.client.post(self.url, {"JSESSIONID": "invalid"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "JIRA_SESSION_CANONICAL_REQUIRED")
        self.workflow.selected_subtasks = self.plan["items"]
        self.workflow.save()
        self.assertEqual(self.client.post(self.url, self.plan, format="json").status_code, 409)
        self.assertFalse(Job.objects.exists())

    @patch("integrations.jira.reviewed_subtasks.jira_connector_for")
    def test_one_plan_per_parent_is_bound_to_the_published_key(self, connect):
        connector = connect.return_value
        connector.get_subtask_fields.return_value = []
        self.assertEqual(self.client.get(self.url).data, {"fields": []})
        connector.set_issue.assert_called_with("DEMO-1")
        other = self.endpoint(self.published("DEMO-2"))
        for url, key in ((self.url, "DEMO-1"), (other, "DEMO-2")):
            first = self.client.post(url, self.plan, format="json")
            replay = self.client.post(url, self.plan, format="json")
            self.assertEqual(first.status_code, 201)
            self.assertEqual(replay.status_code, 200)
            self.assertEqual(first.data["id"], replay.data["id"])
            self.assertEqual(self.client.get(url).data, {"job_id": first.data["id"], "status": "queued"})
            job = Job.objects.get(pk=first.data["id"])
            self.assertEqual(job.parameters["issue_key"], key)
            self.assertEqual(job.parameters["project_ids"], [self.project.pk])
            changed = self.client.post(url, {"items": [{"summary": "Different"}]}, format="json")
            self.assertEqual(changed.status_code, 409)
        self.assertEqual(Job.objects.filter(kind=JOB_KIND).count(), 2)

    @patch("integrations.jira.reviewed_subtasks.jira_connector_for")
    def test_rejects_injected_parent_and_fields_missing_from_live_contract(self, connect):
        connect.return_value.get_subtask_fields.return_value = []
        for invalid in (
            {**self.plan, "issue": "DEMO-77"},
            {"items": [{"summary": "Review", "fields": {"customfield_10000": "unknown"}}]},
            {"items": []},
            [],
        ):
            self.assertEqual(self.client.post(self.url, invalid, format="json").status_code, 400)
        self.assertFalse(Job.objects.exists())

    @patch("integrations.jira.subtask_jobs.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    @patch("integrations.jira.reviewed_subtasks.jira_connector_for")
    def test_recheck_publisher_on_execution_and_resume_and_follow_latest_attempt(
        self, connect, worker_connect, _session,
    ):
        connect.return_value.get_subtask_fields.return_value = []
        submitted = self.client.post(self.url, self.plan, format="json")
        self.assertEqual(submitted.status_code, 201)
        self.role.role = "operator"
        self.role.save()
        job = claim_next_job("ecr-subtasks", eligible_kinds=(JOB_KIND,))
        execute_claimed_job(job, lambda _kind: execute_jira_subtask_batch)
        worker_connect.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.FAILED)
        resume = f"/api/integrations/jira/subtasks/jobs/{job.id}/resume/"
        headers = {"HTTP_IDEMPOTENCY_KEY": "explicit-ecr-resume"}
        self.assertEqual(self.client.post(resume, **headers).status_code, 403)
        self.role.role = "publisher"
        self.role.save()
        resumed = self.client.post(resume, **headers)
        self.assertEqual(resumed.status_code, 201)
        self.assertEqual(self.client.get(self.url).data["job_id"], resumed.data["id"])
        connector = worker_connect.return_value
        connector.get_subtask_fields.return_value = []
        connector.find_issue_by_label.return_value = None
        connector.build_subtask_fields.return_value = {"summary": "Review the change"}
        connector.create_subtask_from_fields.return_value.key = "DEMO-2"
        attempt = claim_next_job("ecr-subtasks", eligible_kinds=(JOB_KIND,))
        with patch("integrations.jira.subtask_executor.require_jira_session"):
            execute_claimed_job(attempt, lambda _kind: execute_jira_subtask_batch)
        connector.set_issue.assert_called_with("DEMO-1")
        connector.create_subtask_from_fields.assert_called_once()
        self.assertEqual(self.client.get(self.url).data["status"], "succeeded")
