from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class PanelMigrationTests(TransactionTestCase):
    def test_canonical_panel_preserves_document_history_and_each_role_scope(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        before = [("orgs", "0005_panel_chapters"), ("compliance", "0007_document_panels")]
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate(before)
        apps = executor.loader.project_state(before).apps
        project, _ = apps.get_model("orgs", "Project").objects.get_or_create(slug="ozgur", defaults={"name": "Özgür"})
        panels = apps.get_model("orgs", "Panel").objects
        person = apps.get_model("orgs", "Person").objects.create(person_id="100001", name="Name", email="p@example.test")
        roles = apps.get_model("orgs", "ResponsibleAssignment").objects
        cover = apps.get_model("compliance", "CoverPage").objects.create(project=project, number="CP")
        documents = apps.get_model("compliance", "ComplianceDocument").objects
        history = apps.get_model("compliance", "HistoricalComplianceDocument").objects
        originals = []
        for index, (name, code) in enumerate([("Flight", "27-00"), ("flight", ""), (" FLIGHT ", "29-00")]):
            panel = panels.create(project=project, name=name, name_key="flight", ata=code, discipline=f"D{index}")
            role = roles.create(panel=panel, person=person, responsibility_role="AS")
            doc = documents.create(project=project, panel=panel, document_name=f"Doc {index}",
                                   document_name_key=f"doc {index}", cover_page=cover, version=7)
            revision = history.create(
                id=doc.pk, document_name=doc.document_name, project_id=project.pk, panel_id=panel.pk,
                cover_page_id=cover.pk, version=6, created_at=doc.created_at, updated_at=doc.updated_at,
                history_type="~", history_date=timezone.now(),
            )
            originals.append((panel, role, doc, revision))

        done = MigrationExecutor(connection).migrate(latest).apps
        canonical_id = originals[1][0].pk
        self.assertEqual(list(done.get_model("orgs", "Panel").objects.values_list("pk", flat=True)), [canonical_id])
        for panel, role, doc, revision in originals:
            scoped = done.get_model("orgs", "ResponsibleAssignment").objects.get(pk=role.pk)
            self.assertEqual(scoped.panel_id, canonical_id)
            if panel.ata:
                self.assertEqual(scoped.ata_chapter.ata, panel.ata)
                self.assertEqual(scoped.ata_chapter.discipline, panel.discipline)
                self.assertEqual(scoped.ata_chapter.legacy_panel_id, panel.pk)
            else:
                self.assertIsNone(scoped.ata_chapter_id)
            active = done.get_model("compliance", "ComplianceDocument").objects.get(pk=doc.pk)
            old = done.get_model("compliance", "HistoricalComplianceDocument").objects.get(pk=revision.pk)
            self.assertEqual((active.version, old.version, old.id), (7, 6, doc.pk))
            self.assertEqual((old.panel_id, active.panel_id), (canonical_id, canonical_id))
            self.assertEqual(list(active.panel_links.values_list("panel_id", flat=True)), [canonical_id])
            expected_codes = [panel.ata] if panel.ata else []
            self.assertEqual(list(active.ata_links.values_list("ata", flat=True)), expected_codes)
            self.assertEqual(old.panel_snapshot, active.panel_snapshot)
            self.assertEqual(old.panel_snapshot["panel_assignments"], [
                {"panel": canonical_id, "name": panel.name, "ata_chapters": expected_codes},
            ])
