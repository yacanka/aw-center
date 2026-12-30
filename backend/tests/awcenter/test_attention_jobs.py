"""Job failures shared by the attention summary, history filter and live updates."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from attention.models import ActionCenterDecision
from compliance.models import DoorsImportMapping
from jobs.models import Job, JobStatus
from jobs.persistence import record_event
from orgs.access_policy import enabled_for_module
from tests.awcenter.test_action_center import create_job, create_jira_draft, grant_project_role
from tests.fixtures.jira_access import grant_jira
from tests.fixtures.workflow import CatalogTestMixin
from users.dashboard_role import DASHBOARD_USER_GROUP


class AttentionJobTests(CatalogTestMixin, TestCase):
    endpoint = "/api/attention/jobs/changes/"

    def setUp(self):
        self.user = get_user_model().objects.create_user("job-watcher")
        self.other = get_user_model().objects.create_user("other-watcher")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def failure(self, status=JobStatus.FAILED, **kwargs):
        job = create_job(self.user, "Private job title", status, error_code="JOB_TIMEOUT", **kwargs)
        record_event(job, "Sensitive description", job.error_code)
        return job

    def changes(self, **filters):
        response = self.client.get(self.endpoint, filters)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def pending(self, **filters):
        return self.client.get("/api/jobs/", {"attention": "true", **filters}).json()

    def test_initial_baseline_and_delayed_first_read_do_not_replay_history(self):
        with patch.object(timezone, "now", return_value=timezone.now() - timedelta(hours=1)):
            previous = self.failure()
        start = timezone.now().isoformat()
        current = self.failure(JobStatus.RECONCILIATION_REQUIRED)
        baseline = self.changes()
        self.assertEqual(baseline["items"], [])
        delayed = self.changes(since=start)
        elapsed = self.changes(elapsed_ms=5000)
        self.assertEqual(elapsed["baseline"], previous.events.get().pk)
        self.assertEqual(elapsed["items"], delayed["items"])
        self.assertEqual(self.client.get(self.endpoint, {"elapsed_ms": 100, "after": 1}).status_code, 400)
        self.assertEqual(delayed["cursor"], baseline["cursor"])
        self.assertEqual(delayed["items"], [{
            "event_id": current.events.get().pk, "job_id": str(current.pk),
            "status": "reconciliation_required", "code": "RECONCILIATION_REQUIRED",
        }])
        self.assertNotIn("Private", str(delayed))
        self.assertNotIn("Sensitive", str(delayed))
        self.assertEqual(self.changes(after=baseline["cursor"])["items"], [])
        summary = self.client.get("/api/attention/", {"include_codes": "true"}).json()
        self.assertEqual(summary["items"][0]["code"], "RECONCILIATION_REQUIRED")

    def test_hidden_batch_advances_and_only_visible_jobs_are_returned_before_pagination(self):
        start = self.changes()["cursor"]
        hidden = self.failure()
        ActionCenterDecision.objects.create(user=self.user, item_key=f"job:{hidden.pk}", acknowledged_at=timezone.now())
        result = self.changes(after=start)
        self.assertEqual(result["items"], [])
        self.assertGreater(result["cursor"], start)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.changes(after=start)["items"], [])
        self.assertEqual(self.pending()["count"], 0)
        self.assertEqual(self.client.get("/api/jobs/system/").json()["attention_count"], 0)
        self.client.force_authenticate(self.user)
        old = self.failure()
        Job.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(days=15))
        self.assertEqual(self.client.get("/api/attention/").json()["items"], [])
        self.assertEqual(self.pending(page_size=1)["results"][0]["id"], str(old.pk))
        self.assertEqual(self.pending()["count"], 1)
        self.assertEqual(self.client.get("/api/jobs/system/").json()["attention_count"], 1)
        self.assertEqual(self.client.get("/api/jobs/", {"status": "failed"}).json()["count"], 2)

    def test_bounded_scan_handles_more_than_one_page_and_late_event(self):
        jobs = [self.failure() for _ in range(52)]
        first = self.changes(after=0)
        self.assertTrue(first["more"])
        second = self.changes(after=first["cursor"])
        self.assertFalse(second["more"])
        self.assertEqual([row["job_id"] for row in first["items"] + second["items"]],
                         [str(job.pk) for job in jobs])
        self.assertEqual(self.pending(page_size=1)["count"], 52)
        self.assertEqual(len(self.client.get("/api/attention/").json()["items"]), 6)
        self.assertEqual(self.client.get(self.endpoint, {"after": -1}).status_code, 400)

    def test_proven_retries_are_superseded_but_an_unrelated_handoff_is_not(self):
        self.client.force_authenticate(grant_jira(self.user, "subtasks"))
        scope = {"project_ids": [enabled_for_module("jira").first().pk]}
        original = self.failure(kind="dcc.create_jira_subtasks", parameters=scope)
        attempt = self.failure(kind=original.kind, source_job=original,
                               parameters={**scope, "mode": "resume", "resume_of": str(original.pk)})
        unrelated = self.failure()
        create_job(self.user, "Report", "succeeded", source_job=unrelated)
        retried = self.failure()
        create_job(self.user, "New attempt", "succeeded", retry_of=retried)
        expected = {str(attempt.pk), str(unrelated.pk)}
        self.assertEqual({job["id"] for job in self.pending()["results"]}, expected)
        self.assertEqual(self.client.get("/api/jobs/system/").json()["attention_count"], len(expected))
        self.assertEqual({job["job_id"] for job in self.changes(after=0)["items"]}, expected)

    def test_snapshot_and_subtask_jobs_require_the_origin_application_and_one_project(self):
        first, second = enabled_for_module("jira")[:2]
        scope = {"project_ids": [second.pk]}
        self.failure(kind="dcc.create_document", parameters={"project_ids": [first.pk, second.pk]})
        snapshot = self.failure(kind="dcc.create_document", parameters=scope)
        general = self.failure(kind="dcc.create_jira_subtasks", parameters=scope)
        meeting = self.failure(kind=general.kind, parameters={**scope, "meeting": True})
        self.assertEqual(self.pending()["count"], 0)
        self.client.force_authenticate(grant_jira(self.user, "minutes", "dcc"))
        expected = {str(meeting.pk), str(snapshot.pk)}
        self.assertEqual({job["job_id"] for job in self.changes(after=0)["items"]}, expected)
        self.assertEqual({job["id"] for job in self.pending()["results"]}, expected)
        second.enabled = False
        second.save(update_fields=["enabled"])
        self.assertEqual(self.pending()["count"], 0)
        self.assertEqual(self.changes(after=0)["items"], [])
        self.assertEqual(self.client.get("/api/attention/").json()["items"], [])
        self.assertEqual(self.client.get(f"/api/jobs/{snapshot.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/jobs/{snapshot.pk}/download/").status_code, 404)

    def test_invalid_snapshot_scope_and_partial_ecr_grants_fail_closed(self):
        self.client.force_authenticate(grant_jira(self.user, "dcc", "subtasks"))
        first, second = enabled_for_module("jira")[:2]
        for ids in (None, [], [str(first.pk)], first.pk, [first.pk, None], [first.pk, -1]):
            self.failure(kind="dcc.create_document", parameters={"project_ids": ids})
        self.failure(kind="dcc.create_document", parameters={})
        publication = self.failure(kind="dcc.create_jira_subtasks", parameters={
            "project_ids": [first.pk, second.pk], "ecr_workflow_id": "workflow",
        })
        grant_project_role(self.user, first, "jira", "publisher")
        self.assertEqual(self.pending()["count"], 0)
        grant_project_role(self.user, second, "jira", "publisher")
        self.assertEqual(self.pending()["count"], 0)
        scoped = self.failure(kind=publication.kind, parameters={
            "project_ids": [first.pk], "ecr_workflow_id": "workflow",
        })
        self.assertEqual([job["id"] for job in self.pending()["results"]], [str(scoped.pk)])

    def test_admin_writes_and_minutes_failures_require_current_access(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.client.force_authenticate(grant_jira(self.user, "minutes"))
        for kind in ("doors.update_object", "doors.create_object", "teamcenter.set_properties",
                     "jira.read_meeting_minutes"):
            scope = {"project_ids": [enabled_for_module("jira").first().pk]} if kind == "jira.read_meeting_minutes" else {}
            self.failure(kind=kind, parameters=scope)
        self.failure(kind="doors.link_requirements", reconcile_on_lease_loss=True)
        preview = self.failure(kind="doors.link_requirements", reconcile_on_lease_loss=False)
        self.assertEqual(self.pending()["count"], 6)
        self.user.is_staff = False
        self.user.save(update_fields=["is_staff"])
        self.user.user_permissions.clear()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual([job["job_id"] for job in self.changes(after=0)["items"]], [str(preview.pk)])
        self.assertEqual([job["id"] for job in self.pending()["results"]], [str(preview.pk)])

    def test_scoped_import_and_format_follow_project_and_mapping_changes(self):
        first, second = enabled_for_module("compliance")[:2]
        grant = grant_project_role(self.user, first, "compliance", "editor")
        grant_project_role(self.user, second, "compliance", "editor")
        mapping = DoorsImportMapping.objects.create(
            project=first, module_path="/Approved", successful_at=timezone.now(),
        )
        for project in (first, second):
            self.failure(kind="doors.run_dxl", parameters={
                "project_slug": project.slug, "dashboard_doors_module": mapping.module_path,
            })
        self.failure(kind="doors.run_dxl", parameters={"dashboard_doors_module": mapping.module_path})
        self.failure(kind="compliance.describe_numbering_format", parameters={"project_slug": first.slug})
        self.failure(kind="doors.run_dxl", parameters={"project_slug": first.slug})
        general = self.failure(kind="doors.run_dxl", parameters={})
        self.assertEqual(self.pending()["count"], 4)
        first.module_links.filter(domain="doors").delete()
        self.assertEqual(self.pending()["count"], 2)
        first.module_links.create(domain="doors")
        mapping.module_path = "/Changed"
        mapping.save(update_fields=["module_path"])
        self.assertEqual(self.pending()["count"], 3)
        grant.save(permissions=["read", "add", "edit"])
        self.assertEqual([job["id"] for job in self.pending()["results"]], [str(general.pk)])
        self.assertEqual([job["job_id"] for job in self.changes(after=0)["items"]], [str(general.pk)])

    def test_publication_is_one_item_and_loses_visibility_after_permission_revocation(self):
        self.user.is_superuser = True
        self.user.save()
        source = create_job(self.user, "Minutes", "succeeded", kind="jira.read_meeting_minutes")
        draft = create_jira_draft(self.user, source, "failed")
        publication = self.failure(kind="dcc.publish_jira_draft", source_job=source,
                                   parameters={"draft_id": str(draft.pk)})
        draft.publication_job = publication
        draft.save()
        self.assertEqual(self.client.get("/api/attention/").json()["summary"]["total"], 1)
        self.assertEqual(self.pending()["count"], 1)
        self.assertEqual(len(self.changes(after=0)["items"]), 1)
        ActionCenterDecision.objects.create(user=self.user, item_key=f"jira-draft:{draft.pk}",
                                            snoozed_until=timezone.now() + timedelta(hours=1))
        self.assertEqual(self.pending()["count"], 0)
        self.assertEqual(self.changes(after=0)["items"], [])
        self.user.is_superuser = False
        self.user.save()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(f"/api/jobs/{publication.pk}/").status_code, 404)

    def test_restricted_account_cannot_watch_or_read_other_accounts(self):
        self.user.groups.add(Group.objects.get_or_create(name=DASHBOARD_USER_GROUP)[0])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.endpoint).status_code, 403)
