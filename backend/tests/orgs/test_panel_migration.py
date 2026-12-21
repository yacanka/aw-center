"""Verify the panel and chapter constraints installed on a new database."""

from tests.fixtures.workflow import CatalogTestMixin
from django.db import IntegrityError, transaction
from django.test import TestCase

from compliance.models import ComplianceDocument, CoverPage

from orgs.models import Panel, PanelAtaChapter, Person, Project, ResponsibleAssignment


class PanelMigrationTests(CatalogTestMixin, TestCase):
    def test_one_panel_supports_panel_wide_and_chapter_assignments(self):
        project = Project.objects.get(slug="hys")
        panel = Panel.objects.create(project=project, name="Flight")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Panel.objects.create(project=project, name=" FLIGHT ")

        person = Person.objects.create(person_id="100001", name="Name", email="p@example.test")
        chapters = [
            PanelAtaChapter.objects.create(project=project, panel=panel, ata=ata)
            for ata in ("27-00", "29-00")
        ]
        for chapter in [None, *chapters]:
            with self.subTest(chapter=chapter):
                scope = dict(panel=panel, person=person, responsibility_role="AS", ata_chapter=chapter)
                ResponsibleAssignment.objects.create(**scope)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    ResponsibleAssignment.objects.create(**scope)
        self.assertEqual(panel.responsible_assignments.count(), 3)
        document = ComplianceDocument.objects.create(
            project=project, panel=panel, document_name="Flight manual",
            cover_page=CoverPage.objects.create(project=project, number="CP"),
        )
        self.assertEqual(document.history.get().panel_id, panel.pk)
