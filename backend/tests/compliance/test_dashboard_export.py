import json
from base64 import b64decode
from datetime import date, datetime, timezone
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from projects.artwork import catalog
from tests.fixtures.workflow import CatalogTestMixin
from orgs.models import Panel, PanelAtaChapter, Project, ProjectRoleAssignment
from users.dashboard_role import DASHBOARD_USER_GROUP

from compliance.dashboard import build_dashboard
from compliance.models import ComplianceDocument, CoverPage, DocumentAtaChapter, DocumentPanel, DocumentStatus


EXPORT_URL = "/api/compliance/dashboard/export/"
HTML_URL = "/api/compliance/dashboard/html-export/"
WEB_URL = "/api/compliance/dashboard/web-export/"
CAPTURED_AT = datetime(2026, 11, 29, 22, 30, tzinfo=timezone.utc)
REPORT_DAY = date(2026, 11, 30)


class DashboardExportTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("snapshot-viewer")
        self.project = Project.objects.get(slug="hys")

    def grant(self, project, **assignee):
        ProjectRoleAssignment.objects.create(project=project, domain="compliance", role="viewer", **assignee)

    def test_html_is_a_private_attachment_with_current_readable_projects_and_inert_labels(self):
        self.assertEqual(self.client.get(HTML_URL).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(HTML_URL).status_code, 403)
        self.grant(self.project, user=self.user)
        template = '<iframe srcdoc="__AW_DASHBOARD_SNAPSHOT_V1__"></iframe>'
        with TemporaryDirectory() as directory, self.settings(FRONTEND_DIST_DIR=Path(directory)):
            (Path(directory) / "certification-dashboard.template.html").write_text(template, encoding="utf-8")
            response = self.client.get(HTML_URL)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "text/html; charset=utf-8")
            self.assertEqual(response["Content-Disposition"], 'attachment; filename="certification-dashboard.html"')
            self.assertEqual(set(response["Cache-Control"].split(", ")), {"private", "no-store"})
            self.assertEqual(len(json.loads(unescape(response.content.decode().split('"')[1]))["projects"]), 1)

            self.grant(Project.objects.get(slug="aesa"), user=self.user)
            self.project.name = 'X</script><script>alert(1)</script>" &amp; Ş'
            self.project.save(update_fields=["name"])
            content = self.client.get(HTML_URL).content.decode()
            self.assertNotIn("<script>", content)
            self.assertEqual(content.count('"'), 2)
            data = json.loads(unescape(content.split('"')[1]))
            self.assertCountEqual([p["slug"] for p in data["projects"]], [self.project.slug, "aesa"])
            self.assertIn(self.project.name, [p["name"] for p in data["projects"]])
            self.assertEqual(self.client.post(HTML_URL).status_code, 405)

    def test_html_embeds_only_the_selected_covers_and_deduplicates_shared_images(self):
        self.client.force_login(self.user)
        other = Project.objects.get(slug="aesa")
        self.grant(self.project, user=self.user)
        self.grant(other, user=self.user)
        with TemporaryDirectory() as directory, self.settings(
            FRONTEND_DIST_DIR=Path(directory), PRIVATE_MEDIA_ROOT=Path(directory),
        ):
            root = Path(directory) / "project-artwork"
            root.mkdir()
            first = "UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA=="
            second = "UklGRkYAAABXRUJQVlA4WAoAAAAQAAAAAgAAAQAAQUxQSAcAAAAAAAAAAAAAAFZQOCAYAAAAMAEAnQEqAwACAAFAJiWkAANwAP79NmgA"
            (root / "first.webp").write_bytes(b64decode(first))
            (root / "second.webp").write_bytes(b64decode(second))
            keys = {item["label"]: item["key"] for item in catalog()}
            (Path(directory) / "certification-dashboard.template.html").write_text(
                '<iframe srcdoc="__AW_DASHBOARD_SNAPSHOT_V1__"></iframe>', encoding="utf-8",
            )
            self.project.artwork = keys["first"]
            self.project.save(update_fields=["artwork"])
            other.artwork = keys["second"]
            other.save(update_fields=["artwork"])
            content = self.client.get(HTML_URL).content.decode()
            data = json.loads(unescape(content.split('"')[1]))
            self.assertEqual(data["artwork"], {keys["first"]: first, keys["second"]: second})
            self.assertEqual(
                {p["slug"]: p["selection"]["artwork"] for p in data["projects"]},
                {self.project.slug: keys["first"], other.slug: keys["second"]},
            )
            other.artwork = keys["first"]
            other.save(update_fields=["artwork"])
            content = self.client.get(HTML_URL).content.decode()
            self.assertEqual(content.count(first), 1)
            self.assertNotIn(second, content)
            anonymous = self.client.get(EXPORT_URL, {"project": self.project.slug})
            self.assertEqual(anonymous.status_code, 200)
            self.assertNotIn(first, anonymous.content.decode())

    def test_html_export_fails_closed_for_missing_or_incompatible_template(self):
        self.client.force_login(self.user)
        self.grant(self.project, user=self.user)
        with TemporaryDirectory() as directory, self.settings(FRONTEND_DIST_DIR=Path(directory)):
            for template in (None, "old", "__AW_DASHBOARD_SNAPSHOT_V1__" * 2):
                if template is not None:
                    (Path(directory) / "certification-dashboard.template.html").write_text(template, encoding="utf-8")
                response = self.client.get(HTML_URL)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "DASHBOARD_TEMPLATE_UNAVAILABLE")
                self.assertFalse(response.json()["retryable"])
                self.assertNotIn("Content-Disposition", response)
                self.assertNotIn(directory, response.content.decode())
                self.assertNotIn("projects", response.content.decode())

    def test_web_export_requires_access_and_excludes_disabled_and_unrelated_projects(self):
        self.assertEqual(self.client.get(WEB_URL).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(WEB_URL).status_code, 403)
        self.grant(self.project, user=self.user)
        other = Project.objects.get(slug="aesa")
        self.grant(other, user=self.user)
        disabled = Project.objects.get(slug="hrj")
        disabled.enabled = False
        disabled.save(update_fields=["enabled"])
        self.grant(disabled, user=self.user)
        response = self.client.get(WEB_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="certification-dashboard-web.json"')
        self.assertEqual(set(response["Cache-Control"].split(", ")), {"private", "no-store"})
        data = response.json()
        self.assertEqual(data["format"], "certification-dashboard-web")
        self.assertEqual(data["schema_version"], 1)
        self.assertCountEqual([p["slug"] for p in data["projects"]], [other.slug, self.project.slug])
        self.assertTrue(all(p["summary"]["total"] == 0 for p in data["projects"]))
        self.assertEqual(self.client.post(WEB_URL).status_code, 405)

    def test_web_export_preserves_chart_dimensions_without_individual_records(self):
        self.client.force_login(self.user)
        self.grant(self.project, user=self.user)
        self.project.artwork = "img-" + "a" * 28
        self.project.save(update_fields=["artwork"])
        panel = Panel.objects.create(project=self.project, name="Flight Controls", ata="27")
        cover = CoverPage.objects.create(project=self.project, number="PRIVATE-COVER")
        doc = ComplianceDocument.objects.create(
            project=self.project, panel=panel, cover_page=cover, document_name="PRIVATE-NAME",
            document_no="PRIVATE-NO", company="PRIVATE-COMPANY", cat="Category A", moc="4",
            target_date=date(2026, 11, 20),
        )
        with patch("compliance.dashboard_export.timezone.now", return_value=CAPTURED_AT), patch(
            "compliance.dashboard_export.read_artwork", return_value=b"test-image",
        ):
            response = self.client.get(WEB_URL)
        data = response.json()
        project, = data["projects"]
        self.assertEqual(project["name"], self.project.name)
        self.assertEqual(data["artwork"][project["selection"]["artwork"]], "dGVzdC1pbWFnZQ==")
        summary = project["summary"]
        self.assertEqual(summary["timeline"]["today"], [{"x": "2026-11-30", "y": 1}])
        self.assertEqual(summary["publication"]["not_issued"]["cat_counts"], {"Category A": 1})
        self.assertEqual(summary["unissued_moc_counts"], {"4": 1})
        self.assertEqual(summary["panels"][0]["panel"], panel.name)
        self.assertEqual(summary["panels"][0]["ata"], panel.ata)
        self.assertEqual(summary["panel_groups"][0]["breakdown_counts"]["cover_page_no"], {"delayed": 1})
        self.assertEqual(summary["performance"], build_dashboard(self.project, today=REPORT_DAY)["performance"])
        for forbidden in (str(doc.pk), doc.document_name, doc.document_no, doc.company, cover.number,
                          '"risk"', '"priorities"', '"cover_page_groups"', '"data_quality"', '"documents"'):
            self.assertNotIn(forbidden, response.content.decode())

    def test_requires_a_session_and_at_least_one_certification_project(self):
        self.assertEqual(self.client.get(EXPORT_URL, {"project": self.project.slug}).status_code, 403)
        self.client.force_login(self.user)
        response = self.client.get(EXPORT_URL, {"project": self.project.slug})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "PROJECT_ROLE_REQUIRED")

    def test_dashboard_user_exports_only_enabled_projects_with_current_compliance_access(self):
        dashboard_group = Group.objects.get(name=DASHBOARD_USER_GROUP)
        self.user.groups.add(dashboard_group)
        group_project = Project.objects.get(slug="aesa")
        disabled = Project.objects.get(slug="hrj")
        disabled.enabled = False
        disabled.save(update_fields=["enabled"])
        self.grant(self.project, user=self.user)
        self.grant(self.project, group=dashboard_group)
        self.grant(group_project, group=dashboard_group)
        self.grant(disabled, user=self.user)
        self.client.force_login(self.user)

        response = self.client.get(EXPORT_URL, {"project": self.project.slug})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="certification-dashboard.json"')
        self.assertEqual(set(response["Cache-Control"].split(", ")), {"private", "no-store"})
        projects = response.json()["projects"]
        self.assertEqual([project["id"] for project in projects], ["project-01"])
        for project in projects:
            self.assertEqual(project["analytics"]["total"], 0)
            self.assertEqual(project["panels"], [])
            self.assertEqual(project["panel_groups"], [])
        self.assertEqual(self.client.post(EXPORT_URL).status_code, 405)
        self.assertEqual(self.client.get(EXPORT_URL, {"project": disabled.slug}).status_code, 403)
        self.assertEqual(self.client.get(EXPORT_URL, {"project": group_project.slug}).status_code, 200)
        self.user.groups.remove(dashboard_group)
        self.assertEqual(self.client.get(EXPORT_URL, {"project": group_project.slug}).status_code, 403)
        self.assertEqual(len(self.client.get(EXPORT_URL, {"project": self.project.slug}).json()["projects"]), 1)

    def test_exports_only_project_and_panel_chart_values_with_anonymous_dimensions(self):
        self.grant(self.project, user=self.user)
        self.client.force_login(self.user)
        cover = CoverPage.objects.create(project=self.project, number="PRIVATE-COVER-NUMBER")
        first_panel = Panel.objects.create(project=self.project, name="Private panel title", ata="27")
        second = PanelAtaChapter.objects.create(project=self.project, panel=first_panel, ata="28")
        DocumentStatus.objects.create(project=self.project, value="secret-status", label="Private status title")
        DocumentStatus.objects.filter(project=self.project, value="unknown").update(label="Private unknown title")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, panel=first_panel,
            document_name="PRIVATE-DOCUMENT-TITLE", document_no="PRIVATE-DOCUMENT-NUMBER",
            document_issue="PRIVATE-DOCUMENT-ISSUE", status="secret-status",
            target_date=date(2026, 11, 25), release_date=REPORT_DAY, cat="private-cat",
        )
        pending = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, panel=first_panel, document_name="Pending document",
            target_date=date(2026, 11, 29), revised_target_date=REPORT_DAY, cat="private-cat", moc="Q",
        )
        DocumentPanel.objects.create(document=pending, panel=first_panel)
        DocumentAtaChapter.objects.create(document=pending, panel_chapter=second, ata=second.ata)
        ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Unassigned document")

        with patch("compliance.dashboard_export.timezone.now", return_value=CAPTURED_AT):
            response = self.client.get(EXPORT_URL, {"project": self.project.slug})

        self.assertEqual(response.status_code, 200)
        raw = response.content.decode()
        for private in (
            str(document.pk), f'"{first_panel.pk}"', self.project.slug, self.project.name, cover.number,
            document.document_name, document.document_no, document.document_issue, first_panel.name,
            '"27-00"', '"28-00"', '"Q"', "secret-status",
            "Private status title", "Private unknown title", "private-cat", "risk", "priorities",
            "pending_days", "data_quality", "overdue", "archived", "last_scheduled",
        ):
            self.assertNotIn(private, raw)
        snapshot = response.json()
        self.assertEqual(set(snapshot), {"schema_version", "generated_at", "projects"})
        self.assertEqual(snapshot["schema_version"], 1)
        self.assertEqual(snapshot["generated_at"], CAPTURED_AT.isoformat())
        exported, = snapshot["projects"]
        self.assertEqual(set(exported), {"id", "statuses", "analytics", "panel_groups", "panels"})
        dashboard = build_dashboard(self.project, today=REPORT_DAY)
        analytics = exported["analytics"]
        self.assertEqual(analytics["total"], dashboard["total"])
        self.assertEqual(analytics["cat_counts"], {"cat-01": 2, "unspecified": 1})
        self.assertEqual(analytics["unissued_moc_counts"], {"moc-01": 1, "unspecified": 1})
        self.assertEqual(analytics["publication"]["issued"]["status_counts"], {"status-01": 1})
        self.assertEqual(analytics["chart_status_counts"], {"status-01": 1, "expected": 1, "missing_target": 1})
        self.assertEqual(analytics["timeline"]["today"], [{"x": REPORT_DAY.isoformat(), "y": 2}])
        for key in ("scheduled", "revised_scheduled", "actual"):
            self.assertEqual(
                analytics["timeline"][key],
                [{"x": datetime.strptime(point["x"], "%d.%m.%Y").date().isoformat(), "y": point["y"]}
                 for point in dashboard["timeline"][key]],
            )
        self.assertEqual(analytics["performance"]["actual"], {"filled": 1, "percentage": 33})
        self.assertEqual(set(exported["statuses"]), {"unknown", "status-01"})
        by_ata = [row for row in exported["panels"] if row["panel"] != "unassigned"]
        by_panel, = [row for row in exported["panel_groups"] if row["panel"] != "unassigned"]
        self.assertEqual(by_panel["ata"], ["ata-01", "ata-02"])
        self.assertEqual([row["ata"] for row in by_ata], [["ata-01"], ["ata-02"]])
        self.assertEqual({row["panel"] for row in by_ata}, {by_panel["id"]})
        self.assertEqual(by_panel["analytics"]["total"], 2)
        self.assertEqual([row["analytics"]["total"] for row in by_ata], [1, 1])

    def test_single_project_export_rejects_missing_or_multiple_projects(self):
        self.grant(self.project, user=self.user)
        self.grant(Project.objects.get(slug="aesa"), user=self.user)
        self.client.force_login(self.user)
        cover = CoverPage.objects.create(project=self.project, number="SYNTHETIC-COVER")
        ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Synthetic document")

        for query in ({}, {"project": ["hys", "aesa"]}, {"project": ""}):
            self.assertEqual(self.client.get(EXPORT_URL, query).status_code, 400)
        for slug, expected in (("hys", 1), ("aesa", 0)):
            response = self.client.get(EXPORT_URL, {"project": slug})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                [(row["id"], row["analytics"]["total"]) for row in response.json()["projects"]],
                [("project-01", expected)],
            )
