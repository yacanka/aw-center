"""Rule boundaries, scoped delivery, exports and presentation privacy."""

from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from compliance.models import ComplianceDocument, CoverPage, DocumentStatus
from compliance.quality import RULES, document_quality
from orgs.models import Panel, Person, Project, ProjectRoleAssignment, ResponsibleAssignment


class QualityRulesTests(SimpleTestCase):
    def test_independent_rules_and_unknown_evidence(self):
        today = date(2026, 12, 28)
        valid = dict(status="authority_review", release_date=today, document_no="D",
                     document_issue="A", cover_page_issue="B", document_name="Demo/CA4 Test",
                     moc="4", target_date=today, panel_id=3, ata="01", cover_page_no="CP")

        def issues(events=(), **changes):
            flags = document_quality(valid | changes, events, today)
            self.assertEqual(set(flags), set(RULES))
            return {key for key, flag in flags.items() if flag}

        self.assertEqual(issues(), set())
        self.assertEqual(issues(document_no=" ", document_issue="", cover_page_issue=None, release_date=None),
                         {"missing_document_no", "missing_document_issue", "missing_cover_issue", "missing_release"})
        for status in ("to_be_issued", "in_design", "docproof", "doc_proof"):
            self.assertEqual(issues(status=status, release_date=today + timedelta(days=1)),
                             {"unexpected_release", "future_release"})
        self.assertEqual(issues(moc="5"), {"moc_mismatch"})
        self.assertEqual(issues(document_name="Demo/CAM"), {"cam_single"})
        self.assertEqual(issues(document_name="Demo/CAM", moc="M", moc_values=["4", "6"]), set())
        self.assertEqual(issues(document_name="Demo/CAM", moc="M"), {"unchecked_moc"})
        self.assertEqual(issues(document_name="CAMERA/Camera", moc="9"), set())
        self.assertEqual(issues(target_date=None, revised_target_date=today), set())
        self.assertEqual(issues(status="custom", publication_stage="post", release_date=None), {"missing_release"})
        self.assertEqual(issues([("a", today), ("b", today - timedelta(days=1))],
                                target_date=None, status="unknown", panel_id=None, ata="", cover_page_no=""),
                         {"missing_target", "unknown_status", "missing_panel", "missing_ata",
                          "blank_cover_page", "out_of_order_dates", "unchecked_stage"})


class QualityViewsTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.project = Project.objects.create(name="Project", slug="sample")
        self.project.module_links.create(domain="certification")
        self.project.module_links.create(domain="office")
        self.panel = Panel.objects.create(project=self.project, name="Systems", ata="27")
        self.user = get_user_model().objects.create_user("reader")
        self.grant = ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="compliance", role="viewer",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.root = "/api/projects/sample/compliance-documents/"
        self.cover = CoverPage.objects.create(project=self.project, number="CP", issue="1")
        self.late = ComplianceDocument.objects.create(
            project=self.project, document_name="=TEST/CAM", document_no="D1", panel=self.panel,
            cover_page=self.cover, target_date=self.today - timedelta(days=2), status="docproof",
            release_date=self.today + timedelta(days=1), moc="M", moc_values=["4", "6"],
        )
        self.other = ComplianceDocument.objects.create(
            project=self.project, document_name="Other", panel=self.panel, cover_page=self.cover,
            status="custom", target_date=self.today,
        )
        foreign = Project.objects.create(name="Foreign", slug="foreign")
        foreign.module_links.create(domain="certification")
        foreign.module_links.create(domain="office")
        self.foreign_doc = ComplianceDocument.objects.create(
            project=foreign, document_name="Hidden", cover_page=CoverPage.objects.create(project=foreign),
        )

    def check(self, **data):
        return self.client.post(self.root + "quality/check/", data, format="json")

    def test_office_disabled_keeps_register_and_quality_checks_but_blocks_all_office_files(self):
        self.project.module_links.filter(domain="office").delete()
        self.grant.role = "editor"
        self.grant.save()
        self.assertEqual(self.client.get(self.root).status_code, 200)
        self.assertEqual(self.check().status_code, 200)
        for method, paths in (
            (self.client.get, ("export/", f"{self.late.pk}/cover-page/", "dashboard/presentation/")),
            (self.client.post, ("imports/preview/", "imports/confirm/", "quality/export/")),
        ):
            for path in paths:
                with self.subTest(path=path):
                    response = method(self.root + path)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.data["code"], "PROJECT_FEATURE_DISABLED")

    def test_scopes_counts_delivery_and_download(self):
        result = self.check(scope="project").data
        self.assertEqual((result["checked"], result["affected"]), (2, 1))
        self.assertEqual({r["rule"] for r in result["results"]}, {"unexpected_release", "future_release", "unchecked_stage"})
        subset = self.check(scope="filtered", filters={"moc": ["6"], "dashboard_delivery": "delayed"})
        self.assertEqual(subset.data["checked"], 1)
        self.assertEqual(subset.data["results"][0]["document_id"], str(self.late.pk))
        for ids in ([str(self.foreign_doc.pk)], [str(self.late.pk), str(self.foreign_doc.pk)]):
            self.assertEqual(self.check(scope="selected", ids=ids).status_code, 400)
        self.assertEqual(self.check(scope="selected", ids=[]).status_code, 400)
        self.assertEqual(self.check(scope="filtered", filters={"cat": [None]}).status_code, 400)
        for delivery, count in (("issued", 0), ("remaining", 2), ("all", 2), ("approved", 0), ("delayed", 1)):
            self.assertEqual(self.client.get(self.root, {"dashboard_delivery": delivery}).data["count"], count)
        response = self.client.post(self.root + "quality/export/", {
            "scope": "selected", "ids": [str(self.late.pk)],
        }, format="json")
        book = load_workbook(BytesIO(response.content), read_only=True)
        self.assertEqual(book.sheetnames, ["Summary", "Issues", "Data"])
        self.assertEqual(book["Data"]["D2"].value, "'=TEST/CAM")
        book.close()
        self.late.refresh_from_db()
        self.assertEqual(self.late.version, 1)
        self.assertEqual(self.late.release_date, self.today + timedelta(days=1))
        self.client.force_authenticate(None)
        self.assertEqual(self.check().status_code, 403)

    def test_invalid_filters_cannot_silently_scan_the_whole_project(self):
        for filters in ({"typo": "4"}, {"moc": []}, {"search": " "}, {"dashboard_panel": "Systems"}):
            with self.subTest(filters=filters):
                self.assertEqual(self.check(scope="filtered", filters=filters).status_code, 400)
        self.assertEqual(self.check(scope="filtered", filters={"dashboard_cat": ""}).status_code, 200)

    def test_custom_stage_permissions_and_stale_edit(self):
        status = DocumentStatus.objects.create(project=self.project, value="custom", label="Custom")
        url = self.root + f"statuses/{status.pk}/"
        data = {"previous_stage": "unknown", "publication_stage": "post"}
        self.assertEqual(self.client.patch(url, data, format="json").status_code, 403)
        self.grant.role = "manager"
        self.grant.save()
        response = self.client.patch(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["usage_count"], 1)
        self.assertEqual(self.client.patch(url, data, format="json").status_code, 409)
        self.assertEqual(self.client.get(self.root, {"dashboard_quality": "missing_release"}).data["count"], 1)
        self.assertEqual(self.client.get(self.root+"dashboard/").data["data_quality"]["missing_release"], 1)
        locked = DocumentStatus.objects.create(project=self.project, value="docproof", label="DocProof")
        self.assertEqual(self.client.patch(self.root + f"statuses/{locked.pk}/", data, format="json").status_code, 400)

    def test_presentation_uses_scoped_evidence_and_organization_access(self):
        person = Person.objects.create(name="Example", person_id="contact", email="contact@example.test")
        ResponsibleAssignment.objects.create(project=self.project, panel=self.panel, person=person, responsibility_role="CVE")
        url = self.root + "dashboard/presentation/"
        data = self.client.get(url).data
        self.assertEqual(data["assignments"], [])
        self.assertFalse(data["can_view_assignments"])
        self.assertEqual(data["summary"]["total"], 2)
        self.assertEqual(data["summary"]["unissued_moc_counts"], {"4": 1, "6": 1, "": 1})
        self.assertEqual([item["days"] for item in data["overdue"]], [2])
        self.assertEqual(data["overdue"][0]["panel_ids"], ["panel:Systems"])
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user, domain="organization", role="viewer")
        response = self.client.get(url)
        self.assertEqual(response.data["assignments"], [{"name": "Example", "panel_id": "panel:Systems", "ata": "27-00"}])
        self.assertNotIn(person.email, str(response.data))
        self.assertEqual(self.client.get(url.replace("/sample/", "/foreign/")).status_code, 403)
