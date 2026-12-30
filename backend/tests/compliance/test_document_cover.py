"""The per-document DOCX uses the current saved row and live project access."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from docx import Document
from rest_framework.test import APIClient

from compliance.models import ComplianceDocument, CoverPage
from compliance.panel_assignments import store_panel_data
from orgs.models import CatalogSettings, Panel, Person, Project, ProjectRoleAssignment, ResponsibleAssignment


class DocumentCoverTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(slug="test", name="Sample")
        self.project.module_links.create(domain="certification")
        self.project.module_links.create(domain="office")
        self.user = get_user_model().objects.create_user("viewer")
        self.grant = ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="compliance", role="viewer",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.cover = CoverPage.objects.create(project=self.project, number="CP/001", issue="02")
        self.doc = ComplianceDocument.objects.create(
            project=self.project, cover_page=self.cover, document_name="A & B", document_issue="01",
            document_no="DOC-01", requirements=["REQ-1", "REQ-2"], moc_values=["1", "3"],
        )
        self.url = f"/api/projects/test/compliance-documents/{self.doc.pk}/cover-page/"

    def _upload(self, client, text, version=1):
        template = Document()
        template.add_paragraph(text)
        data = BytesIO()
        template.save(data)
        file = SimpleUploadedFile(
            "cover.docx", data.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        return client.post("/api/projects/management/items/test/cover-template/", {
            "file": file, "version": version,
        }, format="multipart")

    def test_project_template_is_private_versioned_and_used_for_one_project_only(self):
        admin = APIClient()
        admin.force_authenticate(get_user_model().objects.create_superuser("cover-admin"))
        with TemporaryDirectory() as directory, self.settings(
            PRIVATE_MEDIA_ROOT=Path(directory), COVER_PAGE_TEMPLATE_PATH=Path(directory) / "unused.docx",
        ):
            self.assertEqual(self._upload(self.client, "denied").status_code, 403)
            result = self._upload(admin, "Custom {{ technical_document_name }} / {{ unmapped }} / {{ 2+2 }}")
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(result.data["version"], 2)
            self.assertEqual(result.data["cover_template_name"], "cover.docx")
            self.assertNotIn("cover_template_name", self.client.get("/api/projects/").data[0])
            self.assertEqual(self.project.changes.get().action, "cover_template")
            self.assertEqual(self._upload(admin, "stale").status_code, 409)
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(Document(BytesIO(response.content)).paragraphs[0].text,
                             "Custom A & B / {{ unmapped }} / {{ 2+2 }}")
            other = Project.objects.create(slug="other", name="Other")
            for domain in ("certification", "office"):
                other.module_links.create(domain=domain)
            ProjectRoleAssignment.objects.create(project=other, user=self.user, domain="compliance", role="viewer")
            doc = ComplianceDocument.objects.create(
                project=other, cover_page=CoverPage.objects.create(project=other, number="CP/2", issue="01"),
                document_name="Another report",
            )
            response = self.client.get(f"/api/projects/other/compliance-documents/{doc.pk}/cover-page/")
            self.assertEqual(Document(BytesIO(response.content)).paragraphs[0].text, "Compliance Document Cover Page")
            self.assertEqual(self._upload(admin, "{{ bad", version=2).status_code, 400)
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self._upload(admin, "{{ cover_page_number }}", version=2).status_code, 200)
            self.assertEqual(len(list(Path(directory).rglob("*.docx"))), 1)
            self.assertEqual(Document(BytesIO(self.client.get(self.url).content)).paragraphs[0].text, "CP/001")
            Path(self.project.cover_template.source.path).write_bytes(b"tampered")
            self.assertEqual(self.client.get(self.url).data["code"], "COVER_TEMPLATE_UNAVAILABLE")

    def test_template_requires_certification(self):
        self.project.module_links.filter(domain="certification").delete()
        self.client.force_authenticate(get_user_model().objects.create_superuser("cover-admin"))
        self.assertEqual(self._upload(self.client, "inactive").status_code, 400)
        self.assertFalse(self.project.changes.exists())

    def test_returns_just_one_docx_even_when_a_cover_is_shared(self):
        ComplianceDocument.objects.create(
            project=self.project, cover_page=self.cover, document_name="Another report",
        )
        with TemporaryDirectory() as directory, self.settings(COVER_PAGE_TEMPLATE_PATH=Path(directory) / "missing.docx"):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn(".docx", response["Content-Disposition"])
        self.assertIn("wordprocessingml.document", response["Content-Type"])
        table = Document(BytesIO(response.content)).tables[0]
        values = {row.cells[0].text: row.cells[1].text for row in table.rows}
        self.assertEqual(values["Project Name"], "Sample")
        self.assertEqual(values["Cover Page Number"], "CP/001")
        self.assertEqual(values["Cover Page Issue"], "02")
        self.assertEqual(values["Technical Document Name"], "A & B")
        self.assertEqual(values["Technical Document Number"], "DOC-01")
        self.assertEqual(values["Technical Document Issue"], "01")
        self.assertEqual(values["Requirements"], "REQ-1, REQ-2")
        self.assertEqual(values["Moc"], "1, 3")
        self.assertEqual(self.doc.history.count(), 1)
        self.assertEqual(self.cover.history.count(), 1)

    def test_template_uses_catalog_rule_and_scopes_contacts_to_organization_readers(self):
        CatalogSettings.objects.create(pk=1, match_text="CP/", match_label="Matched", default_label="Default")
        panel = Panel.objects.create(project=self.project, name="Systems", ata="24", discipline="Electrical")
        chapter = panel.ata_chapters.get()
        store_panel_data(self.doc, {
            "panel_assignments": [{"panel": panel.pk, "ata_chapters": [chapter.ata]}],
            "unassigned_ata_chapters": ["25"],
        })
        for role, name, specific in [("AS", "Reviewer", False), ("CVE", "Other", False), ("CVE", "Lead", True)]:
            ResponsibleAssignment.objects.create(
                project=self.project, panel=panel if specific else None, ata_chapter=chapter if specific else None,
                person=Person.objects.create(name=name, person_id=name), responsibility_role=role,
            )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.docx"
            template = Document()
            template.add_paragraph(
                "{{ project_name }}|{{ technical_document_name }}|{{ ata_chapter }}|{{ disciplines }}|"
                "{{ as_name }}|{{ cve_name }}"
            )
            template.save(path)
            with self.settings(COVER_PAGE_TEMPLATE_PATH=path):
                private = self.client.get(self.url)
                ProjectRoleAssignment.objects.create(
                    project=self.project, user=self.user, domain="organization", role="viewer",
                )
                visible = self.client.get(self.url)
        prefix = f"Matched|A & B|{chapter.ata}, 25|Electrical|"
        self.assertEqual(Document(BytesIO(private.content)).paragraphs[0].text, prefix + "|")
        self.assertEqual(Document(BytesIO(visible.content)).paragraphs[0].text, prefix + "Reviewer|Lead")

    def test_requires_cover_identity_and_current_project_access(self):
        for number, issue in [("", "01"), ("CP", None)]:
            self.cover.number, self.cover.issue = number, issue
            self.cover.save()
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.data["code"], "COVER_PAGE_INCOMPLETE")
        other = Project.objects.create(slug="other", name="Other")
        other.module_links.create(domain="certification")
        other.module_links.create(domain="office")
        ProjectRoleAssignment.objects.create(project=other, user=self.user, domain="compliance", role="viewer")
        self.assertEqual(self.client.get(self.url.replace("/test/", "/other/")).status_code, 404)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.grant.delete()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 403)
