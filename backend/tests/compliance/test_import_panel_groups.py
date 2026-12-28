from tests.fixtures.workflow import CatalogTestMixin
from io import BytesIO
import json
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Panel, Project
from compliance.imports import execute_source_plan, plan_fingerprint, prepare_plan, prepare_tabular_plan
from compliance.models import ComplianceDocument, CoverPage


class ImportPanelGroupTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.request = SimpleNamespace(user=get_user_model().objects.create_superuser("panel-editor"))

    def plan(self, rows, *, lock=False):
        return prepare_tabular_plan(
            enumerate(rows, 2), self.project, self.request, lock_existing=lock,
            mapping={"header_row": 1, "mapped_columns": [], "unmapped_columns": [], "missing_columns": []},
        )

    def test_structured_export_preserves_existing_prefixed_panel(self):
        panel = Panel.objects.create(project=self.project, name="06 - Systems", ata="27-00")
        cover = CoverPage.objects.create(project=self.project, number="C")
        ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Safety",
                                          document_no="S", panel=panel)
        client = APIClient()
        client.force_authenticate(self.request.user)
        exported = client.get("/api/projects/hys/compliance-documents/export/")
        self.assertEqual(exported.status_code, 200)
        preview = prepare_plan(BytesIO(exported.content), self.project, self.request)
        self.assertEqual(preview.errors, ())
        self.assertEqual(preview.panel_changes, ())
        self.assertEqual(preview.counts["unchanged_count"], 1)

    def test_planned_catalog_pairs_resolve_other_documents_on_the_first_import(self):
        Panel.objects.create(project=self.project, name="Systems", ata="21-00")
        rows = [
            {"document_name": "Evidence", "panel": "Systems\n06-Electrical", "ata": "21\n24"},
            {"document_name": "Uses new catalog pair", "panel": "Systems\nElectrical", "ata": "24"},
            {"document_name": "ATA only", "ata": "24"},
        ]
        preview = self.plan(rows)
        self.assertEqual(preview.errors, ())
        self.assertEqual(preview.warnings, ())
        execute_source_plan(
            self.project, self.request, plan_fingerprint(preview),
            prepare_locked=lambda: self.plan(rows, lock=True), audit_values={},
        )
        repeated = self.plan(rows)
        self.assertEqual(repeated.counts["unchanged_count"], 3)
        self.assertEqual(repeated.panel_changes, ())
        for doc in ComplianceDocument.objects.all():
            self.assertEqual(doc.ata_links.get(ata="24-00").panel_chapter.panel.name, "Electrical")

    def test_group_uses_row_evidence_unless_another_row_contradicts_the_assignment(self):
        cover = CoverPage.objects.create(project=self.project, number="C")
        doc = ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Safety",
                                                document_no="S")
        common = {"document_name": "Safety", "document_no": "S", "id": str(doc.pk)}
        rows = [
            {**common, "panel": "Systems", "ata": "27"},
            {**common, "panel": "", "ata": "27"},
        ]
        plan = self.plan(rows)
        self.assertEqual(plan.warnings, ())
        self.assertEqual(plan.rows[0].panel_state["panel_assignments"][0]["ata_chapters"], ["27-00"])

        rows[1]["panel_assignments"] = json.dumps({
            "panel_assignments": [{"name": "Systems", "ata_chapters": []}],
            "unassigned_ata_chapters": ["27-00"],
        })
        # Clearing the visible panel supersedes the hidden row's assignment evidence.
        plan = self.plan(rows)
        self.assertEqual(plan.warnings, ())
        self.assertEqual(plan.rows[0].panel_state["panel_assignments"][0]["ata_chapters"], ["27-00"])

        rows[1]["panel"] = "Systems"
        plan = self.plan(rows)
        self.assertEqual(plan.rows[0].panel_state["unassigned_ata_chapters"], ["27-00"])
        self.assertEqual(plan.warnings[0]["fields"], {"ata": ["27-00"]})

    def test_blank_structured_column_clears_assignments_while_omitting_it_preserves_them(self):
        panel = Panel.objects.create(project=self.project, name="Systems", ata="27-00")
        cover = CoverPage.objects.create(project=self.project, number="C")
        ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Safety",
                                          document_no="S", panel=panel)
        row = {"document_name": "Safety", "document_no": "S"}
        self.assertEqual(self.plan([row]).counts["unchanged_count"], 1)
        plan = self.plan([{**row, "id": str(ComplianceDocument.objects.get().pk), "panel_assignments": None}])
        self.assertEqual(plan.counts["updated_count"], 1)
        self.assertEqual(plan.rows[0].panel_state, {"panel_assignments": [], "unassigned_ata_chapters": []})

    def test_ata_only_update_preserves_an_existing_empty_panel_selection(self):
        Panel.objects.create(project=self.project, name="Systems", ata="27-00")
        cover = CoverPage.objects.create(project=self.project, number="C")
        ComplianceDocument.objects.create(project=self.project, cover_page=cover, document_name="Safety")
        plan = self.plan([{"document_name": "Safety", "ata": "27"}])
        self.assertEqual(plan.rows[0].panel_state,
                         {"panel_assignments": [], "unassigned_ata_chapters": ["27-00"]})
