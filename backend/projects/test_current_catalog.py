from datetime import date
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from compliance.models import ComplianceDocument, CoverPage, DocumentStatus
from management_reports.models import ReportSnapshot
from management_reports.services import scope_key
from orgs.models import Project, ProjectRoleAssignment


class CurrentProjectCatalogTests(TestCase):
    def test_hrj_rename_preserves_project_relations_and_saved_report_scope(self):
        project = Project.objects.get(slug__in=("hjt", "hrj"))
        Project.objects.filter(pk=project.pk).update(slug="hjt", name="HJT")
        user = get_user_model().objects.create_user("rename-role")
        role = ProjectRoleAssignment.objects.create(project=project, user=user, domain="compliance", role="viewer")
        cover = CoverPage.objects.create(project=project, number="Rename")
        document = ComplianceDocument.objects.create(project=project, cover_page=cover, document_name="HJT record")
        revision = document.history.get()
        snapshot = ReportSnapshot.objects.create(
            owner=user, captured_at=timezone.now(), week_start=date(2026, 12, 7),
            scope_key=scope_key(["hjt", "hsp"]), project_slugs=["hjt", "hsp"],
            payload={
                "title": "HJT historical report", "project_slugs": ["hjt", "hsp"],
                "projects": [{"slug": "hjt", "display_name": "HJT", "document_count": 1}],
                "priorities": [{"project_slug": "hjt", "project_name": "HJT", "document_name": "HJT record"}],
            },
        )
        schema_editor = SimpleNamespace(connection=connection)
        import_module("orgs.migrations.0008_rename_hjt_to_hrj").rename_project(apps, schema_editor)
        import_module("management_reports.migrations.0002_rename_hrj_scope").rename_project_scope(apps, schema_editor)

        project.refresh_from_db()
        self.assertEqual((project.slug, project.name), ("hrj", "HRJ"))
        self.assertFalse(Project.objects.filter(slug="hjt").exists())
        self.assertTrue(project.role_assignments.filter(pk=role.pk).exists())
        self.assertTrue(project.compliance_documents.filter(pk=document.pk).exists())
        self.assertEqual(document.history.get().history_id, revision.history_id)
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.project_slugs, ["hrj", "hsp"])
        self.assertEqual(snapshot.scope_key, scope_key(["hrj", "hsp"]))
        self.assertEqual(snapshot.payload, {
            "title": "HJT historical report", "project_slugs": ["hrj", "hsp"],
            "projects": [{"slug": "hrj", "display_name": "HRJ", "document_count": 1}],
            "priorities": [{"project_slug": "hrj", "project_name": "HRJ", "document_name": "HJT record"}],
        })

    def test_seeded_active_catalog_and_new_project_defaults(self):
        self.assertEqual(set(Project.objects.filter(enabled=True).values_list("slug", flat=True)), {
            "blok30", "blok4050", "hys", "aesa",
            "gokbey_jandarma", "gokbey_jandarma_mc_tei",
            "gokbey_sivil", "gokbey_sivil_mc_hems",
            "havasoj_stc1", "havasoj_stc2", "bkm",
            "hurkus_2_tc", "hyeu", "hrj", "hsp", "navy", "mmu", "ogm_sah_10_ton_gmh",
        })
        self.assertEqual(
            DocumentStatus.objects.get(project__slug="hurkus_2_tc", value="unknown").label,
            "Unknown",
        )

    def test_selection_orders_dashboard_cards_and_preserves_their_branches(self):
        user = get_user_model().objects.create_superuser("dashboard-card-order")
        client = APIClient()
        client.force_authenticate(user)
        projects = client.get("/api/projects/").json()
        self.assertEqual(
            [item["slug"] for item in sorted(projects, key=lambda item: item["selection"]["order"])],
            [
                "mmu", "hrj", "hsp", "navy", "hurkus_2_tc", "hyeu",
                "gokbey_sivil", "gokbey_sivil_mc_hems", "gokbey_jandarma", "gokbey_jandarma_mc_tei",
                "ogm_sah_10_ton_gmh", "blok30", "blok4050", "hys", "aesa",
                "havasoj_stc1", "havasoj_stc2", "bkm",
            ],
        )

    def test_selection_distinguishes_the_two_tc_projects_and_hides_retirements(self):
        user = get_user_model().objects.create_user("current-catalog")
        for slug in ("gokbey_jandarma", "gokbey_sivil", "gokbey"):
            ProjectRoleAssignment.objects.create(
                project=Project.objects.get(slug=slug), user=user, domain="compliance", role="viewer",
            )
        client = APIClient()
        client.force_authenticate(user)

        payload = client.get("/api/projects/").json()
        self.assertEqual(
            [(item["slug"], item["selection"]) for item in payload],
            [
                ("gokbey_jandarma", {
                    "order": 8, "label": "TC",
                    "group": {"key": "gokbey_jandarma", "label": "Gökbey Jandarma"},
                }),
                ("gokbey_sivil", {
                    "order": 6, "label": "TC",
                    "group": {"key": "gokbey_sivil", "label": "Gökbey Sivil"},
                }),
            ],
        )
        self.assertEqual(client.get("/api/projects/gokbey/compliance-documents/dashboard/").status_code, 404)

    def test_retirement_keeps_documents_history_and_role_assignments_in_place(self):
        project = Project.objects.get(slug="ozgur")
        Project.objects.filter(pk=project.pk).update(enabled=True)
        user = get_user_model().objects.create_user("existing-role")
        role = ProjectRoleAssignment.objects.create(
            project=project, user=user, domain="compliance", role="viewer",
        )
        cover = CoverPage.objects.create(project=project, number="Existing")
        document = ComplianceDocument.objects.create(project=project, cover_page=cover, document_name="Existing")
        revision = document.history.get()
        migration = import_module("orgs.migrations.0007_replace_active_project_catalog")

        migration.replace_active_project_catalog(apps, SimpleNamespace(connection=connection))

        project.refresh_from_db()
        self.assertFalse(project.enabled)
        self.assertTrue(project.role_assignments.filter(pk=role.pk).exists())
        self.assertTrue(project.compliance_documents.filter(pk=document.pk).exists())
        self.assertEqual(document.history.get().history_id, revision.history_id)

    def test_admin_role_form_only_offers_active_projects_for_new_assignments(self):
        request = RequestFactory().get("/admin/orgs/projectroleassignment/add/")
        request.user = get_user_model().objects.create_superuser("catalog-admin")
        model_admin = admin.site.get_model_admin(ProjectRoleAssignment)
        choices = model_admin.get_form(request)().fields["project"].queryset
        self.assertEqual(choices.count(), 18)
        self.assertFalse(choices.filter(slug="ozgur").exists())

    def test_project_admin_cannot_reactivate_retired_projects(self):
        project = Project.objects.get(slug="ozgur")
        request = RequestFactory().get(f"/admin/orgs/project/{project.pk}/change/")
        request.user = get_user_model().objects.create_superuser("retirement-admin")
        model_admin = admin.site.get_model_admin(Project)
        form_class = model_admin.get_form(request, project)
        form = form_class({"slug": project.slug, "name": project.name, "enabled": True}, instance=project)
        self.assertIn("enabled", form.errors)
