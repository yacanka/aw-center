"""Private business metadata must not change technical authorization or outputs."""

from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from io import BytesIO
from zipfile import ZipFile

from django.test import TestCase, override_settings
from docx import Document

from tests.fixtures.workflow import CatalogTestMixin
from excel.cover_pages import resolve_project_label, create_cover_page_archive, REQUIRED_COLUMNS
from orgs.models import Project, CatalogSettings
from projects.catalog import save_project, project_data, validate_data
from projects.registry import find_project_by_jira_component, get_project_definition
from rest_framework.exceptions import ValidationError


class PrivateProjectConfigurationTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "work"
        self.project = Project.objects.get(slug="hys")

    def change(self, **kwargs):
        data = validate_data({**project_data(self.project), **kwargs})
        return save_project(data, None, current=self.project, version=self.project.version)

    def test_component_and_alias_do_not_change_capabilities(self):
        self.change(jira_component="Örnek Bileşen", aliases=["ORNEK"])
        for component in (" ÖRNEK BİLEŞEN ", "orneK"):
            definition = find_project_by_jira_component(component)
            self.assertEqual(definition.slug, "hys")
            self.assertEqual(definition.dcc_label, "Example hys")
            self.assertEqual(definition.capabilities, ("certification", "office", "doors", "jira", "docproof", "teamcenter"))
        self.assertIsNone(get_project_definition("hys").jira_component)

    def test_invalid_fields_rejected_before_writing(self):
        for data in ({"aliases": [" piku "]}, {"aliases": [None]}, {"aliases": ["Alias"] * 21},
                     {"aliases": "Alias"}, {"dcc_template_name": "../outside.docx"},
                     {"capabilities": ["admin"]}, {"dcc_controller": "unknown"},
                     {"mail_template_name": "invalid/name"}, {"dcc_label": 42},
                     {"numarator_formats": ["wrong code"]}):
            with self.subTest(data=data), self.assertRaises(ValidationError):
                self.change(**data)
            self.project.refresh_from_db()
            self.assertEqual(self.project.version, 1)
            self.assertEqual(find_project_by_jira_component("HYS").slug, "hys")

    def test_alias_only_works_with_valid_template(self):
        from integrations.jira.services.template_resolver import resolve_dcc_template_path
        self.change(jira_component="", aliases=["Alias"], dcc_template_name="example.docx")
        definition = find_project_by_jira_component("alias")
        self.assertIsNone(find_project_by_jira_component("HYS"))
        template = self.path.with_name("example.docx")
        Document().save(template)
        with patch("integrations.jira.services.template_resolver.TEMPLATE_DIR", template.parent):
            self.assertEqual(resolve_dcc_template_path(definition), template.resolve())

    def test_cover_page_matching_is_external_and_keeps_case_insensitive_contains(self):
        self.assertEqual(resolve_project_label("prefix-example-suffix"), "Example Work Package")
        self.assertEqual(resolve_project_label("OTHER-1"), "Example Project")

    @override_settings(COVER_PAGE_TEMPLATE_PATH="/missing-synthetic-template.docx")
    def test_cover_zip_keeps_first_row_label_for_every_docx(self):
        import pandas as pd
        rows = []
        for number in ("EXAMPLE/001", "OTHER/002"):
            row = {key: "Synthetic" for key in REQUIRED_COLUMNS}
            row["Cover Page Number"] = number
            rows.append(row)
        output = self.path.with_name("covers.zip")
        with patch("excel.cover_pages.update_progress"):
            create_cover_page_archive("synthetic-job", pd.DataFrame(rows), output)
        with ZipFile(output) as archive:
            self.assertEqual(len(archive.namelist()), 2)
            for name in archive.namelist():
                doc = Document(BytesIO(archive.read(name)))
                self.assertEqual(doc.paragraphs[1].text, "Example Work Package")

    def test_custom_docx_uses_private_label_with_xml_escaping_and_stable_filename(self):
        import pandas as pd
        CatalogSettings.objects.update(match_label="Example & Work <Package>")
        template = self.path.with_name("template.docx")
        doc = Document()
        doc.add_paragraph("{{ project_name }}")
        doc.save(template)
        row = {key: "Synthetic" for key in REQUIRED_COLUMNS}
        row["Cover Page Number"] = "EXAMPLE/001"
        output = self.path.with_name("custom-covers.zip")
        with override_settings(COVER_PAGE_TEMPLATE_PATH=template), patch("excel.cover_pages.update_progress"):
            create_cover_page_archive("synthetic-job", pd.DataFrame([row]), output)
        with ZipFile(output) as archive:
            self.assertEqual(archive.namelist(), ["0001-EXAMPLE_001.docx"])
            doc = Document(BytesIO(archive.read(archive.namelist()[0])))
            self.assertEqual(doc.paragraphs[0].text, "Example & Work <Package>")

    def test_multi_component_resolution_reads_one_configuration_snapshot(self):
        from integrations.jira.services.project_resolver import resolve_projects_from_jira_components
        with self.assertNumQueries(3):
            result = resolve_projects_from_jira_components(["HYS", "PIKU", "HYS"])
        self.assertEqual([item.slug for item in result], ["hys", "piku"])
