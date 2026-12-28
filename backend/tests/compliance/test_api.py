"""Acceptance tests for the canonical compliance aggregate."""

from tests.fixtures.workflow import CatalogTestMixin
from datetime import date
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from orgs.models import (
    Panel,
    Project,
    ProjectRoleAssignment,
)

from compliance.models import (
    ComplianceDocument,
    CoverPage,
    CoverPageNumberAllocation,
    DocumentFollow,
    DocumentPurgeAudit,
    DocumentStatus,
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
        for user, role in (
            (self.viewer, ProjectRoleAssignment.Role.VIEWER),
            (self.editor, ProjectRoleAssignment.Role.EDITOR),
            (self.manager, ProjectRoleAssignment.Role.MANAGER),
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

    def create_document(self):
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
        )

    def test_independent_permissions_apply_to_create_update_and_delete(self):
        self.client.force_authenticate(self.viewer)
        grant = ProjectRoleAssignment.objects.get(project=self.project, user=self.viewer, domain="compliance")
        existing = self.create_document()
        detail = f"{self.collection_url}{existing.pk}/"
        data = {"document_name": "Another document", "document_no": "TD-002"}
        grant.save(permissions={"read", "add"})
        shared = {"number": existing.cover_page.number, "version": existing.cover_page.version, "issue": "B"}
        self.assertEqual(self.client.post(self.collection_url, {**data, "cover_page": shared}, format="json").status_code, 403)
        existing.refresh_from_db()
        self.assertEqual(existing.cover_page.issue, "A")
        self.assertEqual(self.client.post(self.collection_url, data, format="json").status_code, 201)
        edit = {"version": 1, "notes": "Edited"}
        self.assertEqual(self.client.patch(detail, edit, format="json").status_code, 403)
        grant.save(permissions={"read", "edit"})
        self.assertEqual(self.client.post(self.collection_url, data, format="json").status_code, 403)
        self.assertEqual(self.client.patch(detail, edit, format="json").status_code, 200)
        delete = {"version": 2, "confirm_document_id": str(existing.pk)}
        self.assertEqual(self.client.delete(detail, delete, format="json").status_code, 403)
        grant.save(permissions={"read", "delete"})
        self.assertEqual(self.client.post(self.collection_url + "statuses/", {"label": "Private"}, format="json").status_code, 403)
        self.assertEqual(self.client.delete(detail, delete, format="json").status_code, 204)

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

    def test_multiple_moc_round_trip_filter_history_and_legacy_update(self):
        self.client.force_authenticate(self.editor)
        created = self.client.post(self.collection_url, {
            "document_name": "Combined methods", "moc_values": ["6", "4", "4"],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["moc"], "M")
        self.assertEqual(created.data["moc_values"], ["4", "6"])
        document = ComplianceDocument.objects.get(pk=created.data["id"])
        self.assertEqual(document.history.first().moc_values, ["4", "6"])
        for values, count in ((["6"], 1), (["4", "6"], 1), (["4", "7"], 1), (["2"], 0), (["M"], 1)):
            result = self.client.get(self.collection_url, {"moc": values})
            self.assertEqual(result.data["count"], count, values)
        url = f"{self.collection_url}{document.pk}/"
        legacy = self.client.patch(url, {"version": 1, "moc": "M"}, format="json")
        self.assertEqual(legacy.data["moc_values"], ["4", "6"])
        self.assertEqual(legacy.data["version"], 1)
        single = self.client.patch(url, {"version": 1, "moc_values": ["0"]}, format="json")
        self.assertEqual(single.data["moc"], "0")
        self.assertEqual(single.data["version"], 2)
        self.assertEqual(self.client.get(self.collection_url, {"moc": "4"}).data["count"], 0)
        cleared = self.client.patch(url, {"version": 2, "moc_values": []}, format="json")
        self.assertIsNone(cleared.data["moc"])
        self.assertEqual(cleared.data["moc_values"], [])

    def test_invalid_moc_values_or_conflicting_scalar_are_rejected(self):
        self.client.force_authenticate(self.editor)
        for fields in (
            {"moc_values": ["1", "M"]}, {"moc_values": ["12"]}, {"moc_values": [False]},
            {"moc_values": "4,6"}, {"moc": "4", "moc_values": ["4", "6"]}, {"moc": "X"},
        ):
            response = self.client.post(self.collection_url, {
                "document_name": "Invalid methods", **fields,
            }, format="json")
            self.assertEqual(response.status_code, 400, fields)
        self.assertFalse(ComplianceDocument.objects.exists())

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
        retired_ordering = self.client.get(self.collection_url, {"ordering": "is_archived"})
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
        self.assertEqual(retired_ordering.status_code, 400)
        self.assertEqual(created_today.data["count"], 2)

    def test_field_contract_reports_real_filter_and_sort_capabilities(self):
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}fields/")

        fields = {field["key"]: field for field in response.data["fields"]}
        self.assertEqual(response.data["schema_version"], 5)
        self.assertFalse({"is_archived", "archived_at", "archived_by", "archive_reason"} & fields.keys())
        self.assertEqual(fields["document_name"]["filter_kind"], "text")
        self.assertTrue(fields["document_name"]["sortable"])
        self.assertEqual(fields["panel"]["option_source"], "panels")
        self.assertTrue(fields["status"]["choices"])
        self.assertEqual(fields["cat"]["filter_kind"], "text")
        self.assertEqual(fields["cat"]["choices"], [])
        self.assertEqual(fields["moc"]["filter_kind"], "select")
        self.assertEqual([item["value"] for item in fields["moc"]["choices"]], list("0123456789M"))
        self.assertNotIn("moc_values", fields)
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
        self.assertEqual(forbidden_users.status_code, 400)
        self.assertEqual(panels.data["results"][0]["ata"], self.panel.ata)
        self.assertEqual(panels.data["results"][0]["ata_chapters"], [{
            "id": self.panel.ata_chapters.get().pk, "ata": "27-00", "discipline": "Systems",
        }])
        self.assertEqual(chapters.status_code, 200, chapters.data)
        self.assertEqual(chapters.data["results"], [{"label": "27-00", "value": "27-00"}])
        self.assertEqual(users.status_code, 400)
        self.assertEqual(groups.status_code, 400)

    def test_removed_assignment_and_communication_routes_are_absent(self):
        self.client.force_authenticate(self.manager)
        doc = self.create_document()
        url = f"{self.collection_url}{doc.pk}/"
        retired = {"owner", "owner_group", "next_action_due_date"}
        self.assertFalse(retired.intersection(self.client.get(url).data))
        fields = self.client.get(self.collection_url + "fields/").data["fields"]
        self.assertFalse(retired.intersection(field["key"] for field in fields))
        self.assertIn("responsible", {field["key"] for field in fields})
        for path in ("work/", "reviews/", f"reviews/{doc.pk}/decision/", "tracking/", "tracking/docproof/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(url + path).status_code, 404)
        self.assertEqual(self.client.get(self.collection_url + "notification-policy/").status_code, 404)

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

    def test_responsible_multiline_limit_and_validation(self):
        document = self.create_document()
        self.client.force_authenticate(self.editor)
        url = f"{self.collection_url}{document.pk}/"

        def update(value):
            return self.client.patch(url, {"version": document.version, "responsible": value}, format="json")

        expected = "Team, A\nTeam B\nTeam C"
        for raw, value in (
            ("Team, A; Team B\r\n \rTeam C\nTeam B", expected),
            ("A" * 512 + "\n" + "B" * 511, "A" * 512 + "\n" + "B" * 511),
        ):
            response = update(raw)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["responsible"], value)
            document.refresh_from_db()
            self.assertEqual(document.responsible, value)
        version = document.version
        for raw in ("A" * 1025, "Team A\nTeam\x01B"):
            self.assertEqual(update(raw).status_code, 400)
        document.refresh_from_db()
        self.assertEqual(document.version, version)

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
        name_cell = worksheet.cell(row=2, column=headers["Belge Adı"])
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
            ("Hedef Tarih", date(2026, 9, 20)),
            ("Revize Hedef Tarih", date(2026, 9, 25)),
            ("Yayın Tarihi", date(2026, 9, 10)),
        ):
            self.assertEqual(worksheet.cell(row=2, column=headers[field]).value.date(), expected)
            self.assertEqual(worksheet.cell(row=2, column=headers[field]).number_format, "DD.MM.YYYY")

    def test_export_formats_the_register_and_excludes_deleted_documents(self):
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
            project=self.project, cover_page=document.cover_page, document_name="Removed document",
        ).delete()
        self.client.force_authenticate(self.viewer)

        response = self.client.get(f"{self.collection_url}export/")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        self.addCleanup(workbook.close)
        register = workbook.active
        self.assertEqual(register.title, "Compliance Documents")
        self.assertEqual(register.freeze_panes, "D2")
        self.assertEqual(register.auto_filter.ref, "A1:U3")
        self.assertEqual(register["U1"].value, "Company")
        self.assertEqual(register.print_title_rows, "$1:$1")
        self.assertFalse(register.sheet_view.showGridLines)
        for column in ("A", "B"):
            self.assertTrue(register.column_dimensions[column].hidden)
        self.assertNotEqual(register["C2"].fill.fgColor.rgb, register["C3"].fill.fgColor.rgb)
        self.assertTrue(all(
            rule.dxf.fill.bgColor.rgb != "00000000"
            for rule in register.conditional_formatting["O2:O3"]
        ))
        notes_cell = next(cell for cell in register["T"] if cell.value == document.notes)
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
        self.assertEqual(workbook.active["C1"].value, "Belge Adı")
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

    def test_manager_deletes_one_document_with_history_and_shared_cover_intact(self):
        document = self.create_document()
        sibling = ComplianceDocument.objects.create(
            project=self.project, document_name="Other", cover_page=document.cover_page,
        )
        DocumentFollow.objects.create(document=document, user=self.viewer)
        self.client.force_authenticate(self.manager)
        url = f"{self.collection_url}{document.pk}/"
        data = {"version": 1, "confirm_document_id": str(document.pk)}
        self.assertEqual(self.client.delete(url, data, format="json").status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.delete(url, data, format="json").status_code, 404)
        self.assertFalse(ComplianceDocument.objects.filter(pk=document.pk).exists())
        self.assertFalse(DocumentFollow.objects.filter(document=document).exists())
        self.assertTrue(ComplianceDocument.objects.filter(pk=sibling.pk, cover_page=document.cover_page).exists())
        self.assertEqual(self.client.get(self.collection_url + "dashboard/").data["total"], 1)
        audit = DocumentPurgeAudit.objects.get(document_id=document.pk)
        self.assertEqual((audit.project, audit.purged_by, audit.document_version), (self.project, self.manager, 1))
        self.assertTrue(document.history.filter(history_type="-", history_user=self.manager).exists())

    def test_delete_requires_manager_role_confirmation_and_current_version(self):
        document = self.create_document()
        url = f"{self.collection_url}{document.pk}/"
        data = {"version": 1, "confirm_document_id": str(document.pk)}
        for user in (None, self.viewer, self.editor):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.delete(url, data, format="json").status_code, 403)
        csrf = APIClient(enforce_csrf_checks=True)
        csrf.force_login(self.manager)
        self.assertEqual(csrf.delete(url, data, format="json").status_code, 403)

        self.client.force_authenticate(self.manager)
        for invalid in ({"version": 1}, {"confirm_document_id": str(document.pk)},
                        {**data, "confirm_document_id": str(uuid4())}, {**data, "version": True}):
            self.assertEqual(self.client.delete(url, invalid, format="json").status_code, 400)
        stale = self.client.delete(url, {**data, "version": 2}, format="json")
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.data["code"], "VERSION_CONFLICT")
        self.assertTrue(ComplianceDocument.objects.filter(pk=document.pk).exists())
        self.assertFalse(DocumentPurgeAudit.objects.exists())
        for action in ("archive", "restore"):
            self.assertEqual(self.client.post(f"{url}{action}/", data, format="json").status_code, 404)

    def test_audit_failure_rolls_back_delete_and_related_changes(self):
        from compliance.purging import purge_document

        document = self.create_document()
        DocumentFollow.objects.create(document=document, user=self.viewer)
        allocation = CoverPageNumberAllocation.objects.create(
            project=self.project, document=document, cover_page=document.cover_page, actor=self.manager,
            client_operation_id=uuid4(), document_snapshot={}, request_hash="a" * 64, format_code="CP",
            credential_fingerprint="fingerprint", status=CoverPageNumberAllocation.Status.COMPLETED,
        )
        with patch.object(DocumentPurgeAudit.objects, "create", side_effect=RuntimeError("audit failed")):
            with self.assertRaisesRegex(RuntimeError, "audit failed"):
                purge_document(
                    project=self.project, document_id=document.pk, expected_version=document.version,
                    operator=self.manager, reason="Rollback test",
                )
        document.refresh_from_db()
        allocation.refresh_from_db()
        self.assertEqual(allocation.document_id, document.pk)
        self.assertTrue(document.follows.filter(user=self.viewer).exists())
        self.assertFalse(document.history.filter(history_type="-").exists())

    def test_superuser_delete_is_project_scoped_and_retains_number_evidence(self):
        document = self.create_document()
        user = get_user_model().objects.create_superuser("supervisor")
        self.client.force_authenticate(user)
        url = f"{self.collection_url}{document.pk}/"
        data = {"version": 1, "confirm_document_id": str(document.pk)}
        other = url.replace("/hys/", "/aesa/")
        self.assertEqual(self.client.delete(other, data, format="json").status_code, 404)
        allocation = CoverPageNumberAllocation.objects.create(
            project=self.project, document=document, cover_page=document.cover_page, actor=user,
            client_operation_id=uuid4(), document_snapshot={}, request_hash="a" * 64, format_code="CP",
            credential_fingerprint="fingerprint", remote_number="CP-001",
        )
        for state in CoverPageNumberAllocation.Status:
            if state == CoverPageNumberAllocation.Status.COMPLETED:
                continue
            allocation.status = state
            allocation.save()
            conflict = self.client.delete(url, data, format="json")
            self.assertEqual(conflict.status_code, 409)
            self.assertEqual(conflict.data["code"], "COMPDOC_ALLOCATION_OPEN")
            allocation.refresh_from_db()
            self.assertEqual(allocation.document_id, document.pk)
            self.assertFalse(DocumentPurgeAudit.objects.exists())
        allocation.status = CoverPageNumberAllocation.Status.COMPLETED
        allocation.save()
        self.assertEqual(self.client.delete(url, data, format="json").status_code, 204)
        allocation.refresh_from_db()
        self.assertIsNone(allocation.document_id)
        self.assertEqual(allocation.cover_page_id, document.cover_page_id)
        self.assertEqual(allocation.remote_number, "CP-001")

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
