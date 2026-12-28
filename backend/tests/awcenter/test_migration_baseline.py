"""Fresh installs own the current schema without retired application identities."""

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.test import TestCase

from compliance.models import ComplianceDocument, DocumentFollow, DocumentStatus, RevisionCheck, WorkflowEvent
from integrations.models import JiraTrackedIssue
from orgs.models import Project


class FreshMigrationBaselineTests(TestCase):
    def test_project_apps_start_with_the_current_schema(self):
        loader = MigrationLoader(connection)
        for label in (
            "attention", "automations", "compliance", "ddf", "integrations", "jobs",
            "management_reports", "orgs", "pptxgallery", "releases", "users",
        ):
            with self.subTest(app=label):
                root = (label, "0001_baseline_20261228")
                self.assertEqual(loader.graph.root_nodes(label), [root])
                self.assertTrue(loader.disk_migrations[root].initial)
                self.assertFalse(loader.disk_migrations[root].replaces)

    def test_initial_register_and_organization_need_no_follow_up_schema_changes(self):
        initial = MigrationLoader(connection).project_state([("compliance", "0001_baseline_20261228")]).apps
        document = initial.get_model("compliance", "ComplianceDocument")
        self.assertTrue({"company_key", "panel_key", "moc_values"} <= {field.name for field in document._meta.fields})
        self.assertEqual(document._meta.get_field("responsible").max_length, 1024)
        for name in ("ComplianceDocument", "HistoricalComplianceDocument"):
            model = initial.get_model("compliance", name)
            self.assertFalse({"is_archived", "archived_at", "archived_by", "archive_reason"} &
                             {field.name for field in model._meta.fields})
        role = initial.get_model("orgs", "ProjectRoleAssignment")
        self.assertTrue({"can_read", "can_edit", "can_add", "can_delete", "can_integrate"} <=
                        {field.name for field in role._meta.fields})

    def test_fresh_schema_never_installs_retired_automation_models(self):
        loader = MigrationLoader(connection)
        self.assertFalse(any(label == "word" for label, _ in loader.graph.nodes))
        initial = loader.project_state([("jobs", "0001_baseline_20261228")]).apps
        job = initial.get_model("jobs", "Job")
        self.assertFalse({"workflow_step", "workflow_run"} & {field.name for field in job._meta.fields})
        self.assertFalse({"workflowrun", "workflowrunevent"} & set(initial.all_models["jobs"]))
        self.assertFalse(ContentType.objects.filter(
            app_label__in=["word", "jobs"], model__in=["workflowrun", "workflowrunevent", "documentanalysisusercontent"],
        ).exists())
        self.assertFalse({
            "jobs_workflowrun", "jobs_workflowrunevent", "word_documentanalysisusercontent",
        } & set(connection.introspection.table_names()))

    def test_jira_schema_has_no_dependency_on_retired_application(self):
        loader = MigrationLoader(connection)
        self.assertFalse(apps.is_installed("integrations.jira.legacy_dcc"))
        self.assertFalse(any(label == "dcc" for label, _ in loader.graph.nodes))
        self.assertFalse(ContentType.objects.filter(app_label="dcc").exists())
        permission = Permission.objects.get(
            content_type__app_label="integrations", codename="view_jiratrackedissue",
        )
        self.assertEqual(permission.content_type.model_class(), JiraTrackedIssue)

    def test_fresh_install_has_an_empty_catalog(self):
        self.assertTrue(Group.objects.filter(name="Dashboard User").exists())
        self.assertFalse(Project.objects.exists())
        self.assertFalse(DocumentStatus.objects.exists())

    def test_fresh_compliance_schema_uses_personal_follows_without_retired_models(self):
        tables = set(connection.introspection.table_names())
        self.assertTrue({DocumentFollow._meta.db_table, RevisionCheck._meta.db_table} <= tables)
        retired = {"reviewtask", "trackingprofile", "notificationpolicy", "notificationlog"}
        self.assertFalse({"compliance_" + name for name in retired} & tables)
        self.assertNotIn("compliance_trackingprofile_responsible_people", tables)
        self.assertFalse(ContentType.objects.filter(app_label="compliance", model__in=retired).exists())
        with connection.cursor() as cursor:
            columns = connection.introspection.get_table_description(cursor, WorkflowEvent._meta.db_table)
        self.assertNotIn("next_action_due_date", {column.name for column in columns})

    def test_fresh_install_scopes_both_document_identities_to_the_panel_set(self):
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, ComplianceDocument._meta.db_table)
        for name, field in (
            ("compliance_unique_doc_number", "document_no_key"),
            ("compliance_uniq_unnumbered_name", "document_name_key"),
        ):
            with self.subTest(constraint=name):
                self.assertTrue(constraints[name]["unique"])
                self.assertCountEqual(constraints[name]["columns"], ["project_id", "company_key", field, "panel_key"])

    def test_current_document_columns_exist_in_live_and_history_tables(self):
        for model in (ComplianceDocument, ComplianceDocument.history.model):
            with self.subTest(model=model._meta.label):
                with connection.cursor() as cursor:
                    columns = {column.name for column in connection.introspection.get_table_description(
                        cursor, model._meta.db_table,
                    )}
                self.assertTrue({
                    "document_name", "document_no", "document_issue", "responsible", "company",
                    "target_date", "revised_target_date", "release_date",
                } <= columns)
                self.assertFalse({
                    "is_archived", "archive_reason", "archived_at", "archived_by_id",
                    "name", "number", "issue", "path", "owner_id", "owner_group_id", "next_action_due_date",
                    "tech_doc_no", "tech_doc_issue", "ubm_target_date", "ubm_revised_target_date",
                    "ubm_delivery_date", "tech_doc_no_2", "tech_doc_issue_2",
                    "delivered_tech_doc_issue", "delivered_tech_doc_issue_2",
                } & columns)

    def test_fresh_jira_relations_use_canonical_models_and_enforce_uniqueness(self):
        owner = get_user_model().objects.create_user("baseline-owner")
        assignee = get_user_model().objects.create_user("baseline-assignee")
        project = Project.objects.create(slug="example", name="Example")
        record = JiraTrackedIssue.objects.create(owner=owner, issue="BASELINE-1", title="Tracked issue")
        record.assigned_users.add(assignee)
        record.projects.add(project)
        record.refresh_from_db()
        self.assertEqual(list(record.assigned_users.values_list("pk", flat=True)), [assignee.pk])
        self.assertEqual(list(record.projects.values_list("pk", flat=True)), [project.pk])
        self.assertEqual(record._meta.app_label, "integrations")
        with self.assertRaises(IntegrityError), transaction.atomic():
            record.assigned_users.through.objects.create(issue=record, user=assignee)
        with self.assertRaises(IntegrityError), transaction.atomic():
            record.projects.through.objects.create(issue=record, project=project)
