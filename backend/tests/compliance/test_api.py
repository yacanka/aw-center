"""Acceptance tests for the canonical compliance aggregate."""

from tests.fixtures.workflow import CatalogTestMixin
from datetime import date
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from orgs.models import (
    Panel,
    Person,
    Project,
    ProjectRoleAssignment,
    ResponsibleAssignment,
)

from compliance.models import (
    ComplianceDocument,
    DocumentStatus,
    CoverPage,
    NotificationPolicy,
    ReviewTask,
    TrackingProfile,
    WorkflowEvent,
)


class ComplianceApiTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        for value in ("to_be_issued", "authority_review"):
            DocumentStatus.objects.get_or_create(project=self.project, value=value,
                                                defaults={"label": value.replace("_", " ")})
        self.panel = Panel.objects.create(
            project=self.project,
            name="Flight",
            discipline="Systems",
            ata="27-00",
        )
        self.viewer = get_user_model().objects.create_user("viewer", password="safe-pass")
        self.editor = get_user_model().objects.create_user("editor", password="safe-pass")
        self.manager = get_user_model().objects.create_user("manager", password="safe-pass")
        self.assignee = get_user_model().objects.create_user("assignee", password="safe-pass")
        for user, role in (
            (self.viewer, ProjectRoleAssignment.Role.VIEWER),
            (self.editor, ProjectRoleAssignment.Role.EDITOR),
            (self.manager, ProjectRoleAssignment.Role.MANAGER),
            (self.assignee, ProjectRoleAssignment.Role.VIEWER),
        ):
            ProjectRoleAssignment.objects.create(
                project=self.project,
                domain=ProjectRoleAssignment.Domain.COMPLIANCE,
                role=role,
                user=user,
            )
        self.client = APIClient()

    @property
    def collection_url(self):
        return "/api/projects/hys/compliance-documents/"

    def create_document(self, *, owner=None):
        cover = CoverPage.objects.create(
            project=self.project,
            number="CP-001",
            issue="A",
        )
        return ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=cover,
            document_name="Flight Controls Compliance",
            document_no="TD-001",
            owner=owner or self.editor,
        )

    def test_viewer_cannot_create_but_editor_can(self):
        payload = {
            "panel": self.panel.pk,
            "cover_page": {"number": "CP-API", "issue": "A"},
            "document_name": "API-created document",
            "document_no": "TD-API",
        }
        self.client.force_authenticate(self.viewer)
        rejected = self.client.post(self.collection_url, payload, format="json")

        self.client.force_authenticate(self.editor)
        accepted = self.client.post(self.collection_url, payload, format="json")

        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(accepted.status_code, 201)
        self.assertEqual(accepted.data["version"], 1)
        self.assertEqual(accepted.data["project_slug"], "hys")
        self.assertEqual(accepted.data["panel"], self.panel.pk)
        self.assertEqual(accepted.data["panel_name"], self.panel.name)

    def test_cat_accepts_free_text_and_preserves_optional_values(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        for value in ("Custom cat", "1", "not_retained", "", None):
            with self.subTest(cat=value):
                response = self.client.patch(
                    f"{self.collection_url}{document.pk}/",
                    {"version": document.version, "cat": value},
                    format="json",
                )
                self.assertEqual(response.status_code, 200, response.data)
                document.refresh_from_db()
                self.assertEqual(document.cat, value)

    def test_cat_supports_free_text_filtering(self):
        document = self.create_document()
        document.cat = "Custom cat"
        document.save()
        self.client.force_authenticate(self.viewer)
        response = self.client.get(self.collection_url, {"cat": "custom"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["cat"], "Custom cat")

    def test_cat_rejects_text_longer_than_field_limit(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        response = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {"version": document.version, "cat": "x" * 13},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        document.refresh_from_db()
        self.assertIsNone(document.cat)

    def test_optimistic_update_rejects_stale_version(self):
        document = self.create_document()
        url = f"{self.collection_url}{document.pk}/"
        self.client.force_authenticate(self.editor)

        updated = self.client.patch(
            url,
            {"version": 1, "notes": "Current value"},
            format="json",
        )
        stale = self.client.patch(
            url,
            {"version": 1, "notes": "Stale value"},
            format="json",
        )

        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["version"], 2)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.data["code"], "VERSION_CONFLICT")
        document.refresh_from_db()
        self.assertEqual(document.notes, "Current value")

    def test_noop_document_update_does_not_advance_version(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)

        response = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {"version": document.version, "document_name": document.document_name},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], document.version)

    def test_shared_cover_page_issue_has_an_independent_optimistic_version(self):
        first = self.create_document()
        second = ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=first.cover_page,
            document_name="Second shared-cover document",
            document_no="TD-SHARED",
        )
        self.client.force_authenticate(self.editor)

        changed = self.client.patch(
            f"{self.collection_url}{first.pk}/",
            {
                "version": first.version,
                "cover_page": {
                    "number": first.cover_page.number,
                    "issue": "B",
                    "version": first.cover_page.version,
                },
            },
            format="json",
        )
        second.refresh_from_db()
        stale = self.client.patch(
            f"{self.collection_url}{second.pk}/",
            {
                "version": second.version,
                "cover_page": {
                    "number": first.cover_page.number,
                    "issue": "C",
                    "version": 1,
                },
            },
            format="json",
        )

        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.data["cover_page"]["issue"], "B")
        self.assertEqual(changed.data["cover_page"]["version"], 2)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.data["code"], "COVER_PAGE_VERSION_CONFLICT")

    def test_table_filters_and_ordering_are_applied_by_the_server(self):
        document = self.create_document()
        ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=document.cover_page,
            document_name="Alpha secondary document",
            document_no="TD-002",
        )
        self.client.force_authenticate(self.viewer)

        filtered = self.client.get(self.collection_url, {"document_name": "secondary"})
        ordered = self.client.get(self.collection_url, {"ordering": "document_name"})
        invalid = self.client.get(self.collection_url, {"ordering": "owner"})
        invalid_panel = self.client.get(self.collection_url, {"panel": "not-an-id"})
        invalid_archive = self.client.get(self.collection_url, {"archived": "sometimes"})
        created_today = self.client.get(
            self.collection_url,
            {"created_at": timezone.localdate(document.created_at).isoformat()},
        )

        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data["count"], 1)
        self.assertEqual(filtered.data["results"][0]["document_name"], "Alpha secondary document")
        self.assertEqual(ordered.status_code, 200)
        self.assertEqual(
            [row["document_name"] for row in ordered.data["results"]],
            ["Alpha secondary document", "Flight Controls Compliance"],
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid_panel.status_code, 400)
        self.assertEqual(invalid_archive.status_code, 400)
        self.assertEqual(created_today.data["count"], 2)

    def test_field_contract_reports_real_filter_and_sort_capabilities(self):
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}fields/")

        fields = {field["key"]: field for field in response.data["fields"]}
        self.assertEqual(response.data["schema_version"], 5)
        self.assertEqual(fields["document_name"]["filter_kind"], "text")
        self.assertTrue(fields["document_name"]["sortable"])
        self.assertEqual(fields["panel"]["option_source"], "panels")
        self.assertTrue(fields["status"]["choices"])
        self.assertEqual(fields["cat"]["filter_kind"], "text")
        self.assertEqual(fields["cat"]["choices"], [])
        self.assertEqual(fields["revised_target_date"]["filter_kind"], "date")
        self.assertTrue(fields["revised_target_date"]["sortable"])
        self.assertFalse(fields["revised_target_date"]["read_only"])

    def test_all_three_dates_can_be_saved_and_filtered_independently(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        response = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {
                "version": document.version,
                "target_date": "2026-09-20",
                "revised_target_date": "2026-09-25",
                "release_date": "2026-09-10",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["revised_target_date"], "2026-09-25")
        self.assertEqual(
            self.client.get(self.collection_url, {"revised_target_date": "2026-09-25"}).data["count"],
            1,
        )
        self.assertEqual(document.workflow_events.count(), 0)
        invalid = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {"version": response.data["version"], "revised_target_date": "2026-02-29"},
            format="json",
        )
        self.assertEqual(invalid.status_code, 400)

    def test_reference_options_use_compliance_scope_only(self):
        team = Group.objects.create(name="Compliance team")
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.VIEWER,
            group=team,
        )
        self.client.force_authenticate(self.viewer)

        panels = self.client.get(f"{self.collection_url}options/", {"kind": "panel"})
        chapters = self.client.get(f"{self.collection_url}options/", {"kind": "ata"})
        forbidden_users = self.client.get(
            f"{self.collection_url}options/", {"kind": "user"}
        )
        self.client.force_authenticate(self.editor)
        users = self.client.get(f"{self.collection_url}options/", {"kind": "user"})
        groups = self.client.get(f"{self.collection_url}options/", {"kind": "group"})

        self.assertEqual(panels.status_code, 200)
        self.assertEqual(forbidden_users.status_code, 403)
        self.assertEqual(panels.data["results"][0]["ata"], self.panel.ata)
        self.assertEqual(panels.data["results"][0]["ata_chapters"], [{
            "id": self.panel.ata_chapters.get().pk, "ata": "27-00", "discipline": "Systems",
        }])
        self.assertEqual(chapters.status_code, 200, chapters.data)
        self.assertEqual(chapters.data["results"], [{"label": "27-00", "value": "27-00"}])
        self.assertIn(self.assignee.pk, {item["id"] for item in users.data["results"]})
        self.assertEqual(
            groups.data["results"],
            [{"id": team.pk, "label": team.name, "name": team.name}],
        )

    def test_tracking_read_does_not_create_domain_state(self):
        document = self.create_document()
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}{document.pk}/tracking/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["responsible_mode"], "automatic")
        self.assertFalse(response.data["notification_enabled"])
        self.assertFalse(TrackingProfile.objects.filter(document=document).exists())

    def test_tracking_preferences_save_on_tracking_resource(self):
        person = Person.objects.create(
            person_id="responsible-1",
            name="Responsible Engineer",
            email="responsible@example.com",
        )
        ResponsibleAssignment.objects.create(
            panel=self.panel,
            person=person,
            responsibility_role="AS",
        )
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        url = f"{self.collection_url}{document.pk}/tracking/"

        read = self.client.get(url)
        saved = self.client.put(
            url,
            {
                "version": 0,
                "responsible_mode": "custom",
                "responsible_person_ids": [person.pk],
                "notification_enabled": True,
                "notification_events": ["overdue"],
            },
            format="json",
        )
        wrong_resource = self.client.put(
            f"{url}docproof/",
            {"version": 1},
            format="json",
        )

        self.assertEqual(read.data["responsible_options"][0]["id"], person.pk)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.data["version"], 1)
        self.assertEqual(saved.data["responsible_person_ids"], [person.pk])
        self.assertEqual(wrong_resource.status_code, 405)

    @patch("compliance.services.search_document_issue", return_value=(2, None))
    def test_docproof_refresh_persists_versioned_revision_evidence(self, search_issue):
        document = self.create_document()
        document.document_issue = "1"
        document.save(update_fields=["document_issue"])
        self.client.force_authenticate(self.editor)
        url = f"{self.collection_url}{document.pk}/tracking/docproof/"

        refreshed = self.client.post(url, {"version": 0}, format="json")
        stale = self.client.post(url, {"version": 0}, format="json")

        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(refreshed.data["docproof_status"], "revision_available")
        self.assertEqual(refreshed.data["docproof_issue"], "2")
        self.assertEqual(refreshed.data["version"], 1)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(search_issue.call_count, 1)

    def test_partial_cover_page_updates_issue_and_preserves_existing_identity(self):
        document = self.create_document()
        original_cover_id = document.cover_page_id
        self.client.force_authenticate(self.editor)

        response = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {
                "version": document.version,
                "cover_page": {
                    "issue": "B",
                    "version": document.cover_page.version,
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        document.refresh_from_db()
        self.assertEqual(document.cover_page_id, original_cover_id)
        self.assertEqual(document.cover_page.number, "CP-001")
        self.assertEqual(document.cover_page.issue, "B")

    def test_partial_cover_page_without_issue_is_a_noop(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)

        response = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {
                "version": document.version,
                "cover_page": {
                    "number": document.cover_page.number,
                    "version": document.cover_page.version,
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], document.version)
        self.assertEqual(response.data["cover_page"]["issue"], "A")

    def test_single_line_identifiers_reject_line_breaks(self):
        self.client.force_authenticate(self.editor)

        response = self.client.post(
            self.collection_url,
            {
                "cover_page": {"number": "CP-LINE", "issue": "A"},
                "document_name": "Unsafe\nsubject",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ComplianceDocument.objects.filter(document_name__contains="Unsafe").exists())

    def test_export_neutralizes_untrusted_formula_values(self):
        document = self.create_document()
        document.document_name = "=1+1"
        document.save(update_fields=["document_name"])
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}export/")

        self.assertEqual(response.status_code, 200)
        worksheet = load_workbook(BytesIO(response.content), data_only=False).active
        headers = {cell.value: cell.column for cell in worksheet[1]}
        name_cell = worksheet.cell(row=2, column=headers["document_name"])
        self.assertEqual(name_cell.data_type, "s")
        self.assertEqual(name_cell.value, "=1+1")
        self.assertTrue(name_cell.quotePrefix)

    def test_export_includes_all_independent_dates(self):
        document = self.create_document()
        document.target_date = date(2026, 9, 20)
        document.revised_target_date = date(2026, 9, 25)
        document.release_date = date(2026, 9, 10)
        document.save(update_fields=["target_date", "revised_target_date", "release_date"])
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}export/")

        self.assertEqual(response.status_code, 200)
        worksheet = load_workbook(BytesIO(response.content), data_only=True).active
        headers = {cell.value: cell.column for cell in worksheet[1]}
        for field, expected in (
            ("target_date", date(2026, 9, 20)),
            ("revised_target_date", date(2026, 9, 25)),
            ("release_date", date(2026, 9, 10)),
        ):
            self.assertEqual(worksheet.cell(row=2, column=headers[field]).value.date(), expected)
            self.assertEqual(worksheet.cell(row=2, column=headers[field]).number_format, "DD.MM.YYYY")

    def test_export_formats_the_register_and_summarizes_only_active_documents(self):
        document = self.create_document()
        DocumentStatus.objects.create(project=self.project, value="custom_review", label="=QA review")
        document.status = "custom_review"
        document.notes = "First review finding.\nSecond review finding."
        document.save(update_fields=["status", "notes"])
        ComplianceDocument.objects.create(
            project=self.project, cover_page=document.cover_page,
            document_name="Second active document", status="authority_review",
        )
        ComplianceDocument.objects.create(
            project=self.project, cover_page=document.cover_page,
            document_name="Archived document", is_archived=True,
        )
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}export/")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        self.addCleanup(workbook.close)
        register = workbook.active
        self.assertEqual(register.title, "Compliance Documents")
        self.assertEqual(register.freeze_panes, "D2")
        self.assertEqual(register.auto_filter.ref, "A1:V3")
        self.assertEqual(register.print_title_rows, "$1:$1")
        self.assertFalse(register.sheet_view.showGridLines)
        for column in ("A", "B", "F"):
            self.assertTrue(register.column_dimensions[column].hidden)
        self.assertNotEqual(register["C2"].fill.fgColor.rgb, register["C3"].fill.fgColor.rgb)
        self.assertTrue(all(
            rule.dxf.fill.bgColor.rgb != "00000000"
            for rule in register.conditional_formatting["Q2:Q3"]
        ))
        notes_cell = next(cell for cell in register["V"] if cell.value == document.notes)
        self.assertTrue(notes_cell.alignment.wrap_text)
        self.assertGreater(register.row_dimensions[notes_cell.row].height, 18)

        overview = workbook["Overview"]
        self.assertEqual(overview["C3"].value, self.project.name)
        self.assertEqual(overview["C4"].number_format, "DD.MM.YYYY HH:MM")
        self.assertEqual(overview["C6"].value, 2)
        self.assertEqual(tuple(cell.value for cell in overview["B9:D9"][0]), ("=QA review", 1, 0.5))
        self.assertEqual(tuple(cell.value for cell in overview["B10:D10"][0]), ("authority review", 1, 0.5))
        self.assertEqual(overview["D9"].number_format, "0.0%")
        self.assertEqual(overview["B9"].data_type, "s")
        self.assertTrue(overview["B9"].quotePrefix)
        self.assertTrue(overview.print_area)

    def test_empty_export_preserves_the_register_headers_and_shows_zero_documents(self):
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}export/")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        self.addCleanup(workbook.close)
        self.assertEqual(workbook.active["C1"].value, "document_name")
        self.assertEqual(workbook.active.max_row, 1)
        self.assertEqual(workbook["Overview"]["C6"].value, 0)

    @override_settings(AWCENTER_MAX_COMPDOC_EXPORT_ROWS=1)
    def test_export_fails_closed_above_configured_row_limit(self):
        self.create_document()
        ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=CoverPage.objects.create(
                project=self.project,
                number="CP-002",
                issue="A",
            ),
            document_name="Second document",
        )
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}export/")

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.data["code"], "COMPDOC_EXPORT_ROW_LIMIT")

    def test_transition_updates_status_without_changing_document_dates(self):
        document = self.create_document()
        document.target_date = date(2026, 9, 20)
        document.revised_target_date = date(2026, 9, 25)
        document.release_date = date(2026, 9, 10)
        document.save(update_fields=["target_date", "revised_target_date", "release_date"])
        self.client.force_authenticate(self.editor)

        response = self.client.post(
            f"{self.collection_url}{document.pk}/transitions/",
            {
                "version": 1,
                "status": "to_be_issued",
                "effective_date": "2026-08-11",
                "next_action_due_date": "2026-08-20",
                "reason": "Ready for issue",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        document.refresh_from_db()
        event = WorkflowEvent.objects.get(document=document)
        self.assertEqual(document.status, event.status)
        self.assertEqual(document.target_date, date(2026, 9, 20))
        self.assertEqual(document.revised_target_date, date(2026, 9, 25))
        self.assertEqual(document.release_date, date(2026, 9, 10))
        self.assertEqual(document.version, 2)

    def test_transition_rejects_a_date_before_the_latest_event(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        url = f"{self.collection_url}{document.pk}/transitions/"
        first = self.client.post(
            url,
            {
                "version": 1,
                "status": "to_be_issued",
                "effective_date": "2026-08-11",
            },
            format="json",
        )

        response = self.client.post(
            url,
            {
                "version": first.data["version"],
                "status": "authority_review",
                "effective_date": "2026-08-10",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(WorkflowEvent.objects.filter(document=document).count(), 1)

    def test_only_manager_can_archive_and_restore(self):
        document = self.create_document()
        url = f"{self.collection_url}{document.pk}/archive/"
        self.client.force_authenticate(self.editor)
        rejected = self.client.post(url, {"version": 1, "reason": "Obsolete"}, format="json")

        self.client.force_authenticate(self.manager)
        archived = self.client.post(url, {"version": 1, "reason": "Obsolete"}, format="json")
        restored = self.client.post(
            f"{self.collection_url}{document.pk}/restore/",
            {"version": 2, "reason": "Required again"},
            format="json",
        )

        self.assertEqual(rejected.status_code, 403)
        self.assertFalse(archived.data["is_archived"] is False)
        self.assertFalse(restored.data["is_archived"])

    def test_group_editor_role_is_effective(self):
        group_user = get_user_model().objects.create_user("group-editor")
        group = Group.objects.create(name="Compliance Editors")
        group.user_set.add(group_user)
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR,
            group=group,
        )
        self.client.force_authenticate(group_user)

        response = self.client.post(
            self.collection_url,
            {
                "cover_page": {"number": "CP-GROUP", "issue": "A"},
                "document_name": "Group-created document",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_review_is_version_bound_and_assignee_scoped(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        created = self.client.post(
            f"{self.collection_url}{document.pk}/reviews/",
            {
                "version": 1,
                "kind": "review",
                "assignee": self.assignee.pk,
                "request_note": "Please review this evidence.",
            },
            format="json",
        )
        task = ReviewTask.objects.get(pk=created.data["id"])

        self.client.force_authenticate(self.viewer)
        rejected = self.client.post(
            f"{self.collection_url}{document.pk}/reviews/{task.pk}/decision/",
            {"status": "approved", "decision_note": "Looks correct."},
            format="json",
        )
        self.client.force_authenticate(self.assignee)
        accepted = self.client.post(
            f"{self.collection_url}{document.pk}/reviews/{task.pk}/decision/",
            {"status": "approved", "decision_note": "Looks correct."},
            format="json",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(task.source_version, 1)
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(accepted.status_code, 200)

    def test_document_change_supersedes_pending_review(self):
        document = self.create_document()
        task = ReviewTask.objects.create(
            document=document,
            kind=ReviewTask.Kind.REVIEW,
            assignee=self.assignee,
            assignee_username=self.assignee.username,
            requested_by=self.editor,
            requested_by_username=self.editor.username,
            request_note="Review the current version.",
            source_version=document.version,
        )
        self.client.force_authenticate(self.editor)

        response = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {"version": document.version, "notes": "Changed after review"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.status, ReviewTask.Status.SUPERSEDED)

    def test_noop_work_update_does_not_advance_version(self):
        document = self.create_document(owner=self.editor)
        self.client.force_authenticate(self.editor)

        response = self.client.put(
            f"{self.collection_url}{document.pk}/work/",
            {
                "version": document.version,
                "owner": self.editor.pk,
                "owner_group": None,
                "next_action_due_date": None,
                "reason": "No changes",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], document.version)

    def test_work_rejects_group_without_project_compliance_access(self):
        document = self.create_document(owner=self.editor)
        unrelated_group = Group.objects.create(name="Unrelated team")
        self.client.force_authenticate(self.editor)

        response = self.client.put(
            f"{self.collection_url}{document.pk}/work/",
            {
                "version": document.version,
                "owner_group": unrelated_group.pk,
                "reason": "Assign team",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        document.refresh_from_db()
        self.assertIsNone(document.owner_group_id)

    def test_panel_change_rejects_incompatible_custom_tracking_recipients(self):
        person = Person.objects.create(
            person_id="tracked-person",
            name="Tracked Person",
            email="tracked@example.com",
        )
        ResponsibleAssignment.objects.create(
            panel=self.panel,
            person=person,
            responsibility_role="AS",
        )
        document = self.create_document()
        profile = TrackingProfile.objects.create(
            document=document,
            responsible_mode=TrackingProfile.ResponsibleMode.CUSTOM,
            notification_enabled=True,
            notification_events=["overdue"],
        )
        profile.responsible_people.add(person)
        other_panel = Panel.objects.create(
            project=self.project,
            name="Structures",
            discipline="Structures",
            ata="53-00",
        )
        self.client.force_authenticate(self.editor)

        response = self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {"version": document.version, "panel": other_panel.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        document.refresh_from_db()
        self.assertEqual(document.panel_id, self.panel.pk)

    def test_activity_includes_versioned_document_history(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        self.client.patch(
            f"{self.collection_url}{document.pk}/",
            {"version": document.version, "notes": "Audit-visible change"},
            format="json",
        )

        response = self.client.get(f"{self.collection_url}{document.pk}/activity/")

        history_items = [
            item for item in response.data["results"] if item["type"] == "history"
        ]
        self.assertTrue(history_items)
        self.assertEqual(history_items[0]["data"]["version"], 2)

    def test_notification_policy_revisions_serialize_on_project_row(self):
        self.client.force_authenticate(self.manager)
        url = f"{self.collection_url}notification-policy/"
        payload = {
            "version": 0,
            "event_rules": {"overdue": {"enabled": False}},
            "change_note": "Disable overdue notifications",
        }
        executed_queries = []

        def record_query(execute, sql, params, many, context):
            executed_queries.append(" ".join(sql.upper().split()))
            return execute(sql, params, many, context)

        with connection.execute_wrapper(record_query):
            first = self.client.put(url, payload, format="json")
        second = self.client.put(
            url,
            {
                **payload,
                "version": 1,
                "change_note": "Keep overdue notifications disabled",
            },
            format="json",
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["version"], 1)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["version"], 2)
        project_policies = NotificationPolicy.objects.filter(project=self.project)
        self.assertEqual(project_policies.count(), 2)
        self.assertEqual(project_policies.filter(is_active=True).count(), 1)
        if connection.features.has_select_for_update:
            project_lock_queries = [
                sql
                for sql in executed_queries
                if "ORGS_PROJECT" in sql and "FOR UPDATE" in sql
            ]
            self.assertTrue(project_lock_queries)
