"""Contract tests for the portable Dashboard reader against a migrated AW Center database."""

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase as UnitTestCase, skipUnless
from unittest.mock import patch

from django.db import connection
from django.test import TestCase

from orgs.models import Panel, Project, ProjectCapability
from tests.fixtures.workflow import seed_projects

from compliance.dashboard import build_dashboard, build_dashboard_risk_page
from compliance.dashboard_analytics import RiskPageQuery
from compliance.models import CertificationTargetRevision
from compliance.models import ComplianceDocument, CoverPage, DocumentAtaChapter, DocumentPanel, DocumentStatus, WorkflowEvent
from compliance.offline_reader import DashboardReader, DashboardReadError, ProjectNotFound


class SourceSelectionTests(UnitTestCase):
    def test_missing_invalid_and_unrelated_files_have_safe_errors(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "selected.sqlite3"
            reader = DashboardReader(path)
            with self.assertRaises(DashboardReadError):
                reader.projects()
            self.assertFalse(path.exists())
            path.write_bytes(b"not an SQLite file")
            with self.assertRaises(DashboardReadError) as invalid:
                reader.projects()
            self.assertNotIn(str(path), str(invalid.exception))
            path.unlink()
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE other(id integer)")
            with self.assertRaises(DashboardReadError):
                reader.projects()


@skipUnless(connection.vendor == "sqlite", "The desktop source format is a migrated SQLite database.")
class OfflineParityTests(TestCase):
    def setUp(self):
        seed_projects()
        self.project = Project.objects.get(slug="hys")
        self.other = Project.objects.get(slug="aesa")
        self.cover = CoverPage.objects.create(project=self.project, number="CP-TEST", issue="2")
        panel = Panel.objects.create(project=self.project, name="Systems", ata="27")
        other_panel = Panel.objects.create(project=self.project, name="Avionics", ata="28")
        self.other_panel = other_panel
        self.today = date(2026, 7, 22)
        self.now = datetime(2026, 7, 21, 22, tzinfo=timezone.utc)
        day = timedelta(days=1)
        DocumentStatus.objects.create(project=self.project, value="review", label="Custom review")
        CertificationTargetRevision.objects.create(project=self.project, version=1, tc_date=self.today)
        CertificationTargetRevision.objects.create(project=self.project, version=2, stc_date=self.today + day)
        CertificationTargetRevision.objects.create(project=self.other, version=3, tc_date=self.today)
        self.doc = ComplianceDocument.objects.create(
            project=self.project, document_name="Reference", cover_page=self.cover,
            document_no="D-1", document_issue="3", company="Alpha Systems",
            panel=panel, status="review", cat="  A\u00a0", moc="2", release_date=self.today - day,
            target_date=self.today - 80 * day,
            notes="Private notes",
        )
        WorkflowEvent.objects.bulk_create([
            WorkflowEvent(document=self.doc, sequence=seq, status=status, effective_date=self.today - age * day)
            for seq, status, age in [(2, "authority_review", 3), (1, "to_be_issued", 10)]
        ])
        for member in (panel, other_panel):
            DocumentPanel.objects.create(document=self.doc, panel=member)
            chapter = member.ata_chapters.get()
            DocumentAtaChapter.objects.create(document=self.doc, panel_chapter=chapter, ata=chapter.ata)
        DocumentAtaChapter.objects.create(document=self.doc, ata="99-00")
        self.late = ComplianceDocument.objects.create(
            project=self.project, document_name="Replanned", cover_page=self.cover, panel=other_panel,
            target_date=self.today + day, revised_target_date=self.today - day,
        )
        self.unassigned = ComplianceDocument.objects.create(
            project=self.project, document_name="Unassigned document", cover_page=self.cover, target_date=self.today,
        )
        ComplianceDocument.objects.create(
            project=self.project, document_name="Removed", cover_page=self.cover,
        ).delete()
        other_cover = CoverPage.objects.create(project=self.other, number="CP-OTHER")
        ComplianceDocument.objects.create(project=self.other, document_name="Other", cover_page=other_cover)
        Project.objects.filter(slug="mmu").update(enabled=False)
        Project.objects.filter(slug="hurkus").update(enabled=True)
        Project.objects.create(slug="unknown-local-project", name="Out of catalog")

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "başvuru #1.sqlite3"
        # Serialize this TestCase's uncommitted fixtures, preserving the real migrated schema.
        self.path.write_bytes(connection.connection.serialize())
        self.reader = DashboardReader(self.path)

    def test_all_dashboard_scopes_dates_and_document_drilldowns_match_the_web(self):
        before = self.path.read_bytes()
        with patch("compliance.offline_reader.datetime", wraps=datetime) as clock:
            clock.now.side_effect = lambda tz: self.now.astimezone(tz)
            with patch("compliance.dashboard.timezone.now", return_value=self.now):
                expected = build_dashboard(self.project, today=self.today)
            self.assertEqual(expected["certification_targets"], {
                "tc_date": None, "stc_date": "2026-07-23", "version": 2,
            })
            self.assertEqual(self.reader.dashboard(self.project.slug), expected)
            docs = self.reader.documents(self.project.slug)
        self.assertEqual(len(docs), expected["total"])
        rows = {item["id"]: item for item in docs}
        self.assertEqual(rows[str(self.doc.pk)], {
            "id": str(self.doc.pk), "document_name": "Reference", "document_no": "D-1", "document_issue": "3",
            "company": "Alpha Systems", "risk_level": "low", "quality_issues": ["unchecked_stage"],
            "status": "review", "panel": "Avionics, Systems", "panel_id": str(self.other_panel.pk),
            "ata": "27-00, 28-00, 99-00", "unassigned_atas": ["99-00"],
            "panel_memberships": [
                {"id": str(self.other_panel.pk), "panel": "Avionics", "atas": ["28-00"]},
                {"id": str(self.doc.panel_id), "panel": "Systems", "atas": ["27-00"]},
            ],
            "cover_page_no": "CP-TEST", "cover_page_issue": "2", "cat": "  A\u00a0", "trimmed_cat": "A",
            "moc": "2", "delivery_bucket": "issued:review", "target_date": "2026-05-03",
            "revised_target_date": None, "release_date": "2026-07-21",
        })
        self.assertEqual(rows[str(self.late.pk)]["delivery_bucket"], "delayed")
        self.assertEqual(rows[str(self.late.pk)]["company"], "")
        self.assertEqual(rows[str(self.unassigned.pk)]["panel_id"], "unassigned")
        self.assertEqual(rows[str(self.unassigned.pk)]["delivery_bucket"], "expected")
        self.assertEqual(self.path.read_bytes(), before)

    def test_presentation_parity_and_methods_in_new_and_legacy_snapshots(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""UPDATE compliance_compliancedocument SET moc = 'M', moc_values = '["4","6"]'
                          WHERE id = ?""", (self.late.pk.hex,))
            db.execute("UPDATE compliance_documentstatus SET publication_stage='pre' WHERE value='review'")
        with patch("compliance.offline_reader.datetime", wraps=datetime) as clock:
            clock.now.side_effect = lambda tz: self.now.astimezone(tz)
            snapshot = self.reader.presentation(self.project.slug)
            self.assertEqual(snapshot["summary"], self.reader.dashboard(self.project.slug))
            self.assertEqual(snapshot["summary"]["data_quality"]["unexpected_release"], 1)
            self.assertEqual(snapshot["summary"]["unissued_moc_counts"], {"4": 1, "6": 1, "": 1})
            self.assertEqual(snapshot["overdue"][0]["document_id"], str(self.late.pk))
            self.assertFalse(snapshot["can_view_assignments"])
            self.assertEqual(snapshot["assignments"], [])
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("ALTER TABLE compliance_compliancedocument RENAME COLUMN moc_values TO legacy_moc_values")
                db.execute("ALTER TABLE compliance_documentstatus RENAME COLUMN publication_stage TO legacy_stage")
            old = self.reader.presentation(self.project.slug)
            self.assertEqual(old["summary"]["unissued_moc_counts"], {"M": 1, "": 1})
            self.assertEqual(old["summary"]["data_quality"]["unchecked_moc"], 1)

    def test_legacy_snapshot_without_company_is_read_only_and_returns_empty_company(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE compliance_compliancedocument RENAME COLUMN company TO legacy_company")
        before = self.path.read_bytes()
        reader = DashboardReader(self.path, immutable=True)
        rows = reader.documents(self.project.slug)
        self.assertEqual({row["company"] for row in rows}, {""})
        self.assertEqual(reader.dashboard(self.project.slug)["total"], len(rows))
        self.assertEqual(self.path.read_bytes(), before)

    def test_company_must_be_bounded_text_in_the_selected_database(self):
        for value in (b"binary", "x" * 129):
            with self.subTest(value=type(value)):
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute("UPDATE compliance_compliancedocument SET company = ?", (value,))
                with self.assertRaises(DashboardReadError):
                    self.reader.documents(self.project.slug)

    def test_legacy_snapshot_without_membership_tables_reads_its_scalar_ata(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            for table in ("compliance_documentatachapter", "compliance_documentpanel", "orgs_panelatachapter"):
                db.execute(f"DROP TABLE {table}")
            db.execute("UPDATE orgs_panel SET ata='27' WHERE id=?", (self.doc.panel_id,))
            db.execute("UPDATE orgs_panel SET name='Systems' WHERE id=?", (self.other_panel.pk,))
        reader = DashboardReader(self.path, immutable=True)
        docs = {row["id"]: row for row in reader.documents(self.project.slug)}
        self.assertEqual(docs[str(self.doc.pk)]["panel_memberships"], [
            {"id": str(self.doc.panel_id), "panel": "Systems", "atas": ["27"]},
        ])
        group = next(row for row in reader.dashboard(self.project.slug)["panel_groups"] if row["panel"] == "Systems")
        self.assertEqual(group["analytics"]["total"], 2)
        self.assertIsNone(group["panel_id"])

    def test_ranked_risk_pages_match_web_scope_and_leave_the_sqlite_source_unchanged(self):
        ComplianceDocument.objects.bulk_create([
            ComplianceDocument(project=self.project, cover_page=self.cover, panel_id=self.doc.panel_id,
                               document_name=f"Overdue {index:02}", status="to_be_issued",
                               target_date=date(2025, 1, 1))
            for index in range(27)
        ])
        medium = ComplianceDocument.objects.create(
            project=self.project, cover_page=self.cover, panel_id=self.doc.panel_id,
            document_name="Approaching", company="Beta", status="to_be_issued", target_date=self.today,
        )
        self.path.write_bytes(connection.connection.serialize())
        before = self.path.read_bytes()
        scope = {"panel_id": str(self.doc.panel_id), "ata": "27-00"}
        with patch("compliance.offline_reader.datetime", wraps=datetime) as clock, patch(
            "compliance.dashboard.timezone.localdate", return_value=self.today,
        ):
            clock.now.side_effect = lambda tz: self.now.astimezone(tz)
            page = self.reader.risks("hys", query=RiskPageQuery(page=2, **scope))
            self.assertEqual(page, build_dashboard_risk_page(self.project, RiskPageQuery(page=2, **scope)))
            self.assertGreater(page["count"], 25)
            cover_scope = RiskPageQuery(page=2, cover_page_no="CP-TEST")
            self.assertEqual(self.reader.risks("hys", query=cover_scope), build_dashboard_risk_page(self.project, cover_scope))
            self.assertEqual(self.reader.risks("hys", query=RiskPageQuery(cover_page_no="CP-OTHER"))["count"], 0)
            filtered = self.reader.risks("hys", query=RiskPageQuery(level="medium", **scope))
            self.assertEqual([row["document_id"] for row in filtered["results"]], [str(medium.pk)])
            self.assertEqual(filtered["results"][0]["company"], "Beta")
        self.assertEqual(self.path.read_bytes(), before)

    def test_source_rejects_partial_membership_schema_or_membership_view(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE compliance_documentpanel RENAME TO hidden_panel_links")
        with self.assertRaises(DashboardReadError):
            self.reader.projects()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE VIEW compliance_documentpanel AS SELECT * FROM hidden_panel_links")
        with self.assertRaises(DashboardReadError):
            self.reader.documents(self.project.slug)

    def test_project_list_and_direct_lookups_use_same_enabled_capability_scope(self):
        numbering = Project.objects.create(slug="numbering", name="Numbering")
        ProjectCapability.objects.create(project=numbering, domain="numarator")
        ProjectCapability.objects.create(project=self.project, domain="numarator")
        self.path.write_bytes(connection.connection.serialize())
        projects = self.reader.projects()
        self.assertEqual(next(row for row in projects if row["slug"] == self.project.slug)["selection"], {
            "order": 13, "label": "HYS", "group": {"key": "ozgur", "label": "Özgür"},
        })
        for slug in ("mmu", "hurkus", "numbering", "unknown-local-project", self.project.slug + "'"):
            self.assertNotIn(slug, [project["slug"] for project in projects])
            for operation in (self.reader.dashboard, self.reader.documents):
                with self.subTest(slug=slug, operation=operation), self.assertRaises(ProjectNotFound):
                    operation(slug)

    def test_project_name_and_settings_come_from_the_selected_database(self):
        project = Project.objects.create(slug="new_tc", name="New project", order=100)
        ProjectCapability.objects.create(project=project, domain="certification")
        cover = CoverPage.objects.create(project=project, number="NEW-COVER")
        document = ComplianceDocument.objects.create(project=project, cover_page=cover, document_name="New record")
        self.path.write_bytes(connection.connection.serialize())
        before = self.path.read_bytes()
        self.assertEqual(self.reader.projects()[-1], {
            "slug": "new_tc", "name": "New project", "office": False,
            "selection": {"label": "New project", "order": 100, "group": None},
        })
        self.assertEqual(self.reader.dashboard("new_tc")["total"], 1)
        with self.assertRaises(ProjectNotFound):
            self.reader.presentation("new_tc")
        self.assertEqual([row["id"] for row in self.reader.documents("new_tc")], [str(document.pk)])
        self.assertEqual(self.path.read_bytes(), before)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE orgs_project SET name = 'Renamed', label = 'New label' WHERE id = ?", (project.pk,))
        self.assertEqual(self.reader.projects()[-1]["name"], "Renamed")
        self.assertEqual(self.reader.projects()[-1]["selection"]["label"], "New label")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE orgs_projectcapability SET domain = 'jira' WHERE project_id = ?", (project.pk,))
        self.assertNotIn("new_tc", [row["slug"] for row in self.reader.projects()])
        with self.assertRaises(ProjectNotFound):
            self.reader.documents("new_tc")

    def test_external_database_cannot_supply_an_unsafe_project_code_or_artwork_path(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE orgs_project SET artwork = '../other' WHERE id = ?", (self.project.pk,))
        project = next(item for item in self.reader.projects() if item["slug"] == self.project.slug)
        self.assertNotIn("artwork", project["selection"])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE orgs_project SET slug = '../other' WHERE id = ?", (self.project.pk,))
        with self.assertRaises(DashboardReadError):
            self.reader.projects()

    def test_missing_module_metadata_fails_closed(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE orgs_projectcapability RENAME TO unsupported")
        with self.assertRaises(DashboardReadError):
            self.reader.projects()

    def test_real_changes_visible_at_next_read_and_source_is_query_only(self):
        with self.reader._snapshot() as (db, _):
            self.assertEqual(db.execute("PRAGMA trusted_schema").fetchone()[0], 0)
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("UPDATE orgs_project SET enabled = 0")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE orgs_project SET enabled = 0 WHERE slug = ?", (self.project.slug,))
        self.assertNotIn(self.project.slug, [row["slug"] for row in self.reader.projects()])

    def test_live_reads_see_committed_wal_changes_but_not_uncommitted_changes(self):
        with closing(sqlite3.connect(self.path)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            writer.execute("UPDATE orgs_project SET name = 'First' WHERE slug = ?", (self.project.slug,))
            writer.commit()
            writer.execute("UPDATE orgs_project SET name = 'Second' WHERE slug = ?", (self.project.slug,))
            self.assertEqual(next(row["name"] for row in self.reader.projects() if row["slug"] == self.project.slug), "First")
            writer.commit()
            self.assertEqual(next(row["name"] for row in self.reader.projects() if row["slug"] == self.project.slug), "Second")

    def test_finalized_backup_is_checked_before_use_and_needs_no_sidecars(self):
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
        reader = DashboardReader(self.path, immutable=True)
        self.assertIn(self.project.slug, [row["slug"] for row in reader.projects()])
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        with closing(sqlite3.connect(self.path)) as db:
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            root_page = db.execute(
                "SELECT rootpage FROM sqlite_schema WHERE name='compliance_workflowevent'"
            ).fetchone()[0]
        # Damage a register page in this disposable backup while retaining a valid schema/header.
        with self.path.open("r+b") as backup:
            backup.seek((root_page - 1) * page_size)
            backup.write(b"\x00")
        with self.assertRaises(DashboardReadError):
            reader.projects()

    def test_source_rejects_view_in_place_of_a_register_table_before_selection(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE compliance_workflowevent RENAME TO incompatible")
            db.execute("CREATE VIEW compliance_workflowevent AS SELECT * FROM incompatible")
        with self.assertRaises(DashboardReadError):
            self.reader.projects()
