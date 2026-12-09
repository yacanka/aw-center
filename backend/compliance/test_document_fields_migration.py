from io import StringIO
from uuid import uuid4

from django.conf import settings
from django.core.management import call_command, CommandError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class ComplianceDocumentFieldsMigrationTests(TransactionTestCase):
    def test_number_identity_migration_and_preflight_report_legacy_conflicts(self):
        previous = [("compliance", "0007_document_panels")]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate(previous)
        apps = executor.loader.project_state(previous).apps
        project, _ = apps.get_model("orgs", "Project").objects.get_or_create(slug="hys", defaults={"name": "HYS"})
        cover = apps.get_model("compliance", "CoverPage").objects.create(project=project, number="CP")
        documents = apps.get_model("compliance", "ComplianceDocument").objects
        original = documents.create(
            project=project, cover_page=cover, document_name="First", document_name_key="first",
            document_no="TD-1", document_no_key="td-1",
        )
        duplicate = documents.create(
            project=project, cover_page=cover, document_name="Other", document_name_key="other",
            document_no=" td-1 ", document_no_key="td-1",
        )
        try:
            stderr = StringIO()
            with self.assertRaises(CommandError):
                call_command("check_compliance_identity", stderr=stderr)
            for pk in (original.pk, duplicate.pk):
                self.assertIn(str(pk), stderr.getvalue())
            with self.assertRaisesRegex(RuntimeError, "duplicate number"):
                MigrationExecutor(connection).migrate(latest)
        finally:
            duplicate.delete()
        # Historical model writes bypass normalized keys. Migration repairs these keys as well.
        documents.filter(pk=original.pk).update(document_no_key="")
        migrated = MigrationExecutor(connection).migrate(latest).apps
        self.assertEqual(migrated.get_model("compliance", "ComplianceDocument").objects.get(pk=original.pk).document_no_key, "td-1")

    def test_upgrade_preserves_documents_history_and_active_import_configuration(self):
        previous = [("compliance", "0004_revision_notification_identity")]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate(previous)
        old_apps = executor.loader.project_state(previous).apps
        project, _ = old_apps.get_model("orgs", "Project").objects.get_or_create(
            slug="ozgur", defaults={"name": "Özgür"},
        )
        actor = old_apps.get_model(settings.AUTH_USER_MODEL).objects.create(username="migration-field-actor")
        cover = old_apps.get_model("compliance", "CoverPage").objects.create(
            project_id=project.pk, number="COVER-7", issue="C",
        )
        document = old_apps.get_model("compliance", "ComplianceDocument").objects.create(
            project_id=project.pk, cover_page_id=cover.pk, name="Canlı belge", number="TD-9",
            issue="B", path="legacy document location", version=6,
        )
        history = old_apps.get_model("compliance", "HistoricalComplianceDocument").objects.create(
            id=document.pk, project_id=project.pk, cover_page_id=cover.pk,
            name="Önceki belge", number="TD-8", issue="A", path="legacy history location", version=5,
            created_at=document.created_at, updated_at=document.updated_at,
            history_date=timezone.now(), history_type="~", history_user_id=actor.pk,
        )
        mapping = old_apps.get_model("compliance", "DoorsImportMapping").objects.create(
            project_id=project.pk, module_path="/Register/A", successful_at=timezone.now(),
            mapping={"Title": "name", "No": "number", "Rev": "issue", "Cover": "cover_page_no", "Path": "path"},
            source_columns=["Title", "No", "Rev", "Cover", "Path"],
        )
        audit = old_apps.get_model("compliance", "ImportAudit").objects.create(
            project_id=project.pk, source_filename="register.xlsx",
            mapped_columns=[{"source": "Title", "target": "name"}, {"source": "Path", "target": "path"}],
        )
        job = old_apps.get_model("jobs", "Job").objects.create(
            owner_id=actor.pk, kind="compliance.allocate_cover_page_number", title="Numbering pending",
        )
        allocation = old_apps.get_model("compliance", "CoverPageNumberAllocation").objects.create(
            project_id=project.pk, actor_id=actor.pk, client_operation_id=uuid4(),
            request_hash="a" * 64, format_code="CP", current_job_id=job.pk,
            document_snapshot={
                "name": "Bekleyen belge", "number": "TD-10", "issue": "D", "path": "legacy draft location",
                "version": 6, "cover_page": {"issue": "C", "version": 2},
            },
        )

        executor = MigrationExecutor(connection)
        new_apps = executor.migrate(latest).apps
        documents = new_apps.get_model("compliance", "ComplianceDocument")
        migrated = documents.objects.get(pk=document.pk)
        self.assertEqual((migrated.document_name, migrated.document_no, migrated.document_issue, migrated.version),
                         ("Canlı belge", "TD-9", "B", 6))
        self.assertEqual(migrated.cover_page_id, cover.pk)
        self.assertEqual((migrated.cover_page.number, migrated.cover_page.issue), ("COVER-7", "C"))
        migrated_history = new_apps.get_model("compliance", "HistoricalComplianceDocument").objects.get(pk=history.pk)
        self.assertEqual((migrated_history.id, migrated_history.history_user_id), (document.pk, actor.pk))
        self.assertEqual((migrated_history.document_name, migrated_history.document_no,
                          migrated_history.document_issue, migrated_history.version), ("Önceki belge", "TD-8", "A", 5))
        for row in (migrated, migrated_history):
            with connection.cursor() as cursor:
                columns = {column.name for column in connection.introspection.get_table_description(
                    cursor, row._meta.db_table,
                )}
            self.assertTrue({"name", "number", "issue", "path"}.isdisjoint(columns))
        with self.assertRaises(IntegrityError), transaction.atomic():
            documents.objects.create(
                project_id=project.pk, cover_page_id=cover.pk, document_name="Canlı belge", document_no="TD-9",
                document_name_key=migrated.document_name_key,
                document_no_key=migrated.document_no_key,
            )

        migrated_mapping = new_apps.get_model("compliance", "DoorsImportMapping").objects.get(pk=mapping.pk)
        self.assertEqual(migrated_mapping.mapping, {
            "Title": "document_name", "No": "document_no", "Rev": "document_issue", "Cover": "cover_page_no",
        })
        self.assertEqual(migrated_mapping.source_columns, mapping.source_columns)
        self.assertEqual(
            new_apps.get_model("compliance", "ImportAudit").objects.get(pk=audit.pk).mapped_columns,
            audit.mapped_columns,
        )
        migrated_allocation = new_apps.get_model("compliance", "CoverPageNumberAllocation").objects.get(pk=allocation.pk)
        self.assertEqual(migrated_allocation.document_snapshot, {
            "document_name": "Bekleyen belge", "document_no": "TD-10", "document_issue": "D",
            "version": 6, "cover_page": {"issue": "C", "version": 2},
        })
        for field in ("current_job_id", "client_operation_id", "request_hash", "version", "status", "updated_at"):
            self.assertEqual(getattr(migrated_allocation, field), getattr(allocation, field))
