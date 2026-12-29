"""Organization model, authorization, and project-scoped API tests."""

from tests.fixtures.workflow import CatalogTestMixin
from io import BytesIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import TestCase
from openpyxl import Workbook
from rest_framework.test import APIClient

from compliance.models import ComplianceDocument, CoverPage, CoverPageNumberAllocation, DocumentAtaChapter

from orgs.access_policy import effective_role, has_role_for_all_projects
from orgs.models import (
    Panel,
    Person,
    Project,
    ProjectRoleAssignment,
    ResponsibleAssignment,
)


class ProjectRolePolicyTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("role-user")
        self.project = Project.objects.get(slug="blok30")

    def test_highest_direct_or_group_role_is_effective(self):
        group = Group.objects.create(name="Managers")
        group.user_set.add(self.user)
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.VIEWER,
            user=self.user,
        )
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.MANAGER,
            group=group,
        )

        self.assertEqual(
            effective_role(
                self.user,
                self.project,
                ProjectRoleAssignment.Domain.COMPLIANCE,
            ),
            ProjectRoleAssignment.Role.MANAGER,
        )

    def test_invalid_role_requirements_deny_normal_and_superuser_access(self):
        from orgs.access_policy import authorized_project_ids, has_project_role
        for admin in [False, True]:
            self.user.is_superuser = admin
            for domain, minimum in [("compliance", "typo"), ("unknown_domain", "viewer")]:
                self.assertFalse(has_project_role(self.user, self.project, domain, minimum))
                self.assertFalse(authorized_project_ids(self.user, domain, minimum).exists())

    def test_catalog_role_query_count_is_independent_of_project_count(self):
        from orgs.access_policy import catalog_roles
        projects = list(Project.objects.filter(enabled=True)[:3])
        group = Group.objects.create(name="Catalog managers")
        group.user_set.add(self.user)
        for project in projects:
            ProjectRoleAssignment.objects.create(project=project, user=self.user, role="viewer", domain="compliance")
            ProjectRoleAssignment.objects.create(project=project, group=group, role="manager", domain="compliance")
        for count in (1, 2, 3):
            with self.assertNumQueries(1):
                roles = catalog_roles(self.user, projects[:count])
            self.assertEqual(roles, {(p.pk, "compliance"): "manager" for p in projects[:count]})

    def test_assignment_accepts_exactly_one_subject_and_valid_domain_role(self):
        assignment = ProjectRoleAssignment(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.ORGANIZATION,
            role=ProjectRoleAssignment.Role.OPERATOR,
            user=self.user,
        )
        with self.assertRaises(ValidationError):
            assignment.full_clean()

        assignment.role = ProjectRoleAssignment.Role.MANAGER
        assignment.group = Group.objects.create(name="invalid-second-subject")
        with self.assertRaises(ValidationError):
            assignment.full_clean()

    def test_multi_project_role_requires_every_related_project(self):
        second = Project.objects.get(slug="aesa")
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR,
            user=self.user,
        )

        self.assertFalse(
            has_role_for_all_projects(
                self.user,
                [self.project, second],
                ProjectRoleAssignment.Domain.JIRA,
                ProjectRoleAssignment.Role.OPERATOR,
            )
        )


class OrganizationApiTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="blok30")
        self.viewer = get_user_model().objects.create_user("org-viewer")
        self.manager = get_user_model().objects.create_user("org-manager")
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.ORGANIZATION,
            role=ProjectRoleAssignment.Role.VIEWER,
            user=self.viewer,
        )
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.ORGANIZATION,
            role=ProjectRoleAssignment.Role.MANAGER,
            user=self.manager,
        )
        permission = Permission.objects.get(codename="manage_people_directory")
        self.manager.user_permissions.add(permission)
        self.panel = Panel.objects.create(
            project=self.project,
            name="Flight",
            discipline="Systems",
            ata="27-00",
        )
        self.person = Person.objects.create(
            person_id="100001",
            name="Ada Engineer",
            email="ada@example.com",
        )
        self.client = APIClient()

    @property
    def root(self):
        return "/api/projects/blok30/organization/"

    shared_people = "/api/organization/people/"

    def test_panel_chapters_preserve_scope_and_block_removal_in_use(self):
        self.client.force_authenticate(self.manager)
        collection = f"{self.root}panels/"
        response = self.client.post(collection, {
            "name": " Systems ", "ata_chapters": [{"ata": "21"}, {"ata": "24", "discipline": "Power"}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIn("ata_chapters", response.data)
        first, second = response.data["ata_chapters"]
        self.assertEqual([first["ata"], second["ata"]], ["21-00", "24-00"])
        self.assertEqual(second["discipline"], "Power")
        panel_id = response.data["id"]
        for duplicate in ({"name": "systems", "ata": "25"}, {"name": "Other", "ata": "24"}):
            self.assertEqual(self.client.post(collection, duplicate, format="json").status_code, 400)
        assignments = f"{self.root}responsible-assignments/"
        base = {"panel": panel_id, "person_id": self.person.person_id, "responsibility_role": "AS"}
        for scope in (None, second["id"]):
            assigned = self.client.post(assignments, {**base, "ata_chapter": scope}, format="json")
            self.assertEqual(assigned.status_code, 201, assigned.data)
        self.assertEqual(self.client.get(assignments, {"panel": "21-00"}).data["count"], 1)
        self.assertEqual(self.client.get(assignments, {"panel": "24-00"}).data["count"], 2)
        cross_panel = self.client.post(assignments, {**base, "panel": self.panel.pk, "ata_chapter": first["id"]}, format="json")
        self.assertEqual(cross_panel.status_code, 400)
        removed = self.client.patch(f"{collection}{panel_id}/", {"ata_chapters": [first]}, format="json")
        self.assertEqual(removed.status_code, 409)
        self.assertEqual(len(self.client.get(f"{collection}{panel_id}/").data["ata_chapters"]), 2)

    def test_panel_catalog_rejects_multiline_labels_used_as_import_separators(self):
        self.client.force_authenticate(self.manager)
        for payload in ({"name": "Flight\nSystems"}, {"name": "New", "ata_chapters": [{"ata": "General\nOther"}]}):
            response = self.client.post(f"{self.root}panels/", payload, format="json")
            self.assertEqual(response.status_code, 400)

    def test_viewer_reads_project_assignments_but_cannot_mutate(self):
        ResponsibleAssignment.objects.create(
            panel=self.panel,
            person=self.person,
            responsibility_role="AS",
        )
        self.client.force_authenticate(self.viewer)

        listed = self.client.get(
            f"{self.root}responsible-assignments/?panel=27-00"
        )
        rejected = self.client.post(
            f"{self.root}panels/",
            {"name": "New", "discipline": "Systems", "ata": "28-00"},
            format="json",
        )

        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.data["count"], 1)
        self.assertEqual(rejected.status_code, 403)

    def test_turkish_directory_search_fixture_finds_expected_first_match(self):
        samples = [
            ("T-100", "İpek Işık"),
            ("T-101", "Işıl İnce-Yılmaz"),
            ("T-102", "Büşra Gök Yıldırım"),
            ("T-103", "İdil Işıklı"),
            ("T-104", "İl"),
        ]
        for code, name in samples:
            Person.objects.create(person_id=code, name=name, email=f"{code}@example.test")
        self.client.force_authenticate(self.viewer)
        for search, expected in [
            ("ipek isik", "T-100"), ("ışıl", "T-101"), ("ince-yilmaz", "T-101"),
            ("gok yildirim", "T-102"), ("IDIL ISIKLI", "T-103"), ("T-102", "T-102"), ("il", "T-104"),
        ]:
            with self.subTest(search=search):
                result = self.client.get(f"{self.root}people/", {"search": search, "page_size": 1})
                self.assertEqual(result.data["results"][0]["person_id"], expected)

    def test_directory_usage_only_shows_authorized_projects(self):
        visible = ResponsibleAssignment.objects.create(panel=self.panel, person=self.person, responsibility_role="AS")
        hidden_panel = Panel.objects.create(project=Project.objects.get(slug="hys"), name="Hidden", ata="28")
        hidden = ResponsibleAssignment.objects.create(panel=hidden_panel, person=self.person, responsibility_role="AS")
        self.client.force_authenticate(self.manager)
        for collection in (f"{self.root}people/", self.shared_people):
            with self.subTest(collection=collection):
                listing = self.client.get(f"{collection}{self.person.pk}/assignments/")
                self.assertEqual(listing.status_code, 200, listing.data)
                self.assertEqual([item["id"] for item in listing.data["results"]], [visible.pk])
        self.assertEqual(self.client.delete(f"{self.root}responsible-assignments/{visible.pk}/").status_code, 204)
        self.assertTrue(ResponsibleAssignment.objects.filter(pk=hidden.pk).exists())
        self.assertTrue(Person.objects.filter(pk=self.person.pk).exists())

    def test_people_workbook_preview_then_partial_accept(self):
        self.client.force_authenticate(self.manager)
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Person ID", "Name", "Email"])
        sheet.append(["test-ok", "Synthetic Person", "valid@example.test"])
        sheet.append(["test-bad", "Invalid Email", "invalid"])
        content = BytesIO()
        workbook.save(content)
        for preview in (True, False):
            file = SimpleUploadedFile("people.xlsx", content.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            data = {"file": file}
            if preview:
                data["preview"] = "true"
            response = self.client.post(f"{self.shared_people}import/", data, format="multipart")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual((response.data["accepted_count"], response.data["rejected_count"]), (1, 1))
            self.assertEqual(response.data["rejected"][0]["row"], 3)
            self.assertEqual(Person.objects.filter(person_id="test-ok").exists(), not preview)
            self.assertFalse(Person.objects.filter(person_id="test-bad").exists())

    def test_manager_with_global_permission_updates_people_directory(self):
        self.client.force_authenticate(self.manager)

        response = self.client.patch(
            f"{self.shared_people}{self.person.pk}/",
            {"name": "Ada Updated"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.person.refresh_from_db()
        self.assertEqual(self.person.name, "Ada Updated")

    def test_project_manager_without_global_permission_cannot_update_people(self):
        manager = get_user_model().objects.create_user("project-only-manager")
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.ORGANIZATION,
            role=ProjectRoleAssignment.Role.MANAGER,
            user=manager,
        )
        self.client.force_authenticate(manager)

        for collection in (f"{self.root}people/", self.shared_people):
            with self.subTest(collection=collection):
                response = self.client.patch(
                    f"{collection}{self.person.pk}/",
                    {"name": "Unauthorized"},
                    format="json",
                )
                self.assertEqual(response.status_code, 403)

        self.person.refresh_from_db()
        self.assertEqual(self.person.name, "Ada Engineer")

    def test_shared_directory_requires_a_role_in_an_enabled_organization_project(self):
        self.assertEqual(self.client.get(self.shared_people).status_code, 403)
        self.client.force_authenticate(self.viewer)
        response = self.client.get(self.shared_people, {"search": self.person.person_id})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([item["id"] for item in response.data["results"]], [self.person.pk])
        self.assertNotIn("user_id", response.data["results"][0])
        self.assertEqual(self.client.post(self.shared_people, {}, format="json").status_code, 403)
        self.assertEqual(self.client.post(f"{self.shared_people}import/").status_code, 403)

        self.client.force_authenticate(self.manager)
        self.project.enabled = False
        self.project.save(update_fields=["enabled"])
        self.assertEqual(self.client.get(self.shared_people).status_code, 403)
        self.assertEqual(self.client.post(self.shared_people, {}, format="json").status_code, 403)

    def test_manager_can_delete_an_unused_panel_and_its_assignments(self):
        ResponsibleAssignment.objects.create(
            panel=self.panel,
            person=self.person,
            responsibility_role="AS",
        )
        self.client.force_authenticate(self.manager)

        response = self.client.delete(f"{self.root}panels/{self.panel.pk}/")

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Panel.objects.filter(pk=self.panel.pk).exists())
        self.assertFalse(ResponsibleAssignment.objects.exists())

    def test_panel_used_by_compliance_document_returns_a_conflict(self):
        cover_page = CoverPage.objects.create(project=self.project, number="CP-001")
        document = ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=cover_page,
            document_name="Flight controls compliance",
        )
        self.client.force_authenticate(self.manager)

        response = self.client.delete(f"{self.root}panels/{self.panel.pk}/")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "PANEL_IN_USE")
        self.assertIn("compliance documents", response.data["detail"])
        self.assertFalse(response.data["retryable"])
        self.assertTrue(Panel.objects.filter(pk=self.panel.pk).exists())
        self.assertTrue(ComplianceDocument.objects.filter(pk=document.pk).exists())


class PanelImportApiTests(CatalogTestMixin, TestCase):
    """Protect panel workbook mapping, uniqueness, scope, and confirmation."""

    def setUp(self):
        self.project = Project.objects.get(slug="blok30")
        self.manager = get_user_model().objects.create_user("panel-import-manager")
        self.viewer = get_user_model().objects.create_user("panel-import-viewer")
        for user, role in (
            (self.manager, ProjectRoleAssignment.Role.MANAGER),
            (self.viewer, ProjectRoleAssignment.Role.VIEWER),
        ):
            ProjectRoleAssignment.objects.create(
                project=self.project,
                domain=ProjectRoleAssignment.Domain.ORGANIZATION,
                role=role,
                user=user,
            )
        self.existing = Panel.objects.create(
            project=self.project,
            name="Old flight panel",
            discipline="Systems",
            ata="27-00",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.manager)

    @property
    def preview_url(self):
        return "/api/projects/blok30/organization/panels/imports/preview/"

    @property
    def confirm_url(self):
        return "/api/projects/blok30/organization/panels/imports/confirm/"

    @staticmethod
    def workbook(rows, headers=("Panel Name", "ATA Chapter", "Ignored"), title_rows=2):
        workbook = Workbook()
        sheet = workbook.active
        for index in range(title_rows):
            sheet.append([f"Panel inventory {index + 1}"])
        sheet.append(list(headers))
        for row in rows:
            sheet.append(list(row))
        output = BytesIO()
        workbook.save(output)
        return output.getvalue()

    @staticmethod
    def upload(content):
        return SimpleUploadedFile(
            "panels.xlsx",
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def preview(self, content):
        return self.client.post(
            self.preview_url,
            {"file": self.upload(content)},
            format="multipart",
        )

    def confirm(self, content, token):
        return self.client.post(
            self.confirm_url,
            {"file": self.upload(content), "confirmation_token": token},
            format="multipart",
        )

    def test_preview_and_confirm_expand_multiple_ata_values_and_preserve_discipline(self):
        content = self.workbook(
            [("Flight Controls", "27; 28; 29-10", "not imported")],
            headers=("Pannel Name", "ATA Chaptre", "Responsible"),
        )

        preview = self.preview(content)
        confirmed = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["header_row"], 3)
        self.assertEqual(preview.data["created_count"], 2)
        self.assertEqual(preview.data["updated_count"], 1)
        self.assertEqual(preview.data["unmapped_columns"], ["Responsible"])
        self.assertEqual(confirmed.status_code, 201)
        panel = Panel.objects.get(project=self.project, name="Flight Controls")
        self.assertEqual(list(panel.ata_chapters.values_list("ata", flat=True)), ["27-00", "28-00", "29-10"])
        self.assertEqual(panel.ata_chapters.get(ata="27-00").discipline, "Systems")

    def test_same_ata_assigned_to_different_panels_is_rejected(self):
        content = self.workbook(
            [("Electrical", "24", ""), ("Avionics", "24-00", "")],
            title_rows=0,
        )

        preview = self.preview(content)

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["created_count"], 0)
        self.assertEqual(preview.data["rejected_count"], 2)
        self.assertFalse(Panel.objects.filter(project=self.project, ata="24-00").exists())

    def test_catalog_move_preview_becomes_stale_if_a_document_selects_the_chapter(self):
        content = self.workbook([("New panel", "27", "")], title_rows=0)
        preview = self.preview(content)
        self.assertEqual(preview.data["updated_count"], 1)
        doc = ComplianceDocument.objects.create(
            project=self.project, panel=self.existing, document_name="Review",
            cover_page=CoverPage.objects.create(project=self.project, number="CP"),
        )
        chapter = self.existing.ata_chapters.get()
        DocumentAtaChapter.objects.create(document=doc, ata=chapter.ata, panel_chapter=chapter)
        self.assertEqual(self.confirm(content, preview.data["confirmation_token"]).status_code, 409)
        revised = self.preview(content)
        self.assertEqual((revised.data["updated_count"], revised.data["rejected_count"]), (0, 1))
        self.assertEqual(self.existing.ata_chapters.get().pk, chapter.pk)

    def test_pending_legacy_allocation_preserves_its_chapter_until_completion(self):
        chapter = self.existing.ata_chapters.get()
        chapter.legacy_panel_id = 91
        chapter.save(update_fields=["legacy_panel_id"])
        allocation = CoverPageNumberAllocation.objects.create(
            project=self.project, actor=self.manager, client_operation_id=uuid4(), format_code="CP",
            request_hash="a" * 64, document_snapshot={"panel": 91},
        )
        content = self.workbook([("Replacement", "27", "")])
        self.assertEqual(self.preview(content).data["rejected_count"], 1)
        panel_url = f"/api/projects/blok30/organization/panels/{self.existing.pk}/"
        self.assertEqual(self.client.patch(panel_url, {"ata_chapters": []}, format="json").status_code, 409)
        self.assertEqual(self.client.delete(panel_url).status_code, 409)
        allocation.status = CoverPageNumberAllocation.Status.COMPLETED
        allocation.save(update_fields=["status"])
        self.assertEqual(self.preview(content).data["updated_count"], 1)

    def test_missing_required_headers_is_rejected_without_writes(self):
        content = self.workbook(
            [("Flight Controls", "27", "")],
            headers=("Panel", "Owner", "Ignored"),
            title_rows=0,
        )

        response = self.preview(content)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "PANEL_IMPORT_COLUMNS_MISSING")
        self.assertIn("ata", response.data["detail"])
        self.assertEqual(Panel.objects.filter(project=self.project).count(), 1)

    def test_viewer_cannot_preview_or_confirm_panel_import(self):
        self.client.force_authenticate(self.viewer)
        content = self.workbook([("Electrical", "24", "")], title_rows=0)

        preview = self.preview(content)
        confirmed = self.confirm(content, "not-a-token")

        self.assertEqual(preview.status_code, 403)
        self.assertEqual(confirmed.status_code, 403)

    def test_confirm_rejects_changed_workbook(self):
        first = self.workbook([("Electrical", "24", "")], title_rows=0)
        second = self.workbook([("Hydraulics", "29", "")], title_rows=0)
        preview = self.preview(first)

        response = self.confirm(second, preview.data["confirmation_token"])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "PANEL_IMPORT_PREVIEW_MISMATCH")

    def test_confirm_detects_panel_changes_after_preview(self):
        content = self.workbook([("Electrical", "24", "")], title_rows=0)
        preview = self.preview(content)
        Panel.objects.create(
            project=self.project,
            name="Concurrent panel",
            ata="24-00",
        )

        response = self.confirm(content, preview.data["confirmation_token"])

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "PANEL_IMPORT_VERSION_CONFLICT")
        self.assertEqual(
            Panel.objects.get(project=self.project, ata="24-00").name,
            "Concurrent panel",
        )
