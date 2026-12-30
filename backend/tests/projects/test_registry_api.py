"""User-visible project catalog contract tests."""

from tempfile import TemporaryDirectory
from pathlib import Path
from django.core.files.uploadedfile import SimpleUploadedFile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from tests.fixtures.workflow import CatalogTestMixin
from orgs.models import Project, ProjectRoleAssignment
from projects.registry import find_project_by_jira_component


SAFE_KEYS = {"slug", "name", "capabilities", "roles", "selection"}


class ProjectRegistryApiTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user("registry-user")
        self.hys = Project.objects.get(slug="hys")
        self.hrj = Project.objects.get(slug="hrj")

    def test_catalog_requires_authentication_and_has_no_static_fallback(self):
        anonymous = self.client.get("/api/projects/")
        self.client.force_authenticate(self.user)
        empty = self.client.get("/api/projects/")

        self.assertIn(anonymous.status_code, {401, 403})
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.data, [])

    def test_catalog_joins_enabled_business_record_roles_and_capabilities(self):
        ProjectRoleAssignment.objects.create(
            project=self.hys,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR,
            user=self.user,
        )
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/projects/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        project = response.data[0]
        self.assertEqual(set(project), SAFE_KEYS | {"issue_check_providers"})
        self.assertEqual(project["issue_check_providers"], ["docproof", "teamcenter"])
        self.assertEqual(project["slug"], "hys")
        self.assertEqual(project["roles"]["compliance"], "editor")
        self.assertIsNone(project["roles"]["jira"])
        self.assertNotIn("jira_component", project)

    def test_disabled_or_unknown_projects_are_hidden(self):
        ProjectRoleAssignment.objects.create(
            project=self.hys,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.VIEWER,
            user=self.user,
        )
        self.hys.enabled = False
        self.hys.save(update_fields=["enabled"])
        unknown = Project.objects.create(slug="unknown", name="Unknown", enabled=True)
        ProjectRoleAssignment.objects.create(
            project=unknown,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.VIEWER,
            user=self.user,
        )
        self.client.force_authenticate(self.user)

        self.assertEqual(self.client.get("/api/projects/").data, [])

    def test_tc_certificate_is_advertised_and_downloaded_only_with_compliance_access(self):
        self.client.force_authenticate(self.user)
        cert_url = "/api/projects/hys/compliance-documents/dashboard/tc-certificate/"
        ProjectRoleAssignment.objects.create(
            project=self.hys, user=self.user, domain="jira", role="viewer",
        )
        with TemporaryDirectory() as root, override_settings(PRIVATE_MEDIA_ROOT=root):
            pdf = b"%PDF-1.4\n%%EOF\n"
            admin = APIClient()
            admin.force_authenticate(get_user_model().objects.create_superuser("cert-admin"))
            result = admin.post("/api/projects/management/items/hys/certificate/", {
                "file": SimpleUploadedFile("test.pdf", pdf, "application/pdf"), "version": 1,
            })
            self.assertEqual(result.status_code, 200, result.data)
            certificate = next(Path(root).rglob("*.pdf"))

            self.assertNotIn("has_tc_certificate", self.client.get("/api/projects/").data[0])
            self.assertEqual(self.client.get(cert_url).status_code, 403)
            ProjectRoleAssignment.objects.create(
                project=self.hys, user=self.user, domain="compliance", role="viewer",
            )

            item = self.client.get("/api/projects/").data[0]
            self.assertIs(item["has_tc_certificate"], True)
            self.assertEqual(set(item), SAFE_KEYS | {"has_tc_certificate"})
            response = self.client.get(cert_url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertEqual(response["Content-Disposition"], 'attachment; filename="hys-tc-certificate.pdf"')
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(response.content, pdf)

            certificate.write_bytes(b"invalid PDF")
            self.assertNotIn("has_tc_certificate", self.client.get("/api/projects/").data[0])
            response = self.client.get(cert_url)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data["code"], "TC_CERTIFICATE_UNAVAILABLE")
            self.assertNotIn(certificate.name, str(response.data))

            certificate.unlink()
            self.assertNotIn("has_tc_certificate", self.client.get("/api/projects/").data[0])

    def test_new_compliance_projects_require_individual_roles_and_use_shared_api(self):
        self.client.force_authenticate(self.user)
        for slug in (
            "havasoj_stc1", "havasoj_stc2", "hyeu", "hurkus_2_tc",
            "gokbey_jandarma_mc_tei", "gokbey_sivil_mc_hems", "ogm_sah_10_ton_gmh",
            "hrj", "hsp", "navy", "bkm", "mmu",
        ):
            with self.subTest(slug=slug):
                project = Project.objects.get(slug=slug)
                url = f"/api/projects/{slug}/compliance-documents/"
                self.assertEqual(self.client.get(url).status_code, 403)
                assignment = ProjectRoleAssignment.objects.create(
                    project=project,
                    domain=ProjectRoleAssignment.Domain.COMPLIANCE,
                    role=ProjectRoleAssignment.Role.VIEWER,
                    user=self.user,
                )
                catalog = self.client.get("/api/projects/").data
                self.assertEqual([item["slug"] for item in catalog], [slug])
                self.assertEqual(set(catalog[0]["capabilities"]), {"certification", "office", "doors", "docproof", "teamcenter"})
                self.assertEqual(catalog[0]["roles"]["compliance"], "viewer")
                self.assertIsNone(catalog[0]["roles"]["jira"])
                self.assertEqual(self.client.get(url).status_code, 200)
                statuses = self.client.get(f"{url}statuses/")
                self.assertEqual(statuses.status_code, 200)
                self.assertEqual([item["value"] for item in statuses.data], ["unknown"])
                assignment.delete()

    def test_hrj_is_exposed_through_the_dynamic_project_catalog(self):
        ProjectRoleAssignment.objects.create(
            project=self.hrj, domain=ProjectRoleAssignment.Domain.ORGANIZATION,
            role=ProjectRoleAssignment.Role.VIEWER, user=self.user,
        )
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/projects/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["slug"] for item in response.data], ["hrj"])
        self.assertEqual(response.data[0]["name"], "HRJ")
        self.assertEqual(response.data[0]["selection"]["label"], "HRJ")
        self.assertEqual(response.data[0]["selection"]["group"], {"key": "hurjet", "label": "Hürjet"})
        self.assertEqual(self.client.get("/api/projects/hjt/compliance-documents/").status_code, 404)

    def test_retired_jira_project_is_hidden_even_with_an_existing_role(self):
        ProjectRoleAssignment.objects.create(
            project=Project.objects.get(slug="hurkus"), domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR, user=self.user,
        )
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get("/api/projects/").data, [])

    def test_superuser_catalog_roles_match_supported_capabilities(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/projects/")

        self.assertEqual(response.status_code, 200)
        projects = {item["slug"]: item for item in response.data}
        self.assertIn("gokbey_jandarma", projects)
        self.assertIn("gokbey_sivil", projects)
        self.assertEqual(
            projects["hurkus_2_tc"]["roles"],
            {"compliance": "manager", "organization": "manager", "jira": None},
        )
        self.assertEqual(
            projects["hys"]["roles"],
            {"compliance": "manager", "organization": "manager", "jira": "publisher"},
        )
        for project in projects.values():
            for domain, role in project["roles"].items():
                with self.subTest(slug=project["slug"], domain=domain):
                    feature = "jira" if domain == "jira" else "certification"
                    self.assertEqual(role is not None, feature in project["capabilities"])

    def test_overview_enforces_scope_and_redacts_values_even_for_staff(self):
        url = "/api/projects/overview/"
        self.assertIn(self.client.get(url).status_code, (401, 403))
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(url).data, [])
        ProjectRoleAssignment.objects.create(project=self.hys, user=self.user, domain="jira", role="viewer")
        response = self.client.get(url, {"include_values": "true"})
        self.assertEqual([item["slug"] for item in response.data], ["hys"])
        details = response.data[0]["configuration"]
        self.assertEqual(details["jira_component"], {"status": "configured"})
        self.assertTrue(all(set(field) == {"status"} for field in details.values()))
        self.assertIn("no-store", response["Cache-Control"])

    def test_overview_admin_sees_disabled_project_and_valid_values_only(self):
        self.user.is_superuser = True
        self.client.force_authenticate(self.user)
        self.hys.enabled = False
        self.hys.save(update_fields=["enabled"])
        response = self.client.get("/api/projects/overview/")
        items = {item["slug"]: item for item in response.data}
        self.assertEqual(len(items), 27)
        self.assertFalse(items["hys"]["enabled"])
        details = items["hys"]["configuration"]
        self.assertEqual(details["jira_component"], {"status": "configured", "value": "HYS"})
        self.assertEqual(details["aliases"], {"status": "missing"})
        self.assertEqual(items["hurkus_2_tc"]["configuration"], {})

    def test_management_write_refreshes_all_readers_without_restart(self):
        self.user.is_superuser = True
        self.client.force_authenticate(self.user)
        url = "/api/projects/management/items/hys/"
        for invalid in ({"aliases": [None]}, {"dcc_template_name": "../invalid.docx"}):
            self.assertEqual(self.client.patch(url, {**invalid, "version": 1}, format="json").status_code, 400)
        self.assertEqual(find_project_by_jira_component("HYS").slug, "hys")
        result = self.client.patch(url, {"version": 1, "jira_component": "Updated"}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertIsNone(find_project_by_jira_component("HYS"))
        self.assertEqual(find_project_by_jira_component("Updated").slug, "hys")
        self.assertEqual(self.client.get(url).data["jira_component"], "Updated")
