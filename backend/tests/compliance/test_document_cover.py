"""The per-document DOCX uses the current saved row and live project access."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.test import TestCase
from docx import Document
from rest_framework.test import APIClient

from compliance.models import ComplianceDocument, CoverPage
from compliance.panel_assignments import store_panel_data
from orgs.models import CatalogSettings, Panel, Person, Project, ProjectRoleAssignment, ResponsibleAssignment


class DocumentCoverTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(slug="test", name="Sample")
        self.project.module_links.create(domain="compliance")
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
        self.project.module_links.create(domain="organization")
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
        other.module_links.create(domain="compliance")
        ProjectRoleAssignment.objects.create(project=other, user=self.user, domain="compliance", role="viewer")
        self.assertEqual(self.client.get(self.url.replace("/test/", "/other/")).status_code, 404)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.grant.delete()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 403)
