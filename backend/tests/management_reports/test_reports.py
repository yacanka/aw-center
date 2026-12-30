"""Management report access, snapshot and comparison regression tests."""
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import Mock, patch
from types import ModuleType

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment
from compliance.models import ComplianceDocument, CoverPage, WorkflowEvent
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from management_reports.models import ReportSnapshot
from tests.fixtures.workflow import CatalogTestMixin


class ManagementReportTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("report-owner", is_staff=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.project = Project.objects.get(slug="hys")
        self.grant(self.user, "hys")

    def grant(self, user, slug):
        return ProjectRoleAssignment.objects.create(
            user=user, project=Project.objects.get(slug=slug), domain="compliance", role="viewer",
        )

    def document(self, project_slug="hys", cover_page_no="CP-TEST", status_flow=(), **values):
        from datetime import date

        project = Project.objects.get(slug=project_slug)
        cover, _ = CoverPage.objects.get_or_create(project=project, number=cover_page_no)
        if status_flow:
            values.setdefault("target_date", date.fromisoformat(status_flow[0]["date"]))
            values.setdefault("status", status_flow[-1]["status"])
            if values["status"] == "authority_approved":
                values.setdefault("release_date", date.fromisoformat(status_flow[-1]["date"]))
        document = ComplianceDocument.objects.create(project=project, cover_page=cover, **values)
        WorkflowEvent.objects.bulk_create([
            WorkflowEvent(document=document, sequence=index + 1, status=entry["status"],
                          effective_date=entry["date"], reason="Report fixture", source="import")
            for index, entry in enumerate(status_flow)
        ])
        return document

    def create_report(self, **overrides):
        data = {"project_slugs": ["hys"], "title": "Weekly", "management_note": "Decision request"}
        data.update(overrides)
        return self.client.post("/api/management-reports/reports/", data, format="json")

    def test_lost_response_reuses_one_capture_but_new_operation_is_distinct(self):
        from uuid import uuid4
        route = "/api/management-reports/reports/"
        data = {"project_slugs": ["hys"], "title": "Weekly"}
        key = str(uuid4())
        def submit(key, body):
            return self.client.post(route, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
        first = submit(key, data)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(submit(key, data).data["report"]["id"], first.data["report"]["id"])
        self.assertEqual(submit(key, {**data, "title": "Different"}).status_code, 409)
        self.assertNotEqual(submit(str(uuid4()), data).data["report"]["id"], first.data["report"]["id"])

    def test_project_access_alone_cannot_read_or_capture_reports(self):
        report_id = self.create_report().data["report"]["id"]
        self.user.is_staff = False
        self.user.save(update_fields=["is_staff"])
        for suffix in ("options/", "overview/?projects=hys", "reports/",
                       f"reports/{report_id}/", f"reports/{report_id}/pdf/"):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.client.get("/api/management-reports/" + suffix).status_code, 403)
        self.assertEqual(self.create_report().status_code, 403)
        self.assertEqual(ReportSnapshot.objects.count(), 1)

    def test_authentication_and_authorized_options(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get("/api/management-reports/options/").status_code, (401, 403))
        self.client.force_authenticate(self.user)
        projects = self.client.get("/api/management-reports/options/").data["projects"]
        self.assertEqual([item["slug"] for item in projects], ["hys"])
        self.assertEqual(set(projects[0]), {"slug", "display_name"})

    def test_validates_scope_and_rejects_server_controlled_fields(self):
        for scope in ([], ["hys", "hys"], ["unknown"], ["hurkus"], ["hys"] * 100):
            self.assertEqual(self.create_report(project_slugs=scope).status_code, 400)
        self.assertEqual(self.create_report(project_slugs=["mmu"]).status_code, 403)
        for field in ("payload", "captured_at", "owner", "totals", "schema_version"):
            self.assertEqual(self.create_report(**{field: "injected"}).status_code, 400)
        self.assertEqual(self.create_report(title="x" * 121).status_code, 400)
        self.assertEqual(self.create_report(management_note="x" * 2001).status_code, 400)

    def test_two_authorized_projects_cannot_be_combined_in_one_report(self):
        self.grant(self.user, "mmu")
        self.assertEqual(self.create_report(project_slugs=["hys", "mmu"]).status_code, 400)
        for endpoint in ("overview", "reports"):
            for query in ("projects=hys,mmu", "projects=hys&projects=mmu"):
                with self.subTest(endpoint=endpoint, query=query):
                    response = self.client.get(f"/api/management-reports/{endpoint}/?{query}")
                    self.assertEqual(response.status_code, 400)
        self.assertFalse(ReportSnapshot.objects.exists())

    def test_turning_off_certification_hides_captures_and_disallows_new_ones(self):
        report = self.create_report().data["report"]
        self.project.module_links.filter(domain="certification").delete()
        base = "/api/management-reports/"
        self.assertEqual(self.client.get(base + "options/").data["projects"], [])
        self.assertEqual(self.client.get(base + "reports/").data["count"], 0)
        self.assertEqual(self.create_report().status_code, 400)
        for suffix in ("overview/?projects=hys", f'reports/{report["id"]}/', f'reports/{report["id"]}/pdf/'):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.client.get(base + suffix).status_code, 400)
        self.assertEqual(ReportSnapshot.objects.count(), 1)

    def test_single_project_totals_snapshot_immutability_and_priority_context(self):
        self.grant(self.user, "mmu")
        self.document(document_name="Approved", cover_page_no="CP-1", status_flow=[
            {"status": "to_be_issued", "date": "2020-01-01"},
            {"status": "authority_approved", "date": "2020-01-02"},
        ])
        for index in range(3):
            self.document(document_name=f"Pending {index}", cover_page_no=f"CP-P-{index}",
                status_flow=[{"status": "to_be_issued", "date": "2020-01-01"}])
        self.document(project_slug="mmu", document_name="Other project")
        response = self.create_report()
        self.assertEqual(response.status_code, 201, response.data)
        report = response.data["report"]
        self.assertEqual(report["project_slugs"], ["hys"])
        self.assertEqual({item["project_slug"] for item in report["priorities"]}, {"hys"})
        self.assertEqual(report["totals"]["document_count"], 4)
        self.assertEqual(report["totals"]["approval_percentage"], 25.0)
        self.assertEqual(report["totals"]["issued_count"], 1)
        self.assertEqual(report["totals"]["schedule_variance"], -3)
        self.assertTrue(report["priorities"])
        self.assertIn("document_name", report["priorities"][0])
        self.assertNotIn("name", report["priorities"][0])
        self.assertTrue(report["priorities"][0]["decision_reference"])
        self.assertNotIn("owner", report["priorities"][0])
        self.assertNotIn("next_action_due_date", report["priorities"][0])
        self.document(document_name="Added later", cover_page_no="CP-2")
        detail = self.client.get(f'/api/management-reports/reports/{report["id"]}/')
        self.assertEqual(detail.data["report"]["totals"], report["totals"])
        self.assertEqual(self.client.patch(f'/api/management-reports/reports/{report["id"]}/', {}, format="json").status_code, 405)

    def test_empty_overview_and_missing_baseline(self):
        response = self.client.get("/api/management-reports/overview/", {"projects": "hys"})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["report"]["id"])
        self.assertEqual(response.data["report"]["totals"]["approval_percentage"], 0)
        self.assertEqual(response.data["comparison"], {"available": False, "baseline": None, "elapsed_days": None, "deltas": None})

    def test_saved_legacy_document_reference_is_projected_without_changing_snapshot(self):
        from io import BytesIO

        from pypdf import PdfReader

        self.document(document_name="Legacy priority document", status_flow=[{
            "status": "to_be_issued", "date": "2020-01-01",
        }])
        response = self.create_report()
        self.assertEqual(response.status_code, 201, response.data)
        snapshot = ReportSnapshot.objects.get(pk=response.data["report"]["id"])
        prior_payload = snapshot.payload
        for item in prior_payload["priorities"]:
            item["name"] = item.pop("document_name")
        ReportSnapshot.objects.filter(pk=snapshot.pk).update(payload=prior_payload)

        url = f"/api/management-reports/reports/{snapshot.pk}/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.data)
        priority = response.data["report"]["priorities"][0]
        self.assertEqual(priority["document_name"], "Legacy priority document")
        self.assertNotIn("name", priority)

        pdf = self.client.get(f"{url}pdf/")
        self.assertEqual(pdf.status_code, 200)
        text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
        self.assertIn("Legacy priority document", text)
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.payload, prior_payload)

    def test_owner_isolation_and_revoked_permissions_for_every_read(self):
        report_id = self.create_report().data["report"]["id"]
        other = get_user_model().objects.create_user("another-owner", is_staff=True)
        self.grant(other, "hys")
        self.client.force_authenticate(other)
        for suffix in ("", "pdf/"):
            self.assertEqual(self.client.get(f"/api/management-reports/reports/{report_id}/{suffix}").status_code, 404)
        self.assertEqual(self.client.get("/api/management-reports/reports/").data["count"], 0)
        ProjectRoleAssignment.objects.filter(user=self.user).delete()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        for suffix in ("", "pdf/"):
            self.assertEqual(self.client.get(f"/api/management-reports/reports/{report_id}/{suffix}").status_code, 403)
        self.assertEqual(self.client.get("/api/management-reports/reports/").data["count"], 0)

    def test_previous_calendar_week_and_explicit_baseline_validation(self):
        monday = datetime(2026, 10, 26, 12, tzinfo=dt_timezone.utc)
        with patch("management_reports.services.timezone.now", return_value=monday - timedelta(days=8)):
            too_old = self.create_report().data["report"]["id"]
        with patch("management_reports.services.timezone.now", return_value=monday - timedelta(days=1)):
            previous = self.create_report().data["report"]["id"]
        with patch("management_reports.services.timezone.now", return_value=monday):
            current = self.create_report().data
        self.assertEqual(current["comparison"]["baseline"]["id"], previous)
        current_id = current["report"]["id"]
        explicit = self.client.get(f"/api/management-reports/reports/{current_id}/", {"baseline": too_old})
        self.assertEqual(explicit.status_code, 200)
        self.assertEqual(explicit.data["comparison"]["baseline"]["id"], too_old)
        self.assertEqual(explicit.data["comparison"]["deltas"]["document_count"], 0)
        self.assertEqual(self.client.get(f"/api/management-reports/reports/{previous}/", {"baseline": current_id}).status_code, 400)
        ReportSnapshot.objects.filter(pk=too_old).update(schema_version=1)
        self.assertEqual(self.client.get(f"/api/management-reports/reports/{current_id}/", {"baseline": too_old}).status_code, 400)
        self.assertEqual(self.client.get(f"/api/management-reports/reports/{current_id}/", {"baseline": "invalid"}).status_code, 400)

    def test_pagination_scope_and_pdf_delegation(self):
        first = self.create_report().data["report"]
        snapshot = ReportSnapshot.objects.get(pk=first["id"])
        ReportSnapshot.objects.bulk_create([ReportSnapshot(owner=self.user, project_slugs=snapshot.project_slugs,
            scope_key=snapshot.scope_key, captured_at=snapshot.captured_at, week_start=snapshot.week_start,
            payload=snapshot.payload) for _ in range(20)])
        listing = self.client.get("/api/management-reports/reports/")
        self.assertEqual(listing.data["count"], 21)
        self.assertEqual(len(listing.data["results"]), 20)
        self.assertIsNotNone(listing.data["next"])
        self.assertEqual(self.client.get("/api/management-reports/reports/", {"projects": "mmu"}).status_code, 403)
        pdf_module = ModuleType("management_reports.pdf")
        builder = pdf_module.build_report_pdf = Mock(return_value=b"%PDF-example")
        with patch.dict("sys.modules", {"management_reports.pdf": pdf_module}):
            pdf = self.client.get(f'/api/management-reports/reports/{first["id"]}/pdf/')
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertEqual(pdf.content, b"%PDF-example")
        self.assertEqual(builder.call_args.args[0]["id"], first["id"])

    def test_baseline_search_across_history_and_expected_capture_week(self):
        previous_date = datetime(2026, 10, 19, 15, tzinfo=dt_timezone.utc)
        with patch("management_reports.services.timezone.now", return_value=previous_date):
            old = self.create_report(title="Archive candidate").data["report"]
        current = self.create_report(title="Current").data["report"]
        route = "/api/management-reports/reports/"
        for term in ("candidate", "19.10.2026"):
            page = self.client.get(route, {"compatible_with": current["id"], "search": term})
            self.assertEqual([item["id"] for item in page.data["results"]], [old["id"]])
        comparison = self.client.get(route + current["id"] + "/", {"baseline": old["id"]})
        self.assertEqual(comparison.data["comparison"]["project_deltas"][0]["document_count"], 0)
        schedule = self.client.get("/api/management-reports/overview/", {"projects": "hys"})
        self.assertIsNotNone(schedule.data["capture_schedule"]["latest"])

    def test_evidence_packet_uses_captured_decision_reference_only(self):
        from io import BytesIO
        from pypdf import PdfReader
        doc = self.document(document_name="Synthetic risk", status_flow=[
            {"status": "authority_review", "date": "2020-01-01"}])
        report = self.create_report().data["report"]
        reference = str(doc.workflow_events.get().pk)
        self.assertEqual(report["priorities"][0]["decision_reference"], reference)
        path = f'/api/management-reports/reports/{report["id"]}/pdf/'
        pdf = self.client.get(path, {"risk": str(doc.pk)})
        self.assertEqual(pdf.status_code, 200)
        self.assertIn(reference, "".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages))
        self.assertEqual(self.client.get(path, {"risk": "another-document"}).status_code, 400)
        ProjectRoleAssignment.objects.filter(user=self.user).delete()
        self.assertEqual(self.client.get(path, {"risk": str(doc.pk)}).status_code, 403)

    def test_default_baseline_is_only_previous_week_and_latest_matching_capture(self):
        monday = datetime(2026, 10, 26, 12, tzinfo=dt_timezone.utc)
        with patch("management_reports.services.timezone.now", return_value=monday - timedelta(days=8)):
            self.create_report()
        with patch("management_reports.services.timezone.now", return_value=monday):
            self.assertFalse(self.create_report().data["comparison"]["available"])
        with patch("management_reports.services.timezone.now", return_value=monday - timedelta(days=4)):
            self.create_report()
        with patch("management_reports.services.timezone.now", return_value=monday - timedelta(days=1)):
            latest_previous = self.create_report().data["report"]["id"]
        with patch("management_reports.services.timezone.now", return_value=monday + timedelta(days=2)):
            report = self.create_report().data
        self.assertEqual(report["comparison"]["baseline"]["id"], latest_previous)
        self.assertEqual(report["report"]["week_start"], "2026-10-26")

    def test_baseline_scope_ownership_and_revoked_scope_are_rejected(self):
        self.grant(self.user, "mmu")
        baseline = self.create_report(project_slugs=["mmu"]).data["report"]
        current = self.create_report().data["report"]
        url = f'/api/management-reports/reports/{current["id"]}/'
        self.assertEqual(self.client.get(url, {"baseline": baseline["id"]}).status_code, 400)
        other = get_user_model().objects.create_user("baseline-other-owner")
        ReportSnapshot.objects.filter(pk=baseline["id"]).update(owner=other)
        self.assertEqual(self.client.get(url, {"baseline": baseline["id"]}).status_code, 404)
        ReportSnapshot.objects.filter(pk=baseline["id"]).update(owner=self.user)
        ProjectRoleAssignment.objects.filter(user=self.user, project__slug="mmu").delete()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(url, {"baseline": baseline["id"]}).status_code, 403)
        self.assertEqual(self.client.get("/api/management-reports/reports/").data["count"], 1)

    def test_week_boundary_uses_local_monday_not_utc_sunday(self):
        # Istanbul's Monday begins while UTC is still Sunday.
        instant = datetime(2026, 10, 25, 22, 30, tzinfo=dt_timezone.utc)
        with self.settings(TIME_ZONE="Europe/Istanbul"):
            with patch("management_reports.services.timezone.now", return_value=instant):
                response = self.create_report()
        self.assertEqual(response.data["report"]["week_start"], "2026-10-26")

    def test_api_error_contract_and_empty_scope_do_not_save_reports(self):
        response = self.create_report(project_slugs=[])
        self.assertEqual(response.status_code, 400)
        self.assertIn("code", response.data)
        self.assertIn("detail", response.data)
        self.assertIn("request_id", response.data)
        self.assertEqual(ReportSnapshot.objects.count(), 0)
        for query in ({}, {"projects": "hys,"}, {"projects": "hys,hys"}):
            self.assertEqual(self.client.get("/api/management-reports/overview/", query).status_code, 400)

    def test_real_pdf_download_has_report_content_and_access_is_rechecked(self):
        from io import BytesIO
        from pypdf import PdfReader

        report = self.create_report(title="Yönetim Özeti", management_note="Türkçe karar isteği").data["report"]
        url = f'/api/management-reports/reports/{report["id"]}/pdf/'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)
        self.assertIn("Yönetim Özeti", text)
        self.assertIn("Türkçe karar isteği", text)
        other = get_user_model().objects.create_user("pdf-other-owner", is_staff=True)
        self.grant(other, "hys")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        ProjectRoleAssignment.objects.filter(user=self.user).delete()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_priority_document_disappearing_during_capture_does_not_break_report(self):
        from compliance.dashboard import build_dashboard

        document = self.document(document_name="Concurrent", cover_page_no="CP-CONCURRENT",
            status_flow=[{"status": "to_be_issued", "date": "2020-01-01"}])
        dashboard = build_dashboard(self.project)
        document.delete()
        with patch("management_reports.services.build_dashboard", return_value=dashboard):
            response = self.client.get("/api/management-reports/overview/", {"projects": "hys"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["report"]["priorities"], [])

    def test_capture_rolls_back_when_envelope_cannot_be_built(self):
        from rest_framework.exceptions import ValidationError

        with patch("management_reports.views.compare_report", side_effect=ValidationError("Comparison failed")):
            response = self.create_report()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ReportSnapshot.objects.count(), 0)

    def test_group_roles_enabled_projects_and_business_names(self):
        group = Group.objects.create(name="report-viewers")
        self.user.groups.add(group)
        project = Project.objects.get(slug="mmu")
        project.name = "Portfolio display name"
        project.save(update_fields=["name"])
        ProjectRoleAssignment.objects.create(group=group, project=project, domain="compliance", role="viewer")
        options = self.client.get("/api/management-reports/options/").data["projects"]
        self.assertIn({"slug": "mmu", "display_name": "Portfolio display name"}, options)
        report_id = self.create_report(project_slugs=["mmu"]).data["report"]["id"]
        project.enabled = False
        project.save(update_fields=["enabled"])
        self.assertEqual(self.client.get(f"/api/management-reports/reports/{report_id}/").status_code, 400)
        self.assertEqual(self.client.get("/api/management-reports/reports/").data["count"], 0)

    def test_full_catalog_capture_is_rejected_and_history_query_is_bounded(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        options = self.client.get("/api/management-reports/options/").data["projects"]
        slugs = [item["slug"] for item in options]
        self.assertGreater(len(slugs), 8)
        self.assertEqual(self.create_report(project_slugs=slugs).status_code, 400)
        response = self.create_report(project_slugs=[slugs[0]])
        self.assertEqual(response.status_code, 201, response.data)
        with CaptureQueriesContext(connection) as queries:
            history = self.client.get("/api/management-reports/reports/")
        self.assertEqual(history.data["count"], 1)
        self.assertLess(len(queries), 8)
        self.assertLess(max(len(item["sql"]) for item in queries), 10000)

    def test_metrics_exclude_assignments_deleted_and_other_project_documents(self):
        self.document(document_name="Active")
        self.document(document_name="Approved", status_flow=[{"status": "authority_approved", "date": "2020-01-01"}])
        self.document(document_name="Removed").delete()
        self.document(project_slug="mmu", document_name="Other")
        overview = self.client.get("/api/management-reports/overview/", {"projects": "hys"})
        totals = overview.data["report"]["totals"]
        self.assertEqual(totals["document_count"], 2)
        self.assertEqual(totals["approval_percentage"], 50.0)
        self.assertEqual(set(totals), {
            "document_count", "issued_count", "approved_count", "approval_percentage",
            "scheduled_count", "schedule_variance", "high_risk_count", "data_quality_issue_count",
        })
        project, = overview.data["report"]["projects"]
        self.assertEqual(set(project), {"slug", "display_name", *totals})

    def test_session_capture_requires_csrf_and_has_no_legacy_route(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        data = {"project_slugs": ["hys"], "title": "Weekly"}
        self.assertEqual(client.post("/api/management-reports/reports/", data, format="json").status_code, 403)
        client.cookies["csrftoken"] = "a" * 32
        response = client.post("/api/management-reports/reports/", data, format="json", HTTP_X_CSRFTOKEN="a" * 32)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(client.get("/management-reports/options/").status_code, 404)
