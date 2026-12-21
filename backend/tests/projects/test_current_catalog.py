from tests.fixtures.workflow import CatalogTestMixin
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient

from compliance.models import DocumentStatus
from orgs.models import Project, ProjectRoleAssignment


class CurrentProjectCatalogTests(CatalogTestMixin, TestCase):
    def test_hrj_is_seeded_under_its_current_identity(self):
        self.assertEqual(Project.objects.get(slug="hrj", enabled=True).name, "HRJ")
        self.assertFalse(Project.objects.filter(slug="hjt").exists())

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
                    "order": 8, "label": "TC", "artwork": "gokbey",
                    "group": {"key": "gokbey_jandarma", "label": "Gökbey Jandarma"},
                }),
                ("gokbey_sivil", {
                    "order": 6, "label": "TC", "artwork": "gokbey",
                    "group": {"key": "gokbey_sivil", "label": "Gökbey Sivil"},
                }),
            ],
        )
        self.assertEqual(client.get("/api/projects/gokbey/compliance-documents/dashboard/").status_code, 404)

    def test_retired_catalog_entries_are_disabled_at_installation(self):
        self.assertEqual(set(Project.objects.filter(enabled=False).values_list("slug", flat=True)), {
            "ozgur", "piku", "havasoj", "gokbey", "hurkus", "hurjet", "aksungur", "iha", "hurkus_aviyonik",
        })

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
        self.assertFalse(model_admin.has_change_permission(request, project))
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request, project))
