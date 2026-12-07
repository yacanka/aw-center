"""Read-only project catalog/database alignment command tests."""

from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from orgs.models import Project


class ProjectRegistryDatabaseAlignmentTests(TestCase):
    def test_seeded_catalog_passes(self):
        call_command("check_project_registry")

    def test_compliance_variants_are_seeded_with_default_status(self):
        from compliance.models import DocumentStatus

        expected = {
            "havasoj_stc1": "Havasoj STC1",
            "havasoj_stc2": "Havasoj STC2",
            "hyeu": "HYEU",
            "hurkus_2_tc": "Hürkuş-2 TC",
            "hjt": "HJT",
            "hsp": "HSP",
            "navy": "Navy",
            "bkm": "BKM",
            "mmu": "MMU",
            "gokbey_jandarma_mc_tei": "Gökbey Jandarma MC TEI",
            "gokbey_sivil_mc_hems": "Gökbey Sivil MC HEMS",
            "ogm_sah_10_ton_gmh": "OGM SAH / 10 TON GMH",
        }
        for slug, name in expected.items():
            with self.subTest(slug=slug):
                project = Project.objects.get(slug=slug)
                self.assertEqual(project.name, name)
                self.assertTrue(project.enabled)
                self.assertEqual(
                    DocumentStatus.objects.get(project=project, value="unknown").label,
                    "Unknown",
                )

    def test_retired_hurjet_record_retains_its_name(self):
        project = Project.objects.get(slug="hurjet")

        self.assertEqual(project.name, "Hürjet")
        self.assertFalse(project.enabled)

    def test_missing_catalog_project_fails(self):
        Project.objects.filter(slug="ozgur").delete()
        with self.assertRaisesMessage(CommandError, "ozgur"):
            call_command("check_project_registry")

    def test_unknown_database_project_is_only_reported(self):
        Project.objects.create(name="Unknown", slug="unknown")
        stderr = StringIO()
        call_command("check_project_registry", stderr=stderr)
        self.assertIn("unknown", stderr.getvalue())

    def test_gokbey_variants_keep_their_slugs_and_are_the_tc_branches(self):
        for slug, name in (("gokbey_jandarma", "Gökbey Jandarma TC"), ("gokbey_sivil", "Gökbey Sivil TC")):
            project = Project.objects.get(slug=slug)
            self.assertTrue(project.enabled)
            self.assertEqual(project.name, name)
