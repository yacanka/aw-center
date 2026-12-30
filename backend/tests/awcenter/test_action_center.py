from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from tests.fixtures.workflow import CatalogTestMixin
from django.utils import timezone
from rest_framework.test import APIClient

from compliance.models import ImportAudit
from integrations.jira.issue_draft_models import JiraIssueDraft, JiraIssueDraftStatus
from jobs.models import Job, JobStatus
from orgs.models import Project, ProjectRoleAssignment
from users.models import UserInvitation

User = get_user_model()


class ActionCenterTests(CatalogTestMixin, TestCase):
    """Verify permission-aware cross-workflow attention prioritization."""

    def setUp(self):
        """Create two users and an authenticated API client."""

        self.user = User.objects.create_user("action-user", password="StrongPass!123")
        self.other = User.objects.create_user("other-user", password="StrongPass!123")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_jobs_are_owner_scoped_and_retried_failures_are_resolved(self):
        """The queue excludes other owners and failures with a retry attempt."""

        visible = create_failed_job(self.user, "Visible failure")
        create_failed_job(self.other, "Private failure")
        retried = create_failed_job(self.user, "Already retried")
        create_job(self.user, "Retry attempt", JobStatus.SUCCEEDED, retry_of=retried)

        response = self.client.get("/api/attention/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"], {"total": 1, "critical": 1, "warning": 0})
        self.assertEqual(response.data["items"][0]["id"], f"job:{visible.pk}")
        self.assertIn("time limit", response.data["items"][0]["detail"])
        self.assertNotIn("JOB_TIMEOUT", str(response.data))
        self.assertNotIn("input_file", str(response.data))

    def test_imports_require_project_role_and_critical_items_rank_first(self):
        """Audit signals obey project roles and deterministic severity ranking."""

        create_failed_job(self.user, "Critical job")
        audit = create_partial_audit()
        denied = self.client.get("/api/attention/")
        grant_project_role(
            self.user,
            audit.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.VIEWER,
        )
        self.reload_authenticated_user()
        allowed = self.client.get("/api/attention/")

        self.assertEqual([item["kind"] for item in denied.data["items"]], ["job"])
        self.assertEqual([item["kind"] for item in allowed.data["items"]], ["job", "import"])
        self.assertEqual(allowed.data["items"][1]["id"], f"import:{audit.pk}")
        self.assertIn(f"audit={audit.pk}", allowed.data["items"][1]["action_path"])

    def test_import_permission_skips_are_distinct_from_rejected_rows(self):
        audit = create_partial_audit()
        grant_project_role(self.user, audit.project, "compliance", "viewer")
        for status, skipped, rejected in [(ImportAudit.Status.PARTIAL, 2, 1), (ImportAudit.Status.FAILED, 4, 0)]:
            with self.subTest(status=status):
                audit.status = status
                audit.created_count = audit.total_rows - skipped - rejected
                audit.skipped_count = skipped
                audit.rejected_count = rejected
                audit.save()
                item = self.client.get("/api/attention/").data["items"][0]
                self.assertIn(f"{skipped} of 4 rows skipped due to project permissions", item["detail"])
                self.assertEqual("rejected due to errors" in item["detail"], bool(rejected))

    def test_only_invitation_managers_see_links_approaching_expiry(self):
        """Invitation warnings mirror the staff and add-user permission boundary."""

        invitation = create_expiring_invitation(self.user)
        denied = self.client.get("/api/attention/")
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.user.user_permissions.add(Permission.objects.get(codename="add_user"))
        self.reload_authenticated_user()
        allowed = self.client.get("/api/attention/")

        self.assertEqual(denied.data["summary"]["total"], 0)
        self.assertEqual(allowed.data["items"][0]["id"], f"invitation:{invitation.pk}")
        self.assertEqual(allowed.data["items"][0]["action_path"], "/users?invitations=active")
        self.assertNotIn(invitation.token_digest, str(allowed.data))

    def test_unresolved_jira_drafts_are_owner_scoped_and_actionable(self):
        """Approved and failed bridge drafts return their owner to the source meeting minutes."""

        source = create_job(self.user, "Minutes", JobStatus.SUCCEEDED, kind="jira.read_meeting_minutes")
        draft = create_jira_draft(self.user, source, JiraIssueDraftStatus.FAILED)
        grant_project_role(
            self.user,
            draft.projects.get(),
            ProjectRoleAssignment.Domain.JIRA,
            ProjectRoleAssignment.Role.VIEWER,
        )
        other_source = create_job(self.other, "Private minutes", JobStatus.SUCCEEDED, kind="jira.read_meeting_minutes")
        create_jira_draft(self.other, other_source, JiraIssueDraftStatus.APPROVED)

        response = self.client.get("/api/attention/")

        self.assertEqual(response.data["summary"], {"total": 1, "critical": 1, "warning": 0})
        self.assertEqual(response.data["items"][0]["id"], f"jira-draft:{draft.pk}")
        self.assertIn("publication", response.data["items"][0]["detail"])
        self.assertNotIn("JIRA_DRAFT_PUBLISH_FAILED", str(response.data))
        self.assertEqual(response.data["items"][0]["action_path"], f"/jobs?job={source.pk}")
        self.assertNotIn("description", str(response.data))

    def test_minutes_alert_is_limited_to_one_project_with_office(self):
        source = create_job(self.user, "Minutes", JobStatus.SUCCEEDED, kind="jira.read_meeting_minutes")
        draft = create_jira_draft(self.user, source, JiraIssueDraftStatus.APPROVED)
        project = draft.projects.get()
        grant_project_role(self.user, project, "jira", "viewer")
        second = Project.objects.exclude(pk=project.pk).filter(enabled=True, module_links__domain="jira").first()
        grant_project_role(self.user, second, "jira", "viewer")
        draft.projects.add(second)
        self.assertEqual(self.client.get("/api/attention/").data["items"], [])
        draft.projects.remove(second)
        self.assertEqual(self.client.get("/api/attention/").data["summary"]["total"], 1)
        project.module_links.filter(domain="office").delete()
        self.assertEqual(self.client.get("/api/attention/").data["items"], [])

    def test_all_sources_are_loaded_with_bounded_queries(self):
        """Cross-domain aggregation and trace discovery avoid per-item query growth."""

        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        create_failed_job(self.user, "Failed operation")
        create_partial_audit()
        create_expiring_invitation(self.user)

        with self.assertNumQueries(8):
            response = self.client.get("/api/attention/")

        self.assertEqual(response.data["summary"]["total"], 3)

    def reload_authenticated_user(self):
        """Mirror a new request user after changing permissions in a test."""

        self.user = User.objects.get(pk=self.user.pk)
        self.client.force_authenticate(self.user)


def create_failed_job(owner, title):
    """Create one retryable failed background job."""

    return create_job(owner, title, JobStatus.FAILED, error_code="JOB_TIMEOUT")


def create_job(owner, title, status, **values):
    """Create a minimal durable job without writing a test artifact."""

    return Job.objects.create(
        owner=owner,
        kind=values.pop("kind", "test_operation"),
        title=title,
        status=status,
        input_file="jobs/test/input.txt",
        input_name="input.txt",
        input_sha256="a" * 64,
        **values,
    )


def create_partial_audit():
    """Create one recent import audit requiring review."""

    return ImportAudit.objects.create(
        project=Project.objects.get(slug="hys"),
        source_filename="compdocs.xlsx",
        source_size=1024,
        source_sha256="b" * 64,
        total_rows=4,
        created_count=3,
        rejected_count=1,
        status=ImportAudit.Status.PARTIAL,
    )


def create_expiring_invitation(creator):
    """Create one active invitation inside the six-hour warning window."""

    return UserInvitation.objects.create(
        token_digest="c" * 64,
        email="recipient@example.com",
        created_by=creator,
        expires_at=timezone.now() + timedelta(hours=2),
    )


def create_jira_draft(owner, source_job, status):
    """Create one minimal unresolved bridge draft without private report content."""

    draft = JiraIssueDraft.objects.create(
        owner=owner, source_job=source_job, project_key="CHN", summary="Review meeting minutes",
        description="Private findings", status=status, marker_label=f"aw-center-{source_job.pk.hex}",
        approved_at=timezone.now(), last_error_code="JIRA_DRAFT_PUBLISH_FAILED",
    )
    draft.projects.add(Project.objects.get(slug="hys"))
    return draft


def grant_project_role(user, project, domain, role):
    """Grant one explicit project role used by attention authorization tests."""

    return ProjectRoleAssignment.objects.create(
        user=user,
        project=project,
        domain=domain,
        role=role,
    )
