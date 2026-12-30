from tests.fixtures.workflow import CatalogTestMixin
from datetime import date, datetime, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from orgs.models import Panel, PanelAtaChapter, Project, ProjectRoleAssignment
from users.dashboard_role import DASHBOARD_USER_GROUP

from compliance.dashboard import build_dashboard
from compliance.models import ComplianceDocument, CoverPage, DocumentAtaChapter, DocumentPanel, DocumentStatus


EXPORT_URL = "/api/compliance/dashboard/export/"
CAPTURED_AT = datetime(2026, 11, 29, 22, 30, tzinfo=timezone.utc)
REPORT_DAY = date(2026, 11, 30)


class DashboardExportTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("snapshot-viewer")
        self.project = Project.objects.get(slug="hys")

    def grant(self, project, **assignee):
        ProjectRoleAssignment.objects.create(project=project, domain="compliance", role="viewer", **assignee)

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
