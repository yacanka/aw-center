"""Validation, project scope and read cost of document tracking preferences."""

from tests.fixtures.workflow import seed_projects
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from orgs.models import Panel, PanelAtaChapter, Person, Project, ProjectRoleAssignment, ResponsibleAssignment

from compliance.models import ComplianceDocument, CoverPage, DocumentAtaChapter, DocumentPanel, TrackingProfile
from compliance.serializers import TrackingProfileSerializer


class TrackingPreferencesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_projects()
        project = Project.objects.get(slug="hys")
        cls.editor = get_user_model().objects.create_user("tracking-editor")
        ProjectRoleAssignment.objects.create(project=project, user=cls.editor, domain="compliance", role="editor")
        cls.panel = Panel.objects.create(project=project, name="Tracking", ata="27")
        cls.document = ComplianceDocument.objects.create(
            project=project, document_name="Tracking", panel=cls.panel,
            cover_page=CoverPage.objects.create(project=project, number="CP-TRACKING"),
        )
        cls.detail = f"/api/projects/hys/compliance-documents/{cls.document.pk}/"
        cls.url = cls.detail + "tracking/"

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.editor)

    def assign(self, key, panel, chapter=None):
        person = Person.objects.create(person_id=key, name=key, email=f"{key}@example.invalid")
        ResponsibleAssignment.objects.create(
            panel=panel, person=person, responsibility_role="AS", ata_chapter=chapter,
        )
        return person

    def test_scope_is_enforced_in_both_modes_with_identical_errors(self):
        other_panel = Panel.objects.create(project=Project.objects.get(slug="aesa"), name="Tracking", ata="27")
        other_chapter = PanelAtaChapter.objects.create(project=self.panel.project, panel=self.panel, ata="29")
        foreign = self.assign("other-project", other_panel)
        unrelated = self.assign("other-chapter", self.panel, other_chapter)
        eligible = self.assign("panel-wide", self.panel)
        for mode in ("automatic", "custom"):
            errors = []
            for pk in (foreign.pk, unrelated.pk, eligible.pk + 1000):
                with self.subTest(mode=mode, pk=pk):
                    response = self.client.put(self.url, {
                        "version": 0, "responsible_mode": mode, "responsible_person_ids": [eligible.pk, pk],
                    }, format="json")
                    self.assertEqual(response.status_code, 400)
                    errors.append(response.data["errors"]["responsible_person_ids"])
            self.assertEqual(len(errors), 3)
            self.assertEqual(errors[0], errors[1])
            self.assertEqual(errors[1], errors[2])
        self.assertFalse(TrackingProfile.objects.exists())

    def test_mode_switch_preserves_valid_ids_and_reads_exclude_obsolete_assignments(self):
        person = self.assign("active", self.panel)
        for version, mode in enumerate(("custom", "automatic", "custom")):
            values = {
                "version": str(version), "responsible_mode": mode, "notification_enabled": True,
                "notification_events": ["due_soon", "overdue", "due_soon"],
            }
            if not version:
                values["responsible_person_ids"] = [person.pk, person.pk]
            response = self.client.put(self.url, values, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["responsible_person_ids"], [person.pk])
            self.assertEqual(response.data["notification_events"], ["due_soon", "overdue"])
        profile = TrackingProfile.objects.get()
        stale = Person.objects.create(person_id="old", name="Old", email="old@example.invalid")
        profile.responsible_people.add(stale)
        response = self.client.get(self.url)
        self.assertEqual(response.data["responsible_person_ids"], [person.pk])
        self.assertEqual(profile.responsible_people.count(), 2)

    def test_invalid_event_payload_does_not_change_tracking(self):
        profile = TrackingProfile.objects.create(document=self.document, notification_events=["overdue"])
        for events in (True, {"overdue": True}, [{}], [[]], [12], ["unknown"], "overdue", None):
            with self.subTest(events=events):
                response = self.client.put(self.url, {"version": 1, "notification_events": events}, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("notification_events", response.data["errors"])
        profile.refresh_from_db()
        self.assertEqual((profile.version, profile.notification_events), (1, ["overdue"]))

    def test_invalid_versions_are_rejected_before_either_write(self):
        profile = TrackingProfile.objects.create(document=self.document)
        for payload in ([], {}, {"version": True}, {"version": 1.7}, {"version": 1.0}, {"version": "1.7"}):
            with self.subTest(payload=payload):
                for response in (
                    self.client.patch(self.detail, payload, format="json"),
                    self.client.put(self.url, payload, format="json"),
                ):
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("version", response.data["errors"])
        profile.refresh_from_db()
        self.document.refresh_from_db()
        self.assertEqual((profile.version, self.document.version), (1, 1))

    def test_validation_queries_are_bounded_and_oversize_lists_fail_before_lookup(self):
        ids = [self.assign(f"person-{index}", self.panel).pk for index in range(100)]
        other_panel = Panel.objects.create(project=self.panel.project, name="Other", ata="28")
        for panel in (self.panel, other_panel):
            chapter = panel.ata_chapters.get()
            DocumentPanel.objects.create(document=self.document, panel=panel)
            DocumentAtaChapter.objects.create(document=self.document, panel_chapter=chapter, ata=chapter.ata)
        counts = []
        for size in (1, 100):
            document = ComplianceDocument.objects.get(pk=self.document.pk)
            serializer = TrackingProfileSerializer(TrackingProfile(document=document), data={
                "responsible_mode": "custom", "responsible_person_ids": ids[:size],
            })
            with CaptureQueriesContext(connection) as queries:
                self.assertTrue(serializer.is_valid(), serializer.errors)
            counts.append(len(queries))
        self.assertEqual(counts[0], counts[1])
        self.assertLessEqual(counts[0], 4)
        serializer = TrackingProfileSerializer(TrackingProfile(document=self.document), data={
            "responsible_person_ids": [*ids, ids[0]],
        })
        with self.assertNumQueries(0):
            self.assertFalse(serializer.is_valid())
        self.assertIn("responsible_person_ids", serializer.errors)
