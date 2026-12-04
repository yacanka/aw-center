"""User-visible project catalog contract tests."""

import json
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from awcenter import private_json
from awcenter.workflow_test_utils import private_workflow_configuration
from excel.cover_pages import resolve_project_label
from orgs.models import Project, ProjectRoleAssignment
from projects.registry import find_project_by_jira_component


SAFE_KEYS = {"slug", "name", "capabilities", "roles"}


class ProjectRegistryApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user("registry-user")
        self.ozgur = Project.objects.get(slug="ozgur")
        self.hurjet = Project.objects.get(slug="hurjet")

    def test_catalog_requires_authentication_and_has_no_static_fallback(self):
        anonymous = self.client.get("/api/projects/")
        self.client.force_authenticate(self.user)
        empty = self.client.get("/api/projects/")

        self.assertIn(anonymous.status_code, {401, 403})
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.data, [])

    @override_settings(PROJECT_CONFIGURATION_FILE="")
    def test_catalog_joins_enabled_business_record_roles_and_capabilities(self):
        ProjectRoleAssignment.objects.create(
            project=self.ozgur,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR,
            user=self.user,
        )
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/projects/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        project = response.data[0]
        self.assertEqual(set(project), SAFE_KEYS)
        self.assertEqual(project["slug"], "ozgur")
        self.assertEqual(project["roles"]["compliance"], "editor")
        self.assertIsNone(project["roles"]["jira"])
        self.assertNotIn("jira_component", project)

    def test_disabled_or_unknown_projects_are_hidden(self):
        ProjectRoleAssignment.objects.create(
            project=self.ozgur,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.VIEWER,
            user=self.user,
        )
        self.ozgur.enabled = False
        self.ozgur.save(update_fields=["enabled"])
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
        cert_url = "/api/projects/ozgur/compliance-documents/dashboard/tc-certificate/"
        ProjectRoleAssignment.objects.create(
            project=self.ozgur, user=self.user, domain="jira", role="viewer",
        )
        with private_workflow_configuration() as configuration:
            config = Path(configuration["PROJECT_CONFIGURATION_FILE"])
            certificate = config.with_name("private-certificate.pdf")
            pdf = b"%PDF-1.4\n%%EOF\n"
            certificate.write_bytes(pdf)
            data = json.loads(config.read_text(encoding="utf-8"))
            data["projects"]["ozgur"]["tc_certificate"] = str(certificate)
            config.write_text(json.dumps(data), encoding="utf-8")

            self.assertNotIn("has_tc_certificate", self.client.get("/api/projects/").data[0])
            self.assertEqual(self.client.get(cert_url).status_code, 403)
            ProjectRoleAssignment.objects.create(
                project=self.ozgur, user=self.user, domain="compliance", role="viewer",
            )

            item = self.client.get("/api/projects/").data[0]
            self.assertIs(item["has_tc_certificate"], True)
            self.assertEqual(set(item), SAFE_KEYS | {"has_tc_certificate"})
            response = self.client.get(cert_url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertEqual(response["Content-Disposition"], 'attachment; filename="ozgur-tc-certificate.pdf"')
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

            private_media = config.parent / "private-media"
            private_media.mkdir()
            protected = private_media / "protected.pdf"
            protected.write_bytes(pdf)
            data["projects"]["ozgur"]["tc_certificate"] = str(protected)
            config.write_text(json.dumps(data), encoding="utf-8")
            with override_settings(PRIVATE_MEDIA_ROOT=private_media):
                self.assertNotIn("has_tc_certificate", self.client.get("/api/projects/").data[0])
                self.assertEqual(self.client.get(cert_url).status_code, 404)

    def test_new_compliance_projects_require_individual_roles_and_use_shared_api(self):
        self.client.force_authenticate(self.user)
        for slug in (
            "havasoj_stc1", "havasoj_stc2", "hyeu", "hurkus_aviyonik",
            "hjt", "hsp", "navy", "bkm", "mmu",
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
                self.assertEqual(set(catalog[0]["capabilities"]), {"compliance", "organization"})
                self.assertEqual(catalog[0]["roles"]["compliance"], "viewer")
                self.assertIsNone(catalog[0]["roles"]["jira"])
                self.assertEqual(self.client.get(url).status_code, 200)
                statuses = self.client.get(f"{url}statuses/")
                self.assertEqual(statuses.status_code, 200)
                self.assertEqual([item["value"] for item in statuses.data], ["unknown"])
                assignment.delete()

    def test_aksungur_and_iha_use_their_own_compliance_role_for_documents_and_dashboard(self):
        self.client.force_authenticate(self.user)
        for slug in ("aksungur", "iha"):
            with self.subTest(slug=slug):
                documents_url = f"/api/projects/{slug}/compliance-documents/"
                dashboard_url = f"{documents_url}dashboard/"
                self.assertEqual(self.client.get(documents_url).status_code, 403)
                self.assertEqual(self.client.get(dashboard_url).status_code, 403)

                ProjectRoleAssignment.objects.create(
                    project=Project.objects.get(slug=slug),
                    domain=ProjectRoleAssignment.Domain.COMPLIANCE,
                    role=ProjectRoleAssignment.Role.VIEWER,
                    user=self.user,
                )

                self.assertEqual(self.client.get(documents_url).status_code, 200)
                dashboard = self.client.get(dashboard_url)
                self.assertEqual(dashboard.status_code, 200)
                self.assertEqual(dashboard.data["project"], slug)
                self.assertEqual(dashboard.data["total"], 0)

        catalog = {item["slug"]: item for item in self.client.get("/api/projects/").data}
        self.assertEqual(set(catalog), {"aksungur", "iha"})
        for item in catalog.values():
            self.assertEqual(item["capabilities"], ["compliance"])
            self.assertEqual(item["roles"], {"compliance": "viewer", "organization": None, "jira": None})

    def test_hurjet_is_exposed_through_the_dynamic_project_catalog(self):
        ProjectRoleAssignment.objects.create(
            project=self.hurjet,
            domain=ProjectRoleAssignment.Domain.ORGANIZATION,
            role=ProjectRoleAssignment.Role.VIEWER,
            user=self.user,
        )
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/projects/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]["slug"], "hurjet")
        self.assertEqual(response.data[0]["name"], "Hürjet")
        self.assertEqual(
            set(response.data[0]["capabilities"]),
            {"jira", "compliance", "organization"},
        )

    def test_hurkus_exposes_only_dcc_and_requires_its_own_role(self):
        ProjectRoleAssignment.objects.create(
            project=Project.objects.get(slug="hurkus"),
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR,
            user=self.user,
        )
        self.client.force_authenticate(self.user)
        response = self.client.get("/api/projects/")
        self.assertEqual([item["slug"] for item in response.data], ["hurkus"])
        self.assertEqual(response.data[0]["capabilities"], ["jira"])
        self.assertEqual(set(response.data[0]), SAFE_KEYS)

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
            projects["hurkus"]["roles"],
            {"compliance": None, "organization": None, "jira": "publisher"},
        )
        self.assertEqual(
            projects["ozgur"]["roles"],
            {"compliance": "manager", "organization": "manager", "jira": "publisher"},
        )
        for project in projects.values():
            for domain, role in project["roles"].items():
                with self.subTest(slug=project["slug"], domain=domain):
                    self.assertEqual(role is not None, domain in project["capabilities"])

    def test_overview_enforces_scope_and_redacts_values_even_for_staff(self):
        url = "/api/projects/overview/"
        self.assertIn(self.client.get(url).status_code, (401, 403))
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(url).data, [])
        ProjectRoleAssignment.objects.create(project=self.ozgur, user=self.user, domain="jira", role="viewer")
        response = self.client.get(url, {"include_values": "true"})
        self.assertEqual([item["slug"] for item in response.data], ["ozgur"])
        details = response.data[0]["configuration"]
        self.assertEqual(details["jira_component"], {"status": "configured"})
        self.assertTrue(all(set(field) == {"status"} for field in details.values()))
        self.assertIn("no-store", response["Cache-Control"])

    def test_overview_admin_sees_disabled_project_and_valid_values_only(self):
        self.user.is_superuser = True
        self.client.force_authenticate(self.user)
        self.ozgur.enabled = False
        self.ozgur.save(update_fields=["enabled"])
        with private_workflow_configuration() as settings:
            path = Path(settings["PROJECT_CONFIGURATION_FILE"])
            data = json.loads(path.read_text())
            data["projects"] = {"ozgur": {"jira_component": "Example", "aliases": ["Alias", None],
                                         "dcc_template_name": "../invalid.docx"}}
            path.write_text(json.dumps(data))
            response = self.client.get("/api/projects/overview/")
        items = {item["slug"]: item for item in response.data}
        self.assertFalse(items["ozgur"]["enabled"])
        details = items["ozgur"]["configuration"]
        self.assertEqual(details["jira_component"], {"status": "configured", "value": "Example"})
        self.assertEqual(details["aliases"], {"status": "partial", "value": ["Alias"]})
        self.assertEqual(details["dcc_template_name"], {"status": "invalid"})
        self.assertEqual(details["mail_template_name"], {"status": "missing"})
        self.assertEqual(items["hys"]["configuration"]["jira_component"], {"status": "missing"})
        self.assertEqual(items["aksungur"]["configuration"], {})

    def test_overview_rereads_project_configuration_at_the_same_path(self):
        self.user.is_superuser = True
        self.client.force_authenticate(self.user)

        def project_detail():
            response = self.client.get("/api/projects/overview/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            return next(item for item in response.data if item["slug"] == "ozgur")

        with private_workflow_configuration() as configuration:
            path = Path(configuration["PROJECT_CONFIGURATION_FILE"])
            original = json.loads(path.read_text(encoding="utf-8"))
            for content, reason in (
                ("{", "invalid_json"),
                ('\ufeff{"schema_version": 1}', "invalid_encoding"),
                ('{"schema_version": 1, "schema_version": 1}', "duplicate_json_keys"),
                ('{"schema_version": 2}', "invalid_schema_version"),
                ('{"schema_version": 1}', "invalid_project_schema"),
            ):
                with self.subTest(reason=reason):
                    path.write_text(content, encoding="utf-8")
                    project = project_detail()
                    self.assertEqual(project["configuration"]["jira_component"], {"status": "unavailable"})
                    self.assertEqual(project["configuration_error"], reason)

            original["projects"]["ozgur"]["jira_component"] = "Updated Component"
            path.write_text(json.dumps(original), encoding="utf-8")
            project = project_detail()
            self.assertEqual(
                project["configuration"]["jira_component"],
                {"status": "configured", "value": "Updated Component"},
            )
            self.assertNotIn("configuration_error", project)

    def test_overview_refresh_updates_the_snapshot_used_by_feature_consumers(self):
        self.user.is_superuser = True
        self.client.force_authenticate(self.user)
        overview_url = "/api/projects/overview/"
        cert_url = "/api/projects/ozgur/compliance-documents/dashboard/tc-certificate/"
        with private_workflow_configuration() as configuration:
            path = Path(configuration["PROJECT_CONFIGURATION_FILE"])
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(self.client.get(overview_url).status_code, 200)
            self.assertEqual(find_project_by_jira_component("OZGUR").slug, "ozgur")

            certificate = path.with_name("private-certificate.pdf")
            pdf = b"%PDF-1.4\n%%EOF\n"
            certificate.write_bytes(pdf)
            data["projects"]["ozgur"].update(jira_component="Updated Component", tc_certificate=str(certificate))
            data["cover_pages"]["match_label"] = "Updated Work Package"
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(private_json, "_parse_private_json", wraps=private_json._parse_private_json) as parse:
                response = self.client.post(overview_url)
                self.assertEqual(response.status_code, 200)
                project = next(item for item in response.data if item["slug"] == "ozgur")
                self.assertEqual(project["configuration"]["jira_component"]["value"], "Updated Component")
                self.assertIsNone(find_project_by_jira_component("OZGUR"))
                self.assertEqual(find_project_by_jira_component("Updated Component").slug, "ozgur")
                self.assertEqual(resolve_project_label("EXAMPLE/001"), "Updated Work Package")
                item = next(item for item in self.client.get("/api/projects/").data if item["slug"] == "ozgur")
                self.assertIs(item["has_tc_certificate"], True)
                self.assertEqual(self.client.get(cert_url).content, pdf)
                self.assertEqual(parse.call_count, 1)

    def test_overview_refresh_requires_session_and_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        url = "/api/projects/overview/"
        self.assertEqual(client.post(url).status_code, 403)
        client.force_login(self.user)
        token = client.get("/api/session/").cookies["csrftoken"].value
        self.assertEqual(client.post(url).status_code, 403)
        self.assertEqual(client.post(url, HTTP_X_CSRFTOKEN=token).status_code, 200)

    @override_settings(PROJECT_CONFIGURATION_FILE="")
    def test_unavailable_configuration_preserves_project_overview(self):
        self.user.is_superuser = True
        self.client.force_authenticate(self.user)
        response = self.client.get("/api/projects/overview/")
        items = {item["slug"]: item for item in response.data}
        self.assertEqual(items["ozgur"]["configuration"]["jira_component"], {"status": "unavailable"})
        self.assertEqual(items["ozgur"]["configuration_error"], "not_configured")
        self.assertNotIn("configuration_error", items["aksungur"])

    def test_configuration_diagnostics_are_sanitized_and_superuser_only(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.client.force_authenticate(self.user)
        ProjectRoleAssignment.objects.create(project=self.ozgur, user=self.user, domain="jira", role="viewer")
        url = "/api/projects/overview/"
        with private_workflow_configuration() as configuration:
            path = Path(configuration["PROJECT_CONFIGURATION_FILE"])
            missing_file = path.with_name("private-missing-fixture.json")
            with override_settings(PROJECT_CONFIGURATION_FILE=str(missing_file)):
                response = self.client.get(url)
                self.assertEqual(response.data[0]["configuration"]["jira_component"], {"status": "unavailable"})
                self.assertNotIn("configuration_error", response.data[0])

                self.user.is_superuser = True
                response = self.client.get(url)
                project = next(item for item in response.data if item["slug"] == "ozgur")
                self.assertEqual(project["configuration_error"], "file_not_found")
                self.assertNotIn(str(missing_file), response.content.decode())
