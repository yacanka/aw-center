"""Architecture invariants for the canonical project catalog."""

from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from projects.constants import ALLOWED_PROJECT_CAPABILITIES
from projects.registry import get_project_definition, get_project_integration_definition


from tests.fixtures.workflow import CatalogTestMixin
from orgs.models import Project


class CatalogStartupTests(SimpleTestCase):
    def test_registry_and_configuration_load_without_database_access(self):
        import runpy

        for module in ("registry", "configuration", "catalog"):
            path = Path(settings.BASE_DIR) / "projects" / f"{module}.py"
            with self.subTest(module=module):
                runpy.run_path(str(path), run_name=f"projects.{module}_startup_check")

    def test_workflow_choices_match_installed_controllers(self):
        from integrations.jira.services.render_controllers import CONTROLLERS
        from projects.catalog import ProjectInput

        self.assertEqual(set(ProjectInput().fields["dcc_controller"].choices), set(CONTROLLERS))


class ProjectRegistryInvariantTests(CatalogTestMixin, TestCase):
    def test_capabilities_are_known_and_dcc_metadata_is_complete(self):
        for slug in Project.objects.values_list("slug", flat=True):
            definition = get_project_definition(slug)
            with self.subTest(slug=slug):
                self.assertFalse(set(definition.capabilities) - ALLOWED_PROJECT_CAPABILITIES)
                if "jira" in definition.capabilities:
                    private = get_project_integration_definition(slug)
                    self.assertTrue(private.dcc_template_name.endswith(".docx"))
                    self.assertTrue(private.mail_template_name)
                    self.assertIsNone(definition.dcc_template_name)

    def test_no_per_project_runtime_package_exists(self):
        projects_root = Path(settings.BASE_DIR) / "projects"
        forbidden = [slug for slug in Project.objects.values_list("slug", flat=True) if (projects_root / slug).exists()]
        self.assertEqual(forbidden, [])
