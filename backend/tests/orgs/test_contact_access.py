"""Contacts, explicit account links and per-project permission boundaries."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.access_policy import catalog_permissions, has_compliance_permission
from orgs.models import COMPLIANCE_PERMISSIONS, Panel, Person, Project, ProjectRoleAssignment, ResponsibleAssignment


class ContactAccessTests(TestCase):
    def setUp(self):
        self.actor = get_user_model().objects.create_superuser("root", "root@example.test", "test")
        self.user = get_user_model().objects.create_user("reader")
        self.client = APIClient()
        self.client.force_authenticate(self.actor)
        self.project = Project.objects.create(slug="sample", name="Example")
        self.project.module_links.create(domain="certification")
        self.root = "/api/projects/sample/organization/"
        self.person = Person.objects.create(person_id="P1", name="Contact", email="c@example.test")

    def test_project_uploads_require_office_but_directory_is_shared(self):
        other = Project.objects.create(slug="other", name="Other")
        other.module_links.create(domain="certification")
        other.module_links.create(domain="office")
        for suffix in ("panels/imports/preview/", "panels/imports/confirm/", "people/import/"):
            with self.subTest(suffix=suffix):
                blocked = self.client.post(self.root + suffix)
                self.assertEqual(blocked.status_code, 403, blocked.data)
                self.assertEqual(blocked.data["code"], "PROJECT_FEATURE_DISABLED")
        other.module_links.filter(domain="office").delete()
        # The shared endpoint reaches file validation even when every project has Office off.
        self.assertEqual(self.client.post("/api/organization/people/import/").status_code, 400)
        self.project.module_links.create(domain="office")
        self.assertEqual(self.client.post(self.root + "panels/imports/preview/").status_code, 400)

    def test_organization_manager_has_no_document_grant_and_can_resume_after_reenable(self):
        ProjectRoleAssignment.objects.create(
            user=self.user, project=self.project, role="manager", domain="organization",
        )
        self.client.force_authenticate(self.user)
        self.assertFalse(has_compliance_permission(self.user, self.project, "edit"))
        self.assertFalse(has_compliance_permission(self.user, self.project, "delete"))
        self.assertEqual(self.client.get(self.root + "panels/").status_code, 200)
        self.project.module_links.filter(domain="certification").delete()
        self.assertEqual(self.client.get("/api/projects/").data, [])
        self.assertEqual(self.client.get(self.root + "panels/").status_code, 403)
        self.assertEqual(catalog_permissions(self.actor, [self.project]), {})
        self.project.module_links.create(domain="certification")
        self.assertEqual(self.client.get(self.root + "panels/").status_code, 200)
        self.assertFalse(has_compliance_permission(self.user, self.project, "read"))

    def test_project_assignment_and_last_contact_removal(self):
        response = self.client.post(self.root + "responsible-assignments/", {
            "person_id": "P1", "panel": None, "responsibility_role": "CVE"
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        link = self.client.post(self.root + f"people/{self.person.pk}/account/", {
            "user_id": self.user.pk, "version": 1
        }, format="json")
        self.assertEqual(link.status_code, 200, link.data)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get("/api/projects/").data[0]["roles"]["compliance"], "viewer")
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user, role="editor", domain="compliance")
        ResponsibleAssignment.objects.get().delete()
        self.assertFalse(self.user.project_role_assignments.exists())
        self.assertEqual(self.client.get("/api/projects/").data, [])

    def grant(self, flags, version=0, **subject):
        return self.client.put(self.root + "permissions/", {
            **(subject or {"user_id": self.user.pk}), "permissions": flags, "version": version,
        }, format="json")

    def test_resaving_custom_grant_preserves_permissions_until_role_changes(self):
        self.assertEqual(self.grant(["add"]).status_code, 200)
        grant = ProjectRoleAssignment.objects.get(user=self.user)
        grant.save()
        grant.refresh_from_db()
        self.assertEqual(grant.permissions, ["add"])
        grant.role = "editor"
        grant.save(update_fields=["role"])
        grant.refresh_from_db()
        self.assertEqual(grant.permissions, ["read", "edit", "add", "integrate"])

    def test_combinations_and_stale_update(self):
        # Start with no row, then keep one stable row across all 31 nonempty subsets.
        for bits in range(32):
            enabled = [key for i, key in enumerate(COMPLIANCE_PERMISSIONS) if bits & (1 << i)]
            result = self.grant(enabled, max(bits - 1, 0))
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(catalog_permissions(self.user, [self.project]).get(self.project.pk, set()), set(enabled))
            for name in COMPLIANCE_PERMISSIONS:
                self.assertEqual(has_compliance_permission(self.user, self.project, name), name in enabled)
        self.assertEqual(self.grant(["read"], 1).status_code, 409)
        self.assertEqual(self.grant(["anything"], 31).status_code, 400)
        self.assertEqual(self.grant([], 31).status_code, 200)
        self.assertFalse(has_compliance_permission(self.user, self.project, "read"))

    def test_grants_and_automatic_read_merge_without_role_promotion(self):
        group = Group.objects.create(name="Contributors")
        self.user.groups.add(group)
        self.assertEqual(self.grant(["add"], group_id=group.pk).status_code, 200)
        self.assertEqual(self.grant(["edit"]).status_code, 200)
        self.person.user = self.user
        self.person.save()
        first = ResponsibleAssignment.objects.create(project=self.project, person=self.person, responsibility_role="AS")
        panel = Panel.objects.create(name="Panel A", project=self.project)
        ResponsibleAssignment.objects.create(panel=panel, person=self.person, responsibility_role="CVE")
        first.delete()
        self.client.force_authenticate(self.user)
        item = self.client.get("/api/projects/").data[0]
        self.assertEqual(item["compliance_permissions"], ["add", "edit", "read"])
        self.assertEqual(item["roles"]["compliance"], "viewer")
        self.assertFalse(has_compliance_permission(self.user, self.project, "integrate"))
        panel.delete()
        self.assertFalse(self.user.project_role_assignments.exists())
        self.assertTrue(has_compliance_permission(self.user, self.project, "add"))
        self.assertFalse(has_compliance_permission(self.user, self.project, "read"))

    def test_session_link_requires_csrf_and_does_not_match_by_email(self):
        self.user.email = self.person.email
        self.user.save(update_fields=["email"])
        ResponsibleAssignment.objects.create(project=self.project, person=self.person, responsibility_role="CVE")
        account = self.root + f"people/{self.person.pk}/account/"
        data = {"user_id": self.user.pk, "version": self.person.version}
        admin = APIClient(enforce_csrf_checks=True)
        admin.force_login(self.actor)
        self.assertEqual(admin.post(account, data, format="json").status_code, 403)
        member = APIClient(enforce_csrf_checks=True)
        member.force_login(self.user)
        self.assertEqual(member.get("/api/projects/").data, [])
        self.assertEqual(len(member.get("/api/organization/directory/").data["results"]), 1)
        admin.get("/api/session/")
        headers = {"HTTP_X_CSRFTOKEN": admin.cookies["csrftoken"].value}
        self.assertEqual(admin.post(account, data, format="json", **headers).status_code, 200)
        self.assertEqual(member.get("/api/projects/").data[0]["roles"]["compliance"], "viewer")
        reviewed = admin.get(account).data["projects"]
        second = Project.objects.create(slug="second", name="Second")
        ResponsibleAssignment.objects.create(project=second, person=self.person, responsibility_role="IPT")
        unlink = {"user_id": None, "version": 2, "reviewed_projects": reviewed}
        self.assertEqual(admin.post(account, unlink, format="json", **headers).status_code, 409)
        self.person.refresh_from_db()
        self.assertEqual(self.person.user_id, self.user.pk)

    def test_contact_visibility_and_admin_boundary(self):
        ResponsibleAssignment.objects.create(project=self.project, person=self.person, responsibility_role="PCE")
        Person.objects.create(person_id="P2", name="Not assigned", email="other@example.test")
        url = "/api/organization/directory/"
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_authenticate(self.user)
        directory = self.client.get(url).data
        self.assertFalse(directory["can_manage"])
        self.assertEqual(len(directory["results"]), 1)
        self.assertEqual(directory["results"][0]["name"], "Contact")
        for field in ("person_id", "user_id", "permissions", "username"):
            self.assertNotIn(field, directory["results"][0])
        self.assertEqual(self.client.get("/api/projects/").data, [])
        self.assertEqual(self.client.get(self.root + "permissions/").status_code, 403)
        self.assertEqual(self.grant(["read"]).status_code, 403)
        self.user.is_staff = True
        self.user.save()
        self.user.user_permissions.add(Permission.objects.get(codename="manage_project_roles"))
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertTrue(self.client.get(url).data["projects"][0]["can_manage_access"])
        self.assertEqual(self.grant(["read"]).status_code, 200)

    def test_relink_revokes_personal_grants_only_in_assigned_projects(self):
        other = Project.objects.create(slug="other", name="Other")
        ProjectRoleAssignment.objects.create(user=self.user, project=other, domain="compliance", role="manager")
        group = Group.objects.create(name="Readers")
        self.user.groups.add(group)
        self.grant(["read"], group_id=group.pk)
        self.grant(["edit", "delete"])
        ResponsibleAssignment.objects.create(project=self.project, person=self.person, responsibility_role="CVE")
        url = self.root + f"people/{self.person.pk}/account/"
        self.assertEqual(self.client.post(url, {"version": 1, "user_id": self.user.pk}, format="json").status_code, 200)
        reviewed = self.client.get(url).data["projects"]
        self.assertEqual(reviewed[0]["group"], ["read"])
        replacement = get_user_model().objects.create_user("replacement")
        data = {"user_id": replacement.pk, "version": 1, "reviewed_projects": reviewed}
        self.assertEqual(self.client.post(url, data, format="json").status_code, 409)
        self.assertEqual(self.grant(["edit"], version=1).status_code, 200)
        data["version"] = 2
        self.assertEqual(self.client.post(url, data, format="json").status_code, 409)
        self.assertTrue(self.user.project_role_assignments.filter(project=self.project).exists())
        data["reviewed_projects"] = self.client.get(url).data["projects"]
        self.assertEqual(self.client.post(url, data, format="json").status_code, 200)
        self.assertTrue(self.user.project_role_assignments.filter(project=other).exists())
        for user in (replacement, self.user):
            self.assertEqual(catalog_permissions(user, [self.project])[self.project.pk], {"read"})
        self.assertTrue(ResponsibleAssignment.objects.filter(person=self.person).exists())
        unlink = {"version": 3, "user_id": None, "reviewed_projects": self.client.get(url).data["projects"]}
        self.assertEqual(self.client.post(url, unlink, format="json").status_code, 200)
        self.assertFalse(has_compliance_permission(replacement, self.project, "read"))
