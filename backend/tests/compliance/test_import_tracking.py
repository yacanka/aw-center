"""Panel-change eligibility is bounded across groups and re-read on confirmation."""

from tests.fixtures.workflow import CatalogTestMixin
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from orgs.models import Panel, PanelAtaChapter, Person, Project, ResponsibleAssignment
from compliance.imports import execute_source_plan, plan_fingerprint, prepare_tabular_plan
from compliance.models import ComplianceDocument, CoverPage, TrackingProfile
from compliance.services import VersionConflict


class ImportTrackingTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.cover = CoverPage.objects.create(project=self.project, number="C")
        self.panel = Panel.objects.create(project=self.project, name="Systems")
        self.chapter = PanelAtaChapter.objects.create(project=self.project, panel=self.panel, ata="27-00")
        self.user = get_user_model().objects.create_superuser("a10001")
        self.request = SimpleNamespace(user=self.user)
        self.rows = []

    def person(self, identifier, *, chapter=None, email=True):
        person = Person.objects.create(person_id=identifier, name=identifier,
                                       email=f"{identifier}@example.test" if email else "")
        ResponsibleAssignment.objects.create(
            person=person, panel=self.panel, ata_chapter=chapter, responsibility_role="AS",
        )
        return person

    def tracked_document(self, name, *, person=None, ata="27-00", notifications=True):
        doc = ComplianceDocument.objects.create(project=self.project, cover_page=self.cover,
                                                document_name=name, document_no=name)
        profile = TrackingProfile.objects.create(
            document=doc, notification_enabled=notifications,
            responsible_mode=TrackingProfile.ResponsibleMode.CUSTOM if person else TrackingProfile.ResponsibleMode.AUTOMATIC,
        )
        if person:
            profile.responsible_people.add(person)
        self.rows.append((len(self.rows) + 2, {"document_no": name, "document_name": name,
                                             "panel": self.panel.name, "ata": ata}))
        return doc

    def prepare(self, rows, *, lock=False):
        return prepare_tabular_plan(rows, self.project, self.request, mapping={}, lock_existing=lock)

    def test_preview_of_existing_panel_changes_uses_batch_queries(self):
        panelwide = self.person("panel")
        chapter_only = self.person("ata", chapter=self.chapter)
        for i in range(16):
            self.tracked_document(f"Document {i}", person=chapter_only if i % 2 else panelwide)
        with CaptureQueriesContext(connection) as single_queries:
            single = self.prepare(self.rows[:1])
        with CaptureQueriesContext(connection) as bulk_queries:
            bulk = self.prepare(self.rows)
        self.assertEqual(single.errors, ())
        self.assertEqual(bulk.errors, ())
        self.assertEqual(bulk.counts["updated_count"], 16)
        self.assertEqual(len(bulk_queries), len(single_queries))

    def test_exact_chapter_email_and_mode_rules(self):
        chapter_only = self.person("chapter", chapter=self.chapter)
        no_email = self.person("no-email", email=False)
        self.tracked_document("Wrong chapter", person=chapter_only, ata="28")
        self.tracked_document("No email", person=no_email)
        self.tracked_document("No recipients", ata="28")
        self.tracked_document("Notifications off", ata="28", notifications=False)
        self.tracked_document("Allowed chapter", person=chapter_only)
        plan = self.prepare(self.rows)
        self.assertEqual([error["row"] for error in plan.errors], [2, 3, 4])
        self.assertEqual(plan.counts["updated_count"], 2)

    def test_confirm_rechecks_recipient_eligibility(self):
        chapter_only = self.person("recipient", chapter=self.chapter)
        document = self.tracked_document("Changed assignment", person=chapter_only)
        preview = self.prepare(self.rows)
        self.assertEqual(preview.errors, ())
        chapter_only.email = ""
        chapter_only.save(update_fields=["email"])
        with self.assertRaises(VersionConflict):
            execute_source_plan(
                self.project, self.request, plan_fingerprint(preview),
                prepare_locked=lambda: self.prepare(self.rows, lock=True), audit_values={},
            )
        document.refresh_from_db()
        self.assertEqual(document.version, 1)
