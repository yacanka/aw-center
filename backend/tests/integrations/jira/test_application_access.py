"""JIRA workspace authorization is independent of project assignments."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment


class ApplicationAccessTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("jira-tools")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.project = Project.objects.create(slug="enabled", name="Enabled")
        self.project.module_links.create(domain="jira")

    def test_project_publisher_does_not_grant_any_application(self):
        ProjectRoleAssignment.objects.create(user=self.user, project=self.project,
                                             domain="jira", role="publisher")
        for method, path in [
            ("get", "records/"), ("get", "watcher/preferences/"), ("get", "projects/"),
            ("post", "records/import/"), ("post", "assessments/"),
            ("get", "subtasks/saved-lists/"), ("post", "subtasks/fields/"),
            ("post", "subtasks/workbook/"), ("post", "subtasks/jobs/"),
            ("post", "meeting-minutes/jobs/"), ("post", "issue-drafts/"),
            ("post", "jobs/create-document/preview/"), ("get", "document-templates/"),
            ("post", "document-generation/resolve/"), ("post", "document-generation/jobs/"),
        ]:
            with self.subTest(path=path):
                response = getattr(self.client, method)("/api/integrations/jira/" + path)
                self.assertEqual(response.status_code, 403)

    def test_workspace_availability_requires_both_features_on_the_same_project(self):
        other = Project.objects.create(slug="office-only", name="Office")
        other.module_links.create(domain="office")
        projects = "/api/integrations/jira/projects/"
        self.assertEqual(self.client.get(projects + "?availability=1").data, {"jira": True, "office": False})
        self.assertEqual(self.client.get(projects + "?office=1").status_code, 403)
        self.user.user_permissions.add(Permission.objects.get(codename="use_jira_minutes"))
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(projects + "?office=1").data, [])
        self.project.module_links.create(domain="office")
        self.assertEqual(self.client.get(projects + "?availability=1").data, {"jira": True, "office": True})
        self.assertEqual(self.client.get(projects + "?office=1").data, [{"name": "Enabled", "slug": "enabled"}])
        self.project.module_links.filter(domain="jira").delete()
        self.assertEqual(self.client.get(projects + "?availability=1").data, {"jira": False, "office": False})

    def test_document_grant_without_staff_does_not_allow_catalog_or_generation(self):
        self.user.user_permissions.add(Permission.objects.get(codename="use_jira_documents"))
        for method, path in (("get", "document-templates/"), ("post", "document-generation/resolve/"),
                             ("post", "document-generation/jobs/")):
            with self.subTest(path=path):
                response = getattr(self.client, method)("/api/integrations/jira/" + path)
                self.assertEqual(response.status_code, 403)

    def test_users_admin_grant_and_revocation_apply_to_existing_session(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        admin = get_user_model().objects.create_superuser("tools-admin")
        editor = APIClient()
        editor.force_authenticate(admin)
        browser = APIClient()
        browser.force_login(self.user)
        grant = Permission.objects.get(codename="use_jira_documents")
        for ids, status in [([grant.pk], 200), ([], 403)]:
            response = editor.patch(f"/api/users/{self.user.pk}/", {"user_permissions": ids}, format="json")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["user_permissions"], ids)
            permissions = browser.get("/api/session/").data["user"]["permissions"]
            self.assertEqual("integrations.use_jira_documents" in permissions, bool(ids))
            self.assertEqual(browser.get("/api/integrations/jira/document-templates/").status_code, status)
            self.assertEqual(browser.get("/api/integrations/jira/records/").status_code, 403)

    def test_group_grant_only_enables_watcher_and_minimal_project_options(self):
        group = Group.objects.create(name="Watchers")
        group.permissions.add(Permission.objects.get(codename="use_jira_watcher"))
        self.user.groups.add(group)
        Project.objects.create(slug="other", name="Other")
        disabled = Project.objects.create(slug="disabled", name="Disabled", enabled=False)
        disabled.module_links.create(domain="jira")
        self.assertEqual(self.client.get("/api/integrations/jira/projects/").data,
                         [{"name": "Enabled", "slug": "enabled"}])
        self.assertEqual(self.client.get("/api/integrations/jira/records/").status_code, 200)
        self.assertEqual(self.client.get("/api/integrations/jira/document-templates/").status_code, 403)
        self.assertEqual(self.client.get("/api/projects/").data, [])
