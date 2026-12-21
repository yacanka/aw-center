"""Tests for the technical project capability catalog."""

from django.test import TestCase

from projects.registry import (
    GOKBEY_DCC_CONTROLLER,
    UnknownProjectDefinitionError,
    find_project_by_jira_component,
    get_project_definition,
    get_project_integration_definition,
    get_project_definitions_by_capability,
)


from tests.fixtures.workflow import CatalogTestMixin
from orgs.models import Project


class ProjectRegistryTests(CatalogTestMixin, TestCase):
    def test_empty_jira_component_does_not_match_compliance_only_projects(self):
        for component in ("", "   "):
            with self.subTest(component=component):
                self.assertIsNone(find_project_by_jira_component(component))

    def test_catalog_contains_exact_production_projects(self):
        self.assertEqual(
            set(Project.objects.values_list("slug", flat=True)),
            {
                "ozgur",
                "piku",
                "aesa",
                "havasoj",
                "hys",
                "blok30",
                "blok4050",
                "gokbey",
                "hurjet",
                "gokbey_jandarma",
                "gokbey_sivil",
                "hurkus",
                "havasoj_stc1",
                "havasoj_stc2",
                "hyeu",
                "hurkus_aviyonik",
                "hrj",
                "hsp",
                "navy",
                "bkm",
                "mmu",
                "aksungur",
                "iha",
                "gokbey_jandarma_mc_tei",
                "gokbey_sivil_mc_hems",
                "hurkus_2_tc",
                "ogm_sah_10_ton_gmh",
            },
        )

    def test_catalog_exposes_only_technical_metadata(self):
        forbidden = {"display_name", "enabled", "app_label", "url_prefix", "tags"}
        for slug in Project.objects.values_list("slug", flat=True):
            definition = get_project_definition(slug)
            self.assertTrue(definition.capabilities)
            self.assertIsNone(definition.jira_component)
            if "jira" in definition.capabilities:
                self.assertTrue(get_project_integration_definition(definition.slug).jira_component)
            self.assertTrue(forbidden.isdisjoint(vars(definition)))

    def test_lookup_and_capability_filter_are_explicit(self):
        self.assertEqual(get_project_definition(" OZGUR ").slug, "ozgur")
        with self.assertRaises(UnknownProjectDefinitionError):
            get_project_definition("unknown")
        self.assertEqual(
            {item.slug for item in get_project_definitions_by_capability(" JIRA ")},
            {
                "ozgur", "piku", "aesa", "havasoj", "hys", "blok30", "blok4050",
                "gokbey", "hurjet", "gokbey_jandarma", "gokbey_sivil", "hurkus",
            },
        )
        self.assertEqual(find_project_by_jira_component(" aesa ").slug, "aesa")
        self.assertIsNone(find_project_by_jira_component("unknown"))
        self.assertEqual(
            get_project_definition("gokbey").dcc_controller,
            GOKBEY_DCC_CONTROLLER,
        )
        self.assertEqual(get_project_integration_definition("hurjet").jira_component, "HURJET")
        self.assertEqual(
            get_project_integration_definition("hurjet").dcc_template_name,
            "hurjet_dcc_template.docx",
        )
