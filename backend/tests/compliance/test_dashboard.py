"""Regression coverage for project-wide and panel-focused dashboard analytics."""

from tests.fixtures.workflow import CatalogTestMixin
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Panel, PanelAtaChapter, Project, ProjectRoleAssignment

from compliance import dashboard_analytics
from compliance.dashboard import build_dashboard
from compliance.models import ComplianceDocument, CoverPage, DocumentAtaChapter, DocumentPanel, WorkflowEvent


TODAY = date(2026, 7, 22)
DASHBOARD_QUERIES = 6  # Five document/status queries and one project-wide certification target lookup.


class DashboardTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.other_project = Project.objects.get(slug="aesa")
        self.panel = Panel.objects.create(project=self.project, name="Systems", ata="27")
        self.other_panel = Panel.objects.create(project=self.project, name="Avionics", ata="28")
        self.cover = CoverPage.objects.create(project=self.project, number="CP-DASHBOARD")
        self.user = get_user_model().objects.create_user("dashboard-viewer")
        self.client = APIClient()
        self.url = "/api/projects/hys/compliance-documents/dashboard/"

    def document(self, name="Document", events=(), **values):
        document = ComplianceDocument.objects.create(
            project=self.project,
            **{"cover_page": self.cover, "panel": self.panel, "document_name": name, "document_no": name, **values},
        )
        WorkflowEvent.objects.bulk_create([
            WorkflowEvent(
                document=document, sequence=index + 1, status=status,
                effective_date=day, reason="Dashboard fixture", source="import",
            )
            for index, (status, day) in enumerate(events)
        ])
        return document

    def test_invalid_dashboard_page_returns_the_table_recovery_error(self):
        ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="compliance", role="viewer",
        )
        self.client.force_authenticate(self.user)
        self.document(cat="A")
        response = self.client.get(
            "/api/projects/hys/compliance-documents/", {"dashboard_cat": "A", "page": 2, "page_size": 8},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["code"], "NOT_FOUND")
        self.assertEqual(response.data["detail"], "Invalid page.")

    def test_document_list_matches_dashboard_slices_and_scopes(self):
        ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="compliance", role="viewer",
        )
        self.client.force_authenticate(self.user)
        rows = [
            ("Issued", {"status": "authority_review", "release_date": TODAY, "cat": "A"}),
            ("Issued unknown", {"status": "", "release_date": TODAY}),
            ("Delayed", {
                "status": "authority_review", "target_date": TODAY,
                "revised_target_date": date(2026, 7, 21), "cat": " A\u00a0",
            }),
            ("Expected", {
                "target_date": date(2026, 7, 21), "revised_target_date": TODAY,
                "panel": self.other_panel, "cat": "AA",
            }),
            ("Unassigned", {"panel": None, "cat": "\t "}),
            ("Distinct CAT", {"cat": "\ufeffA+", "release_date": TODAY, "status": "constructor"}),
        ]
        ComplianceDocument.objects.bulk_create([
            ComplianceDocument(
                project=self.project, cover_page=self.cover,
                **{"document_name": name, "panel": self.panel, **values},
            )
            for name, values in rows
        ])
        other_cover = CoverPage.objects.create(project=self.other_project, number="CP-OTHER")
        ComplianceDocument.objects.create(
            project=self.other_project, cover_page=other_cover, document_name="Other project", cat="A",
        )
        cases = [
            ({"dashboard_delivery": "issued:authority_review"}, {"Issued"}),
            ({"dashboard_delivery": "issued:unknown"}, {"Issued unknown"}),
            ({"dashboard_delivery": "issued:constructor"}, {"Distinct CAT"}),
            ({"dashboard_delivery": "delayed"}, {"Delayed"}),
            ({"dashboard_delivery": "expected"}, {"Expected"}),
            ({"dashboard_delivery": "missing_target"}, {"Unassigned"}),
            ({"dashboard_cat": "A"}, {"Issued", "Delayed"}),
            ({"dashboard_cat": "A", "dashboard_delivery": "issued"}, {"Issued"}),
            ({"dashboard_cat": "A", "dashboard_delivery": "remaining", "dashboard_panel_id": self.panel.pk},
             {"Delayed"}),
            ({"dashboard_cat": "", "dashboard_delivery": "remaining"}, {"Unassigned"}),
            ({"dashboard_cat": "AA"}, {"Expected"}),
            ({"dashboard_cat": "\ufeffA+"}, {"Distinct CAT"}),
            ({"dashboard_cat": ""}, {"Unassigned", "Issued unknown"}),
            ({"dashboard_cat": "", "dashboard_panel_id": "unassigned"}, {"Unassigned"}),
            ({"dashboard_cat": "A", "dashboard_panel": "Systems"}, {"Issued", "Delayed"}),
            ({"dashboard_cat": "AA", "dashboard_panel_id": self.panel.pk}, set()),
            ({"dashboard_cat": "AA", "dashboard_panel_id": self.other_panel.pk}, {"Expected"}),
        ]
        with patch("compliance.dashboard.timezone.localdate", return_value=TODAY):
            for query, expected in cases:
                with self.subTest(query=query):
                    response = self.client.get(self.url.removesuffix("dashboard/"), query)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual({row["document_name"] for row in response.data["results"]}, expected)
                    self.assertEqual(response.data["count"], len(expected))

    def test_all_risk_rows_and_repaired_quality_counts(self):
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user, domain="compliance", role="editor")
        self.client.force_authenticate(self.user)
        collection = self.url.removesuffix("dashboard/")
        for index in range(27):
            self.document(f"Overdue {index}", status="to_be_issued", target_date=date(2025, 1, 1))
        medium = self.document("Approaching", status="to_be_issued", target_date=TODAY)
        missing = self.document("Unassigned", panel=None)
        self.document("Zero score", status="authority_approved", target_date=date(2027, 1, 1))
        with patch("compliance.dashboard.timezone.localdate", return_value=TODAY):
            page = self.client.get(collection, {"dashboard_risk": "medium", "dashboard_panel_id": self.panel.pk})
            self.assertEqual([row["id"] for row in page.data["results"]], [str(medium.pk)])
            self.assertNotIn(str(medium.pk), [row["document_id"] for row in self.client.get(self.url).data["risk"]["priorities"]])
            risk_url = self.url + "risks/"
            scope = {"panel_id": self.panel.pk, "ata": "27-00"}
            first = self.client.get(risk_url, scope)
            self.assertEqual(first.status_code, 200)
            self.assertEqual((first.data["count"], first.data["page_size"]), (28, 25))
            second = self.client.get(risk_url, {**scope, "page": 2}).data
            self.assertEqual(second["page"], 2)
            self.assertEqual(len(second["results"]), 3)
            self.assertEqual(second["results"][-1]["document_id"], str(medium.pk))
            first_ids = {row["document_id"] for row in first.data["results"]}
            self.assertTrue(first_ids.isdisjoint(row["document_id"] for row in second["results"]))
            filtered = self.client.get(risk_url, {**scope, "level": "medium", "page": 2}).data
            self.assertEqual((filtered["count"], filtered["page"]), (1, 1))
            self.assertEqual(filtered["results"], [second["results"][-1]])
            self.assertEqual(self.client.get(risk_url, {"panel": "Systems", "level": "low"}).data["count"], 0)
            self.assertEqual(self.client.get(risk_url, {"panel_id": "unassigned"}).data["count"], 1)
            self.assertEqual(self.client.get(risk_url, {"level": "invalid"}).status_code, 400)
            self.assertEqual(self.client.get(risk_url.replace("hys", "aesa")).status_code, 403)
            quality = {"dashboard_quality": "missing_panel"}
            self.assertEqual(self.client.get(collection, quality).data["count"], 1)
            self.assertEqual(self.client.get(self.url).data["data_quality"]["missing_panel"], 1)
            edit = self.client.patch(f"{collection}{missing.pk}/", {"panel": self.panel.pk, "version": missing.version}, format="json")
            self.assertEqual(edit.status_code, 200, edit.data)
            self.assertEqual(self.client.get(collection, quality).data["count"], 0)
            self.assertEqual(self.client.get(self.url).data["data_quality"]["missing_panel"], 0)

    def test_document_list_rejects_unknown_dashboard_delivery_bucket(self):
        ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="compliance", role="viewer",
        )
        self.client.force_authenticate(self.user)
        response = self.client.get(
            self.url.removesuffix("dashboard/"), {"dashboard_delivery": "unsupported"},
        )
        self.assertEqual(response.status_code, 400)

    def test_all_rows_are_counted_without_per_document_queries(self):
        ComplianceDocument.objects.bulk_create([
            ComplianceDocument(
                project=self.project, cover_page=self.cover, panel=self.panel,
                document_name=f"Document {index}", status="authority_approved",
            )
            for index in range(205)
        ])
        # Prefetch workflow, panels and chapters in bounded queries, independent of document count.
        with self.assertNumQueries(DASHBOARD_QUERIES):
            summary = build_dashboard(self.project, today=TODAY)

        self.assertEqual(summary["total"], 205)
        self.assertEqual(summary["status_counts"], {"authority_approved": 205})
        self.assertEqual(summary["panels"][0]["analytics"]["total"], 205)
        self.assertEqual(summary["risk"]["at_risk_count"], 205)
        self.assertEqual(len(summary["risk"]["priorities"]), 25)
        self.assertEqual(summary["panel_groups"][0]["analytics"]["risk"], summary["risk"])
        # Missing workflow evidence must not be reported as an actual delivery.
        self.assertEqual(summary["performance"]["actual"]["filled"], 0)

    def test_panel_scopes_share_all_chart_and_risk_inputs(self):
        self.document(
            "Overdue", status="to_be_issued", target_date=date(2026, 7, 1),
            document_no=None,
            events=[("to_be_issued", date(2026, 7, 1))],
        )
        self.document(
            "In review", panel=self.other_panel, status="authority_review",
            target_date=date(2026, 7, 2), release_date=date(2026, 6, 3),
            events=[
                ("to_be_issued", date(2026, 7, 2)),
                ("airworthiness_review", date(2026, 7, 3)),
                ("authority_review", date(2026, 7, 5)),
            ],
        )
        summary = build_dashboard(self.project, today=TODAY)
        panels = {panel["panel_id"]: panel["analytics"] for panel in summary["panels"]}
        overdue = panels[str(self.panel.pk)]
        review = panels[str(self.other_panel.pk)]

        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["status_counts"], {"to_be_issued": 1, "authority_review": 1})
        self.assertEqual(overdue["chart_status_counts"], {"delayed": 1})
        self.assertEqual(overdue["pending_days"], {"ubm": 21, "aw": 0, "authority": 0})
        self.assertEqual(review["pending_days"], {"ubm": 0, "aw": 2, "authority": 17})
        for scope in (summary, overdue, review):
            self.assertNotIn("overdue", scope)
        self.assertEqual(overdue["timeline"]["today"], [{"x": "22.07.2026", "y": 1}])
        self.assertEqual(review["timeline"]["today"], [{"x": "22.07.2026", "y": 0}])
        self.assertEqual(review["performance"]["actual"]["percentage"], 100)
        self.assertEqual(overdue["performance"]["actual"]["percentage"], 0)
        self.assertEqual(overdue["risk"]["priorities"][0]["document_name"], "Overdue")
        self.assertEqual(review["risk"]["priorities"][0]["document_name"], "In review")
        self.assertEqual(summary["pending_days"]["authority"], review["pending_days"]["authority"])

    def test_unassigned_and_other_project_documents_are_isolated(self):
        self.document("Unassigned", panel=None)
        other_cover = CoverPage.objects.create(project=self.other_project, number="CP-OTHER")
        ComplianceDocument.objects.create(
            project=self.other_project, cover_page=other_cover, document_name="Other project",
        )

        summary = build_dashboard(self.project, today=TODAY)

        self.assertEqual(summary["total"], 1)
        self.assertNotIn("archived", summary)
        self.assertEqual(summary["panels"][0]["id"], "unassigned")
        self.assertEqual(summary["data_quality"]["missing_panel"], 1)
        self.assertEqual(summary["data_quality"]["unknown_status"], 1)
        self.assertEqual(summary["risk"]["priorities"][0]["score"], 80)

    def test_named_panel_groups_use_complete_analytics_across_ata_chapters(self):
        self.document(
            "Overdue", status="to_be_issued", target_date=date(2026, 7, 1),
            events=[("to_be_issued", date(2026, 7, 1))],
        )
        approved = self.document(
            "Approved", status="authority_approved",
            target_date=date(2026, 7, 2), release_date=date(2026, 7, 3),
            events=[("authority_approved", date(2026, 7, 3))],
        )
        chapter = PanelAtaChapter.objects.create(project=self.project, panel=self.panel, ata="29")
        DocumentPanel.objects.create(document=approved, panel=self.panel)
        DocumentAtaChapter.objects.create(document=approved, ata=chapter.ata, panel_chapter=chapter)
        with self.assertNumQueries(DASHBOARD_QUERIES):
            summary = build_dashboard(self.project, today=TODAY)

        self.assertEqual(len(summary["panels"]), 2)
        self.assertEqual(len(summary["panel_groups"]), 1)
        group = summary["panel_groups"][0]
        self.assertEqual(group["panel"], "Systems")
        self.assertEqual(group["ata"], "27-00, 29-00")
        self.assertEqual(group["analytics"], {
            key: summary[key] for key in group["analytics"]
        })
        self.assertEqual(group["analytics"]["performance"]["approved"]["percentage"], 50)
        self.assertEqual(group["analytics"]["timeline"]["today"], [{"x": "22.07.2026", "y": 1}])

    def test_panel_counts_use_distinct_names_or_covers_without_merging_blank_covers(self):
        self.document("First", target_date=date(2020, 1, 1))
        self.document("Second")
        self.document("First", document_no="D3", cover_page=CoverPage.objects.create(project=self.project))
        self.document("Fourth", cover_page=CoverPage.objects.create(project=self.project))
        self.document("Other", panel=self.other_panel)
        summary = build_dashboard(self.project, today=date(2026, 1, 1))
        panels = {row["panel"]: row for row in summary["panel_groups"]}
        self.assertEqual(panels["Systems"]["analytics"]["total"], 4)
        self.assertEqual(panels["Systems"]["breakdown_counts"], {
            "document_name": {"delayed": 1, "missing_target": 2},
            "cover_page_no": {"delayed": 1, "missing_target": 2},
        })
        self.assertEqual(panels["Avionics"]["breakdown_counts"]["cover_page_no"], {"missing_target": 1})

    def test_breakdown_selects_least_advanced_issued_status_per_panel(self):
        for i, status in enumerate(("authority_approved", "airworthiness_review", "authority_review")):
            self.document("Report", document_no=f"D{i}", status=status, release_date=date(2025, 1, 1))
        group, = build_dashboard(self.project)["panel_groups"]
        self.assertEqual(group["breakdown_counts"], {
            "document_name": {"airworthiness_review": 1}, "cover_page_no": {"airworthiness_review": 1},
        })

    def test_cover_breakdown_uses_exact_nonblank_active_numbers_for_risks_and_documents(self):
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user, domain="compliance", role="viewer")
        self.client.force_authenticate(self.user)
        number = "CP.+1"
        for name, value in (("First", " CP.+1\u00a0"), ("Second", number), ("Other", "CPx1"), ("Empty", "  ")):
            cover = CoverPage.objects.create(project=self.project, number=value)
            self.document(name, cover_page=cover, cat="X", status="to_be_issued", target_date=date(2020, 1, 1))
        summary = self.client.get(self.url).data
        groups = {row["cover_page_no"]: row["analytics"]["total"] for row in summary["cover_page_groups"]}
        self.assertEqual(groups, {number: 2, "CPx1": 1})
        self.assertEqual(summary["panel_groups"][0]["breakdown_counts"], {
            "document_name": {"delayed": 4}, "cover_page_no": {"delayed": 3},
        })
        collection = self.url.removesuffix("dashboard/")
        documents = self.client.get(collection, {"dashboard_cover_page_no": number, "dashboard_cat": "X"}).data
        risks = self.client.get(self.url + "risks/", {"cover_page_no": number}).data
        for data in (documents, risks):
            self.assertEqual({row["document_name"] for row in data["results"]}, {"First", "Second"})
            self.assertEqual(data["count"], 2)
        for invalid in (" ", "C" * 33):
            self.assertEqual(self.client.get(self.url + "risks/", {"cover_page_no": invalid}).status_code, 400)
            query = {"dashboard_cover_page_no": invalid, "dashboard_cat": "X"}
            self.assertEqual(self.client.get(collection, query).status_code, 400)

    def test_multi_panel_counts_and_same_panel_ata_drilldown(self):
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user, domain="compliance", role="viewer")
        self.client.force_authenticate(self.user)
        doc = self.document("Shared", panel=None, cat="X")
        chapter_only = self.document("Chapter only", panel=None, cat="X")
        no_chapter = self.document("Named panel only", panel=None, cat="X")
        extra = PanelAtaChapter.objects.create(project=self.project, panel=self.panel, ata="29")
        for panel in (self.panel, self.other_panel):
            DocumentPanel.objects.create(document=doc, panel=panel)
        DocumentPanel.objects.create(document=no_chapter, panel=self.panel)
        for chapter in (self.panel.ata_chapters.get(ata="27-00"), extra, self.other_panel.ata_chapters.get()):
            DocumentAtaChapter.objects.create(document=doc, ata=chapter.ata, panel_chapter=chapter)
        for row in (doc, chapter_only):
            DocumentAtaChapter.objects.create(document=row, ata="99-00")

        with patch.object(dashboard_analytics, "assess_document_risk", wraps=dashboard_analytics.assess_document_risk) as assess:
            summary = build_dashboard(self.project, today=TODAY)
        self.assertEqual(summary["total"], 3)
        self.assertEqual(assess.call_count, 3)
        self.assertEqual(summary["data_quality"]["missing_panel"], 1)
        cover, = summary["cover_page_groups"]
        self.assertEqual(cover["analytics"], {key: summary[key] for key in cover["analytics"]})
        self.assertEqual([(row["ata"], row["analytics"]["total"]) for row in summary["unassigned_ata_groups"]],
                         [("99-00", 2)])
        risks = self.client.get(self.url + "risks/", {"panel_id": "unassigned", "ata": "99-00"}).data
        self.assertEqual({row["document_name"] for row in risks["results"]}, {"Shared", "Chapter only"})
        self.assertEqual({r["panel"]: r["analytics"]["total"] for r in summary["panel_groups"]},
                         {"Systems": 2, "Avionics": 1, "Unassigned": 1})
        self.assertEqual({(r["panel"], r["ata"]): r["analytics"]["total"] for r in summary["panels"]},
                         {("Systems", "27-00"): 1, ("Systems", "29-00"): 1, ("Avionics", "28-00"): 1,
                          ("Unassigned", ""): 1})
        for panel, ata, expected in (
            (self.panel.pk, None, {"Shared", "Named panel only"}), (self.other_panel.pk, "28-00", {"Shared"}),
            (self.panel.pk, "28-00", set()), (self.panel.pk, "99-00", set()), ("unassigned", None, {"Chapter only"}),
            ("unassigned", "99-00", {"Shared", "Chapter only"}), ("unassigned", "27-00", set()),
        ):
            with self.subTest(panel=panel, ata=ata):
                query = {"dashboard_panel_id": panel, "dashboard_cat": "X"}
                if ata:
                    query["dashboard_ata"] = ata
                data = self.client.get(self.url.removesuffix("dashboard/"), query).data
                self.assertEqual({row["document_name"] for row in data["results"]}, expected)
                self.assertEqual(data["count"], len(expected))

    def test_named_panel_groups_isolate_other_names_and_unassigned_documents(self):
        self.document("Systems")
        structures = Panel.objects.create(project=self.project, name="Structures", ata="53")
        self.document("Structures", panel=structures)
        self.document("Unassigned", panel=None)
        summary = build_dashboard(self.project, today=TODAY)
        groups = {group["panel"]: group for group in summary["panel_groups"]}
        self.assertEqual(set(groups), {"Systems", "Structures", "Unassigned"})
        self.assertEqual(groups["Unassigned"]["ata"], "")
        for group in groups.values():
            self.assertEqual(group["analytics"]["total"], 1)

    def test_empty_dashboard_is_zero_safe(self):
        summary = build_dashboard(self.project, today=TODAY)
        self.assertEqual(summary["cat_counts"], {})
        self.assertEqual(summary["total"], 0)
        self.assertEqual(summary["panels"], [])
        self.assertEqual(summary["panel_groups"], [])
        self.assertEqual(summary["risk"]["counts"], {"very_high": 0, "high": 0, "medium": 0, "low": 0})
        for metric in summary["performance"].values():
            self.assertEqual(metric, {"filled": 0, "empty": 0, "percentage": 0})

    def test_cat_distribution_preserves_scope_and_counts_missing_values(self):
        self.document("CAT A", cat="A")
        self.document("CAT A second", cat="A", panel=self.other_panel)
        self.document("CAT B", cat="B", panel=self.other_panel)
        self.document("Missing CAT", cat=None)
        self.document("Blank CAT", cat="  ", panel=None)
        other_cover = CoverPage.objects.create(project=self.other_project, number="CP-CAT-OTHER")
        ComplianceDocument.objects.create(
            project=self.other_project, cover_page=other_cover, document_name="Other CAT", cat="C",
        )

        with self.assertNumQueries(DASHBOARD_QUERIES):
            summary = build_dashboard(self.project, today=TODAY)

        self.assertEqual(summary["cat_counts"], {"A": 2, "B": 1, "": 2})
        panels = {panel["panel_id"]: panel["analytics"] for panel in summary["panels"]}
        self.assertEqual(panels[str(self.panel.pk)]["cat_counts"], {"A": 1, "": 1})
        self.assertEqual(panels[str(self.other_panel.pk)]["cat_counts"], {"A": 1, "B": 1})
        groups = {group["panel"]: group["analytics"] for group in summary["panel_groups"]}
        self.assertEqual(groups["Systems"]["cat_counts"], {"A": 1, "": 1})
        self.assertEqual(groups["Unassigned"]["cat_counts"], {"": 1})

    def test_future_targets_and_delivery_dates_do_not_add_elapsed_time(self):
        self.document(
            status="to_be_issued", target_date=date(2026, 8, 1),
            release_date=date(2026, 8, 2),
            events=[("to_be_issued", date(2026, 8, 1))],
        )
        summary = build_dashboard(self.project, today=TODAY)
        self.assertEqual(summary["chart_status_counts"], {"expected": 1})
        self.assertEqual(summary["data_quality"]["future_release"], 1)
        self.assertEqual(summary["pending_days"]["ubm"], 0)
        self.assertEqual(summary["data_quality"]["out_of_order_dates"], 0)
        self.assertIsNone(summary["timeline"]["last_actual"])
        self.assertEqual(summary["timeline"]["actual"], [{"x": "22.07.2026", "y": 1}])
        self.assertEqual(summary["performance"]["actual"]["filled"], 0)

    def test_revised_target_controls_delay_and_scheduled_timeline(self):
        self.document(
            status="to_be_issued",
            target_date=date(2026, 7, 1),
            revised_target_date=date(2026, 8, 1),
        )

        summary = build_dashboard(self.project, today=TODAY)

        self.assertEqual(summary["chart_status_counts"], {"expected": 1})
        self.assertEqual(summary["performance"]["scheduled"]["filled"], 0)

    def test_invalid_event_order_is_reported_without_negative_pending_days(self):
        self.document(
            events=[
                ("airworthiness_review", date(2026, 7, 5)),
                ("authority_review", date(2026, 7, 3)),
            ],
        )
        summary = build_dashboard(self.project, today=TODAY)
        self.assertEqual(summary["data_quality"]["out_of_order_dates"], 1)
        self.assertEqual(summary["pending_days"]["aw"], 0)
        self.assertEqual(summary["pending_days"]["authority"], 19)

    def test_publication_depends_on_delivery_and_groups_unissued_by_current_target(self):
        self.document("Late review", status="authority_review", target_date=date(2026, 7, 1), moc="1")
        self.document("Due today", target_date=TODAY, moc="1")
        self.document("Replanned", target_date=date(2026, 7, 1),
                      revised_target_date=date(2026, 8, 1), moc="2")
        self.document("No target", status="authority_approved", moc=None)
        self.document("Delivered", status="custom_review", release_date=TODAY, moc="3", cat=" A ")
        self.document("Future delivery", status="to_be_issued", release_date=date(2026, 8, 2), cat="A")
        with self.assertNumQueries(DASHBOARD_QUERIES):
            summary = build_dashboard(self.project, today=TODAY)
        self.assertEqual(summary["publication"], {
            "issued": {"total": 1, "status_counts": {"custom_review": 1}, "cat_counts": {"A": 1}},
            "not_issued": {
                "total": 5, "status_counts": {"delayed": 1, "expected": 2, "missing_target": 2},
                "cat_counts": {"": 4, "A": 1},
            },
        })
        self.assertEqual(summary["unissued_moc_counts"], {"1": 2, "2": 1, "": 2})
        self.assertEqual(summary["performance"]["actual"]["filled"], 1)
        self.assertEqual(summary["performance"]["scheduled"]["filled"], 2)
        self.assertEqual(summary["panels"][0]["analytics"]["publication"], summary["publication"])
        self.assertEqual(summary["panel_groups"][0]["analytics"]["publication"], summary["publication"])
        self.assertEqual(summary["panel_groups"][0]["analytics"]["unissued_moc_counts"], summary["unissued_moc_counts"])
        # Dashboard projections must not change canonical workflow status counts.
        self.assertEqual(summary["status_counts"]["authority_review"], 1)

    def test_burndown_separates_original_and_revised_plan_with_fallback(self):
        self.document("Revised", target_date=date(2026, 7, 1),
                      revised_target_date=date(2026, 8, 1), release_date=date(2026, 7, 5))
        self.document("Original", target_date=date(2026, 7, 3))
        summary = build_dashboard(self.project, today=TODAY)
        self.assertEqual(summary["timeline"]["scheduled"], [
            {"x": "01.07.2026", "y": 1}, {"x": "03.07.2026", "y": 0},
        ])
        self.assertEqual(summary["timeline"]["revised_scheduled"], [
            {"x": "03.07.2026", "y": 1}, {"x": "01.08.2026", "y": 0},
        ])
        self.assertEqual(summary["performance"]["scheduled"]["filled"], 1)
        self.assertEqual(summary["timeline"]["today"], [{"x": "22.07.2026", "y": 1}])

    def test_risk_uses_canonical_fields_in_project_ata_and_panel_scopes(self):
        self.document("Replanned", status="authority_approved", target_date=date(2026, 1, 1),
                      revised_target_date=date(2026, 9, 1))
        self.document("Review", status="authority_review", target_date=date(2026, 1, 1),
                      release_date=date(2026, 5, 22))
        self.document("Unknown", status="unknown", target_date=date(2026, 9, 1))
        blank_cover = CoverPage.objects.create(project=self.project, number="")
        self.document("No cover", cover_page=blank_cover, status="authority_approved",
                      target_date=date(2026, 9, 1))
        with self.assertNumQueries(DASHBOARD_QUERIES):
            summary = build_dashboard(self.project, today=TODAY)
        risk = summary["risk"]
        self.assertEqual(risk["counts"], {"very_high": 0, "high": 0, "medium": 1, "low": 3})
        self.assertEqual(risk["at_risk_count"], 3)
        self.assertEqual({item["document_name"]: item["score"] for item in risk["priorities"]},
                         {"Review": 30, "Unknown": 20, "No cover": 20})
        self.assertEqual(summary["panels"][0]["analytics"]["risk"], risk)
        self.assertEqual(summary["panel_groups"][0]["analytics"]["risk"], risk)
        unknown = next(item for item in risk["priorities"] if item["document_name"] == "Unknown")
        self.assertEqual(unknown["signals"][0]["code"], "missing_status")
        self.assertEqual(unknown["status"], "unknown")

    def test_dashboard_preserves_project_authorization_and_response_privacy(self):
        self.document(document_no=None, notes="Internal notes")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="compliance", role="viewer",
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["project"], self.project.slug)
        self.assertEqual(response.data["risk"]["at_risk_count"], 1)
        for private_field in ("notes", "path", "actor_username", "document_no", "workflow_events"):
            self.assertNotIn(f'"{private_field}"', response.content.decode())
        self.assertEqual(
            self.client.get(self.url.replace("hys", "aesa")).status_code, 403,
        )


class DashboardMembershipSliceTests(CatalogTestMixin, TestCase):
    def test_document_list_filters_one_panel_membership(self):
        # The IDs and filter cases mirror ViewerDocuments.ui.test.ts.
        project = Project.objects.get(slug="hys")
        systems = Panel.objects.create(pk=21, project=project, name="Systems", ata="27-00")
        controls = Panel.objects.create(pk=23, project=project, name="Controls", ata="34-00")
        cover = CoverPage.objects.create(project=project, number="CP-MEMBERSHIP")
        multi_panel = ComplianceDocument.objects.create(
            pk="00000000-0000-4000-8000-000000000021",
            project=project, cover_page=cover, document_name="Multi-panel CAT A", cat="A",
        )
        unassigned = ComplianceDocument.objects.create(
            pk="00000000-0000-4000-8000-000000000023",
            project=project, cover_page=cover, document_name="Unassigned CAT", cat=None,
        )
        for panel in (systems, controls):
            DocumentPanel.objects.create(document=multi_panel, panel=panel)
            chapter = panel.ata_chapters.get()
            DocumentAtaChapter.objects.create(document=multi_panel, ata=chapter.ata, panel_chapter=chapter)
        DocumentAtaChapter.objects.create(document=multi_panel, ata="99-00")

        user = get_user_model().objects.create_user("membership-viewer")
        ProjectRoleAssignment.objects.create(project=project, user=user, domain="compliance", role="viewer")
        client = APIClient()
        client.force_authenticate(user)
        controls_cat_a = {"dashboard_cat": "A", "dashboard_panel_id": controls.pk}
        cases = (
            ({}, {str(multi_panel.pk), str(unassigned.pk)}),
            ({"dashboard_cat": ""}, {str(unassigned.pk)}),
            ({"dashboard_cat": "A", "dashboard_panel": "Systems"}, {str(multi_panel.pk)}),
            ({"dashboard_cat": "A", "dashboard_panel": "Hydraulics"}, set()),
            ({**controls_cat_a, "dashboard_panel": "Controls", "dashboard_ata": "34-00"}, {str(multi_panel.pk)}),
            ({**controls_cat_a, "dashboard_panel": "Systems"}, set()),
            ({**controls_cat_a, "dashboard_panel": "Controls", "dashboard_ata": "27-00"}, set()),
            ({"dashboard_cat": "", "dashboard_panel": "Unassigned"}, {str(unassigned.pk)}),
            ({"dashboard_cat": "", "dashboard_panel_id": "unassigned", "dashboard_panel": "Controls"},
             {str(unassigned.pk)}),
            ({"dashboard_cat": "A", "dashboard_panel_id": "unassigned"}, set()),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                response = client.get("/api/projects/hys/compliance-documents/", query)
                self.assertEqual(response.status_code, 200)
                self.assertEqual({row["id"] for row in response.data["results"]}, expected)
                self.assertEqual(response.data["count"], len(expected))
