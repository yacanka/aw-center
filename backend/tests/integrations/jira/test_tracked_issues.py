"""Canonical DCC record and route contract tests."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment

from integrations.jira.workflow_models import JiraTrackedIssue
from tests.fixtures.jira_access import grant_jira
from tests.fixtures.workflow import CatalogTestMixin


@override_settings(JIRA_URL="https://jira.example.test")
class JiraTrackedIssueApiTests(CatalogTestMixin, TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user("dcc-owner")
        self.assignee = user_model.objects.create_user("dcc-assignee")
        self.outsider = user_model.objects.create_user("dcc-outsider")
        self.first = Project.objects.get(slug="hys")
        self.second = Project.objects.get(slug="gokbey_jandarma")
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def grant(self, user, project, role):
        return ProjectRoleAssignment.objects.create(
            user=user,
            project=project,
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=role,
        )

    def create_record(self):
        grant_jira(self.owner, "watcher")
        response = self.client.post(
            "/api/integrations/jira/records/",
            {
                "issue": "DCC-42",
                "title": "Canonical record",
                "project_slugs": [self.first.slug],
                "assigned_users": [self.assignee.pk],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        return response

    def test_record_is_uuid_project_scoped_and_has_no_filesystem_contract(self):
        response = self.create_record()
        self.assertEqual(response.data["jira_issue_url"], "https://jira.example.test/browse/DCC-42")

        self.assertEqual(
            set(response.data["project_slugs"]),
            {self.first.slug},
        )
        self.assertNotIn("projects", response.data)
        self.assertNotIn("dcc_path", response.data)
        self.assertNotIn("ecd_name", response.data)
        record = JiraTrackedIssue.objects.get(pk=response.data["id"])
        self.assertEqual(record.owner, self.owner)

    @override_settings(JIRA_URL="")
    def test_local_record_remains_readable_and_writable_without_a_jira_target(self):
        created = self.create_record()
        self.assertIsNone(created.data["jira_issue_url"])
        url = f"/api/integrations/jira/records/{created.data['id']}/"
        updated = self.client.patch(
            url, {"version": created.data["version"], "assigned_users": []}, format="json",
        )
        self.assertEqual(updated.status_code, 200)
        readback = self.client.get(url)
        self.assertEqual(readback.status_code, 200)
        self.assertEqual(readback.data["assigned_users"], [])
        self.assertIsNone(readback.data["jira_issue_url"])

    def test_project_field_resolves_one_and_rejects_mixed_selection(self):
        from integrations.jira.serializers import JiraProjectSlugs

        with self.assertNumQueries(1):
            projects = JiraProjectSlugs().run_validation([self.first.slug])
        self.assertEqual(projects, [self.first])
        grant_jira(self.owner, "watcher")
        response = self.client.post("/api/integrations/jira/records/", {
            "issue": "DCC-43", "title": "Mixed", "project_slugs": [self.first.slug, self.second.slug],
        }, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(JiraTrackedIssue.objects.exists())

    def test_new_project_is_available_in_filters_and_mutations_without_restart(self):
        project = Project.objects.create(slug="late-added", name="New recording project")
        grant_jira(self.owner, "watcher")
        url = "/api/integrations/jira/records/"
        data = {"title": "New project", "project_slugs": [project.slug], "issue": "DCC-82"}
        self.assertEqual(self.client.post(url, data, format="json").status_code, 400)
        project.module_links.create(domain="jira")
        self.assertEqual(self.client.post(url, data, format="json").status_code, 201)
        self.assertEqual(self.client.get(url, {"project_slug": project.slug}).data["count"], 1)

    def test_module_revocation_does_not_silently_drop_a_known_component(self):
        from integrations.jira.services.project_resolver import (
            DccCapabilityMissingError, resolve_projects_from_jira_components,
        )

        self.second.module_links.filter(domain="jira").delete()
        with self.assertRaises(DccCapabilityMissingError):
            resolve_projects_from_jira_components([self.first.slug, self.second.slug])

    def test_module_revocation_closes_multi_project_read_even_for_superuser(self):
        created = self.create_record()
        JiraTrackedIssue.objects.get(pk=created.data["id"]).projects.add(self.second)
        self.second.module_links.filter(domain="jira").delete()
        admin = get_user_model().objects.create_superuser("record-admin")
        for actor in (self.owner, admin):
            with self.subTest(actor=actor.pk):
                self.client.force_authenticate(actor)
                url = "/api/integrations/jira/records/"
                self.assertEqual(self.client.get(url).data["count"], 0)
                self.assertEqual(self.client.get(f"{url}{created.data['id']}/").status_code, 403)

    def test_assignee_requires_watcher_access(self):
        response = self.create_record()
        detail_url = f"/api/integrations/jira/records/{response.data['id']}/"
        self.grant(self.assignee, self.first, ProjectRoleAssignment.Role.VIEWER)
        self.client.force_authenticate(self.assignee)

        blocked = self.client.get(detail_url)
        self.client.force_authenticate(grant_jira(self.assignee, "watcher"))
        allowed = self.client.get(detail_url)

        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(allowed.status_code, 200)

    def test_assigned_operator_can_version_checked_update_and_delete(self):
        response = self.create_record()
        grant_jira(self.assignee, "watcher")
        self.client.force_authenticate(self.assignee)
        detail_url = f"/api/integrations/jira/records/{response.data['id']}/"

        updated = self.client.patch(
            detail_url,
            {"assigned_users": [self.assignee.pk], "version": response.data["version"]},
            format="json",
        )
        stale = self.client.patch(
            detail_url,
            {"assigned_users": [], "version": response.data["version"]},
            format="json",
        )
        deleted = self.client.delete(
            detail_url,
            {"version": updated.data["version"]},
            format="json",
        )

        self.assertEqual(updated.status_code, 200)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(deleted.status_code, 204)

    def test_project_operator_without_watcher_access_cannot_create(self):
        self.grant(self.owner, self.first, ProjectRoleAssignment.Role.OPERATOR)
        response = self.client.post(
            "/api/integrations/jira/records/",
            {
                "issue": "DCC-43",
                "title": "Blocked",
                "project_slugs": [self.first.slug, self.second.slug],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(JiraTrackedIssue.objects.exists())

    def test_projectless_record_fails_closed_even_for_its_owner(self):
        grant_jira(self.owner, "watcher")
        record = JiraTrackedIssue.objects.create(
            issue="DCC-44",
            title="Invalid legacy row",
            owner=self.owner,
        )

        response = self.client.get(f"/api/integrations/jira/records/{record.id}/")

        self.assertEqual(response.status_code, 403)

    def test_superuser_bypasses_roles_but_not_projectless_fail_closed(self):
        superuser = type(self.owner).objects.create_superuser("dcc-admin")
        scoped = JiraTrackedIssue.objects.create(
            issue="DCC-45",
            title="Scoped",
            owner=self.owner,
        )
        scoped.projects.add(self.first)
        projectless = JiraTrackedIssue.objects.create(
            issue="DCC-46",
            title="Projectless",
            owner=self.owner,
        )
        self.client.force_authenticate(superuser)

        allowed = self.client.get(f"/api/integrations/jira/records/{scoped.id}/")
        blocked = self.client.get(f"/api/integrations/jira/records/{projectless.id}/")

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(blocked.status_code, 403)


class DccLegacyRouteAbsenceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("route-owner")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_legacy_direct_write_and_credential_routes_are_absent(self):
        for path in (
            "api/",
            "add/",
            "get_issue/",
            "create_issue/",
            "send_mail/",
            "upload/",
            "add_attachment/",
            "check_session/",
            "ecd_assessment/",
            "events/",
        ):
            with self.subTest(path=path):
                response = self.client.post(f"/api/integrations/jira/{path}", {}, format="json")
                self.assertEqual(response.status_code, 404)
