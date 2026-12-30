"""Credential, authorization, idempotency, and recovery tests for JIRA subtasks."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from jira import JIRAError
from openpyxl import Workbook
from requests.exceptions import ReadTimeout

from jobs.execution import bind_execution
from jobs.models import Job, JobStatus
from tests.fixtures.jira_access import grant_jira
from tests.jobs.base import JobTestCase
from jobs.worker import claim_next_job, execute_claimed_job
from orgs.models import Project, ProjectRoleAssignment

from integrations.jira.subtask_executor import execute_jira_subtask_batch
from integrations.jira.document_snapshot import DccSnapshotError
from integrations.jira.subtask_contracts import inspect_subtask_target, sanitize_subtask_fields, validate_item_field_contract
from integrations.jira.subtask_jobs import JOB_KIND, enqueue_subtask_batch, enqueue_subtask_resume
from integrations.jira.subtask_serializers import SubtaskBatchSerializer
from integrations.jira.subtask_views import workbook_items
from integrations.jira.sessions import owner_cache_key, store_jira_session
from tests.fixtures.workflow import CatalogTestMixin


@override_settings(JIRA_URL="https://jira.example.test")
class JiraSubtaskJobTests(CatalogTestMixin, JobTestCase):
    def setUp(self):
        super().setUp()
        grant_jira(self.user, "subtasks")
        self.project = Project.objects.get(slug="hys")
        ProjectRoleAssignment.objects.create(
            user=self.user,
            project=self.project,
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR,
        )

    @patch("integrations.jira.subtask_contracts.jira_connector_for")
    def test_ambiguous_parent_refuses_metadata_and_enqueue(self, connector):
        connector.return_value.get_issue.return_value = SimpleNamespace(
            fields={"components": ["HYS", "GOKBEY_JANDARMA"], "subtasks": []},
        )
        response = self.client.post(
            "/api/integrations/jira/subtasks/jobs/",
            {"issue": "CHN-42", "items": [{"summary": "Review"}]},
            format="json", HTTP_IDEMPOTENCY_KEY="ambiguous-parent",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DCC_PROJECT_AMBIGUOUS")
        connector.return_value.get_subtask_fields.assert_not_called()
        self.assertFalse(Job.objects.exists())

    @patch("integrations.jira.subtask_views.workbook_columns")
    @patch("integrations.jira.subtask_contracts.jira_connector_for")
    def test_workbook_inspection_requires_office_on_the_resolved_parent(self, connector, columns):
        connector.return_value.get_issue.return_value = SimpleNamespace(
            fields={"components": ["HYS"], "subtasks": []},
        )
        self.project.module_links.filter(domain="office").delete()
        response = self.client.post(
            "/api/integrations/jira/subtasks/workbook/",
            {"issue": "CHN-42", "file": workbook_upload(["Summary"], [["Review"]])},
            format="multipart",
        )
        self.assertEqual(response.status_code, 403)
        connector.return_value.get_subtask_fields.assert_not_called()
        columns.assert_not_called()

    @patch("integrations.jira.subtask_contracts.jira_connector_for")
    def test_invalid_parent_never_opens_a_jira_connection(self, connector):
        for value in (
            "text A-1", "https://other.test/browse/A-1", "https://user@jira.example.test/browse/A-1",
            "https://jira.example.test/browse/A-1/other", "https://jira.example.test/browse/A-0",
        ):
            with self.subTest(value=value), self.assertRaises(DccSnapshotError):
                inspect_subtask_target(self.user, value)
        connector.assert_not_called()

    @override_settings(DEBUG=True, INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii"))
    @patch("integrations.jira.sessions.JiraConnector")
    def test_account_disabled_before_or_during_execution_blocks_provider_writes(self, connector_type):
        for disable_before_claim in (True, False):
            with self.subTest(disable_before_claim=disable_before_claim):
                get_user_model().objects.filter(pk=self.user.pk).update(is_active=True)
                store_jira_session(self.user, "owner-session-fixture", {"username": "owner"})
                self.addCleanup(cache.delete, owner_cache_key(self.user))
                job, _ = enqueue_subtask_batch(
                    self.user, "CHN-42", [self.project],
                    [{"summary": "Panel review", "fields": {}}],
                    f"disabled-owner-{disable_before_claim}",
                )
                client = Mock()
                client.find_issue_by_label.return_value = None
                client.get_subtask_fields.return_value = []
                client.build_subtask_fields.return_value = {"summary": "Panel review"}
                client.create_subtask_from_fields.return_value = SimpleNamespace(key="CHN-100")
                connector_type.return_value = client

                def disable_owner():
                    get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
                    return []

                if disable_before_claim:
                    disable_owner()
                else:
                    client.get_subtask_fields.side_effect = disable_owner
                claimed = claim_next_job("disabled-owner-worker", eligible_kinds=(JOB_KIND,))
                execute_claimed_job(claimed, lambda _kind: execute_jira_subtask_batch)

                job.refresh_from_db()
                self.assertEqual(job.status, JobStatus.FAILED)
                self.assertEqual(job.error_code, "JIRA_RECONNECT_REQUIRED")
                self.assertFalse(job.retryable)
                self.assertFalse(job.output_file)
                client.create_subtask_from_fields.assert_not_called()
                self.assertIsNone(cache.get(owner_cache_key(self.user)))

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_api_queues_credential_free_manual_plan(self, inspect_target):
        inspect_target.return_value = (Mock(), "CHN-42", [self.project], [])

        response = self.client.post(
            "/api/integrations/jira/subtasks/jobs/",
            {
                "issue": "CHN-42",
                "items": [
                    {
                        "summary": "Panel review",
                        "description": "Review the panel",
                        "assignee": "user.name",
                        "fields": {},
                    }
                ],
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="subtask-manual-001",
        )

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.kind, JOB_KIND)
        self.assertNotIn("JSESSIONID", json.dumps(job.parameters))
        with job.input_file.open("rb") as stored:
            self.assertNotIn(b"JSESSIONID", stored.read())

    @patch("integrations.jira.subtask_executor.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_lost_enqueue_response_replays_one_job_and_one_provider_write(
        self, inspect_target, connector_for, _require_session,
    ):
        inspect_target.return_value = (Mock(), "CHN-42", [self.project], [])
        payload = {"issue": "CHN-42", "items": [{"summary": "Panel review", "fields": {}}]}
        request = {
            "format": "json",
            "HTTP_IDEMPOTENCY_KEY": "subtask-lost-response-replay",
        }
        # The first accepted response is lost before the caller receives its job ID.
        first = self.client.post("/api/integrations/jira/subtasks/jobs/", payload, **request)
        replay = self.client.post("/api/integrations/jira/subtasks/jobs/", payload, **request)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["id"], first.data["id"])
        self.assertEqual(Job.objects.filter(kind=JOB_KIND).count(), 1)
        connector = Mock()
        connector.get_subtask_fields.return_value = []
        connector.find_issue_by_label.return_value = None
        connector.build_subtask_fields.return_value = {"summary": "Panel review"}
        connector.create_subtask_from_fields.return_value = SimpleNamespace(key="CHN-100")
        connector_for.return_value = connector
        claimed = claim_next_job("subtask-replay-worker", eligible_kinds=(JOB_KIND,))
        execute_claimed_job(claimed, lambda _kind: execute_jira_subtask_batch)
        self.assertIsNone(claim_next_job("subtask-replay-worker", eligible_kinds=(JOB_KIND,)))
        connector.create_subtask_from_fields.assert_called_once()
        claimed.refresh_from_db()
        self.assertEqual(claimed.status, JobStatus.SUCCEEDED)

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_api_rejects_legacy_session_before_jira_access(self, inspect_target):
        response = self.client.post(
            "/api/integrations/jira/subtasks/jobs/",
            {
                "issue": "CHN-42",
                "JSESSIONID": "must-not-be-accepted",
                "items": [{"summary": "Panel review", "fields": {}}],
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="subtask-legacy-001",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "JIRA_SESSION_CANONICAL_REQUIRED")
        inspect_target.assert_not_called()

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_subtask_inspection_timeout_stops_before_enqueuing(self, inspect_target):
        inspect_target.side_effect = ReadTimeout("private provider data")
        for path in ("jobs", "fields"):
            with self.subTest(path=path):
                response = self.client.post(
                    f"/api/integrations/jira/subtasks/{path}/", {"issue": "CHN-42"}, format="json",
                )
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.data["code"], "JIRA_TIMEOUT")
                self.assertIn("subtask fields", response.data["detail"])
                self.assertNotIn("private", str(response.data))
                self.assertFalse(Job.objects.exists())

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_api_rejects_value_outside_live_jira_field_contract(self, inspect_target):
        inspect_target.return_value = (
            Mock(),
            "CHN-42",
            [self.project],
            [
                {
                    "id": "customfield_10001",
                    "name": "Category",
                    "required": True,
                    "hasDefaultValue": False,
                    "schema": {"type": "option"},
                    "allowedValues": [{"value": "100", "label": "Review"}],
                }
            ],
        )

        response = self.client.post(
            "/api/integrations/jira/subtasks/jobs/",
            {
                "issue": "CHN-42",
                "items": [
                    {
                        "summary": "Panel review",
                        "fields": {"customfield_10001": "not-advertised"},
                    }
                ],
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="subtask-invalid-field-001",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Job.objects.exists())

    @patch("integrations.jira.subtask_views.inspect_subtask_target")
    def test_workbook_is_normalized_to_private_json_job_input(self, inspect_target):
        inspect_target.return_value = (Mock(), "CHN-42", [self.project], [
            {"id": "summary", "name": "Summary", "schema": {"type": "string"}},
            {"id": "description", "name": "Description", "schema": {"type": "string"}},
        ])
        response = self.client.post(
            "/api/integrations/jira/subtasks/jobs/",
            {
                "issue": "CHN-42",
                "mapping": json.dumps(
                    [
                        {"column": "Title", "field": "summary"},
                        {"column": "Details", "field": "description"},
                    ]
                ),
                "file": workbook_upload(
                    ["Title", "Details"],
                    [["Panel review", "Review the panel"]],
                ),
            },
            format="multipart",
            HTTP_IDEMPOTENCY_KEY="subtask-workbook-001",
        )

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.input_name, "jira-subtask-batch.json")
        with job.input_file.open("rb") as stored:
            payload = json.load(stored)
        self.assertEqual(payload["items"][0]["summary"], "Panel review")
        self.assertNotIn("source.xlsx", job.input_file.name)
        self.assertTrue(job.parameters["workbook"])
        self.assertTrue(payload["workbook"])
        self.project.module_links.filter(domain="office").delete()
        self.assertEqual(self.client.get(f"/api/jobs/{job.pk}/").status_code, 404)
        with patch("integrations.jira.subtask_executor.jira_connector_for") as connector:
            claimed = claim_next_job("workbook-worker", eligible_kinds=(JOB_KIND,))
            execute_claimed_job(claimed, lambda _kind: execute_jira_subtask_batch)
            connector.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.error_code, "JIRA_APPLICATION_REQUIRED")
        response = self.client.post(
            f"/api/integrations/jira/subtasks/jobs/{job.pk}/resume/", {}, format="json",
            HTTP_IDEMPOTENCY_KEY="workbook-retry-no-office",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Job.objects.count(), 1)
        manual, _ = enqueue_subtask_batch(
            self.user, "CHN-42", [self.project], [{"summary": "Review"}], "manual-no-office",
        )
        self.assertEqual(self.client.get(f"/api/jobs/{manual.pk}/").status_code, 200)

    @patch("integrations.jira.subtask_executor.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    def test_executor_reuses_marker_and_creates_only_missing_subtask(
        self, connector_for, _require_session
    ):
        job, _created = enqueue_subtask_batch(
            self.user,
            "CHN-42",
            [self.project],
            [
                {"summary": "Existing", "fields": {}},
                {
                    "summary": "Missing",
                    "fields": {"customfield_10001": "100"},
                },
            ],
            "subtask-executor-001",
        )
        existing = SimpleNamespace(key="CHN-100")
        created = SimpleNamespace(key="CHN-101")
        client = Mock()
        client.find_issue_by_label.side_effect = [existing, None]
        client.get_subtask_fields.return_value = [
            {
                "id": "customfield_10001",
                "name": "Category",
                "required": False,
                "hasDefaultValue": False,
                "schema": {"type": "option"},
                "allowedValues": [{"id": "100", "value": "Review"}],
            }
        ]
        client.build_subtask_fields.return_value = {"summary": "Missing"}
        client.create_subtask_from_fields.return_value = created
        connector_for.return_value = client
        claimed = claim_next_job("subtask-worker", eligible_kinds=(JOB_KIND,))

        with bind_execution(claimed):
            result = execute_jira_subtask_batch(claimed)

        self.assertEqual(result.summary["created_count"], 1)
        self.assertEqual(result.summary["reused_count"], 1)
        client.create_subtask_from_fields.assert_called_once()
        self.assertEqual(
            client.build_subtask_fields.call_args.args[4]["customfield_10001"],
            {"id": "100"},
        )
        result.path.unlink(missing_ok=True)

    @patch("integrations.jira.subtask_executor.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    def test_stopped_batch_counts_only_observed_outcomes(self, connector_for, _require_session):
        for label, lookup_error, create_error, status, counts in (
            ("timeout", None, TimeoutError(), JobStatus.RECONCILIATION_REQUIRED, (2, 0, 1)),
            ("rejected", None, JIRAError(status_code=400), JobStatus.FAILED, (2, 1, 0)),
            ("lookup", TimeoutError(), None, JobStatus.FAILED, (2, 0, 0)),
        ):
            with self.subTest(label=label):
                job, _ = enqueue_subtask_batch(
                    self.user, "CHN-42", [self.project],
                    [{"summary": f"Private {i}", "fields": {}} for i in range(4)],
                    f"subtask-stopped-{label}",
                )
                client = Mock()
                client.get_subtask_fields.return_value = []
                client.find_issue_by_label.side_effect = [SimpleNamespace(key="CHN-1"), None, lookup_error]
                client.create_subtask_from_fields.side_effect = [SimpleNamespace(key="CHN-2"), create_error]
                connector_for.return_value = client
                claimed = claim_next_job("subtask-worker", eligible_kinds=(JOB_KIND,))
                execute_claimed_job(claimed, lambda _kind: execute_jira_subtask_batch)
                detail = self.client.get(f"/api/jobs/{job.pk}/").data
                self.assertEqual(detail["status"], status)
                self.assertIsNone(detail["download_url"])
                self.assertEqual(detail["result_summary"], {
                    "confirmed_count": counts[0], "failed_count": counts[1], "uncertain_count": counts[2],
                })
                self.assertEqual(client.create_subtask_from_fields.call_count, 1 if lookup_error else 2)

    @patch("integrations.jira.subtask_executor.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    def test_first_marker_lookup_failure_has_no_invented_counts(self, connector_for, _require_session):
        job, _ = enqueue_subtask_batch(
            self.user, "CHN-42", [self.project], [{"summary": "Private", "fields": {}}],
            "subtask-marker-lookup",
        )
        client = connector_for.return_value
        client.get_subtask_fields.return_value = []
        client.find_issue_by_label.side_effect = TimeoutError()
        claimed = claim_next_job("subtask-worker", eligible_kinds=(JOB_KIND,))
        execute_claimed_job(claimed, lambda _kind: execute_jira_subtask_batch)
        job.refresh_from_db()
        self.assertEqual(job.error_code, "JIRA_SUBTASK_MARKER_LOOKUP_FAILED")
        self.assertEqual(job.result_summary, {})
        client.create_subtask_from_fields.assert_not_called()

    @patch("integrations.jira.subtask_executor.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    def test_uncertain_create_is_terminal_reconciliation(self, connector_for, _require_session):
        job, _created = enqueue_subtask_batch(
            self.user,
            "CHN-42",
            [self.project],
            [{"summary": "Uncertain", "fields": {}}],
            "subtask-uncertain-001",
        )
        client = Mock()
        client.find_issue_by_label.return_value = None
        client.get_subtask_fields.return_value = []
        client.build_subtask_fields.return_value = {"summary": "Uncertain"}
        client.create_subtask_from_fields.side_effect = TimeoutError("provider timeout")
        connector_for.return_value = client
        claimed = claim_next_job("subtask-worker", eligible_kinds=(JOB_KIND,))

        execute_claimed_job(claimed, lambda _kind: execute_jira_subtask_batch)

        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.RECONCILIATION_REQUIRED)
        self.assertFalse(job.retryable)
        self.assertEqual(job.result_summary, {"confirmed_count": 0, "failed_count": 0, "uncertain_count": 1})
        self.assertIn("did not respond in time", job.message)
        self.assertIn("subtask 1", job.message)
        self.assertNotIn("provider timeout", job.message)

    @patch("integrations.jira.subtask_executor.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    def test_rejected_subtask_names_only_recognized_fields_and_row(self, connector_for, _require_session):
        job, _created = enqueue_subtask_batch(
            self.user, "CHN-42", [self.project], [{"summary": "Review", "fields": {}}], "subtask-rejected-001",
        )
        client = connector_for.return_value
        client.find_issue_by_label.return_value = None
        client.get_subtask_fields.return_value = []
        client.build_subtask_fields.return_value = {"summary": "Review"}
        response = Mock(content=b'{"errors":{"duedate":"private deadline","private_label":"private value"}}')
        client.create_subtask_from_fields.side_effect = JIRAError(
            status_code=400, response=response, text="private rejection",
        )
        claimed = claim_next_job("subtask-worker", eligible_kinds=(JOB_KIND,))
        execute_claimed_job(claimed, lambda _kind: execute_jira_subtask_batch)
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.FAILED)
        self.assertEqual(job.error_code, "JIRA_SUBTASK_CREATE_REJECTED")
        self.assertEqual(job.result_summary, {"confirmed_count": 0, "failed_count": 1, "uncertain_count": 0})
        self.assertIn("due date", job.message)
        self.assertIn("subtask 1", job.message)
        self.assertNotIn("private", job.message)
        client.create_subtask_from_fields.assert_called_once()

    @patch("integrations.jira.subtask_jobs.require_jira_session")
    def test_explicit_resume_preserves_original_marker_operation(self, _require_session):
        source, _created = enqueue_subtask_batch(
            self.user,
            "CHN-42",
            [self.project],
            [{"summary": "Uncertain", "fields": {}}],
            "subtask-resume-source-001",
        )
        source.status = JobStatus.RECONCILIATION_REQUIRED
        source.save(update_fields=("status",))

        resumed, created = enqueue_subtask_resume(
            self.user,
            source.id,
            "subtask-resume-attempt-001",
        )

        self.assertTrue(created)
        self.assertEqual(resumed.source_job, source)
        self.assertEqual(resumed.parameters["mode"], "resume")
        self.assertEqual(
            resumed.parameters["operation_id"],
            source.parameters["operation_id"],
        )
        with resumed.input_file.open("rb") as stored:
            payload = json.load(stored)
        self.assertEqual(payload["operation_id"], source.parameters["operation_id"])

    @patch("integrations.jira.subtask_jobs.require_jira_session")
    def test_resume_reports_missing_or_corrupt_input_without_creating_a_second_job(self, _require_session):
        source, _ = enqueue_subtask_batch(
            self.user, "CHN-42", [self.project], [{"summary": "Review"}], "subtask-reference-001",
        )
        source.status = JobStatus.RECONCILIATION_REQUIRED
        for field, value, code, detail in (
            ("input_sha256", "0" * 64, "JOB_INPUT_CORRUPT", "integrity"),
            ("input_file", "unavailable/private-plan.json", "JOB_INPUT_MISSING", "missing"),
        ):
            with self.subTest(code=code):
                setattr(source, field, value)
                source.save(update_fields=("status", field))
                response = self.client.post(
                    f"/api/integrations/jira/subtasks/jobs/{source.pk}/resume/", {}, format="json",
                    HTTP_IDEMPOTENCY_KEY="subtask-resume-invalid-001",
                )
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.data["code"], code)
                self.assertIn(detail, response.data["detail"])
                self.assertNotIn("private-plan", str(response.data))
                self.assertEqual(Job.objects.filter(kind=JOB_KIND).count(), 1)

    @patch("integrations.jira.subtask_jobs.require_jira_session")
    def test_minutes_grant_cannot_resume_a_standalone_subtask_plan(self, require_session):
        source, _ = enqueue_subtask_batch(
            self.user, "CHN-42", [self.project], [{"summary": "Review"}], "standalone-plan-001",
        )
        source.status = JobStatus.RECONCILIATION_REQUIRED
        source.save(update_fields=("status",))
        self.user.user_permissions.clear()
        self.client.force_authenticate(grant_jira(self.user, "minutes"))
        response = self.client.post(
            f"/api/integrations/jira/subtasks/jobs/{source.pk}/resume/", {}, format="json",
            HTTP_IDEMPOTENCY_KEY="standalone-resume-001",
        )
        self.assertEqual(response.status_code, 403)
        require_session.assert_not_called()
        self.assertEqual(Job.objects.filter(kind=JOB_KIND).count(), 1)

    def test_original_dynamic_builtin_fields_are_available_without_target_overrides(self):
        metadata = sanitize_subtask_fields([
            {"id": identifier, "name": identifier, "schema": {"type": schema_type}}
            for identifier, schema_type in (
                ("project", "string"), ("parent", "string"), ("issuetype", "string"),
                ("summary", "string"), ("description", "string"),
                ("assignee", "user"), ("duedate", "date"),
            )
        ])
        self.assertEqual(
            [field["id"] for field in metadata], ["description", "assignee", "duedate"]
        )

    def test_saved_list_shape_round_trips_through_jira_content(self):
        lists = [{
            "title": "Review checklist",
            "fields": [
                {"id": "description", "name": "Description", "schema": {"type": "string"}},
                {"id": "duedate", "name": "Due Date", "schema": {"type": "date"}},
            ],
            "list": [{
                "summary": "Review", "assignee": "reviewer",
                "fields": {"description": "Details", "duedate": "2026-09-30"},
            }],
        }]
        saved = self.client.put(
            "/api/integrations/jira/subtasks/saved-lists/", {"lists": lists, "version": 0}, format="json"
        )
        self.assertEqual(saved.status_code, 200)
        loaded = self.client.get("/api/integrations/jira/subtasks/saved-lists/")
        self.assertEqual(loaded.status_code, 200)
        self.assertEqual(loaded.data["lists"], lists)

    def test_main_branch_option_values_and_new_option_ids_both_validate(self):
        metadata = sanitize_subtask_fields([{
            "id": "customfield_10001", "name": "Category",
            "schema": {"type": "option"},
            "allowedValues": [{"id": "100", "value": "Review", "self": "https://invalid.test/private"}],
        }])
        self.assertEqual(metadata[0]["allowedValues"], [
            {"value": "Review", "id": "100", "label": "Review"}
        ])
        for value in ("Review", "100"):
            validate_item_field_contract(
                [{"summary": "Review", "fields": {"customfield_10001": value}}], metadata
            )

    def test_required_builtin_columns_use_normalized_item_values(self):
        from rest_framework.exceptions import ValidationError

        metadata = sanitize_subtask_fields([
            {
                "id": identifier, "name": identifier, "required": True,
                "schema": {"type": schema_type},
            }
            for identifier, schema_type in (
                ("description", "string"), ("assignee", "user"), ("duedate", "date")
            )
        ])
        serializer = SubtaskBatchSerializer(data={
            "issue": "CHN-42", "items": [{
                "summary": "Review", "description": "Details", "assignee": "reviewer",
                "due_date": "2026-09-30", "fields": {},
            }],
        })
        serializer.is_valid(raise_exception=True)
        validate_item_field_contract(serializer.validated_data["items"], metadata)
        with self.assertRaises(ValidationError):
            validate_item_field_contract([{"summary": "Review", "fields": {}}], metadata)

    def test_reserved_markers_and_target_overrides_remain_rejected(self):
        for fields in (
            {"parent": "CHN-99"}, {"project": "OTHER"}, {"issuetype": "Task"},
            {"labels": ["awcenter-st-forged-1"]},
            {"labels": ["AWCENTER-ST-forged-1"]},
        ):
            with self.subTest(fields=fields):
                serializer = SubtaskBatchSerializer(data={
                    "issue": "CHN-42", "items": [{"summary": "Review", "fields": fields}],
                })
                self.assertFalse(serializer.is_valid())

    def test_original_excel_date_formats_and_blank_optional_cells(self):
        from datetime import datetime

        mapping = [
            {"column": column, "field": field}
            for column, field in (
                ("Title", "summary"), ("Details", "description"),
                ("Owner", "assignee"), ("Due", "duedate"),
            )
        ]
        dates = [
            "30.09.2026", "30/09/2026", "2026-09-30", "30-09-2026",
            "30 09 2026", "30 September 2026", "30 Sep 2026", datetime(2026, 9, 30),
        ]
        items = workbook_items(
            workbook_upload(
                [" Title ", "Details", "Owner", "Due"],
                [[f"Review {index}", None, None, value] for index, value in enumerate(dates)],
            ),
            mapping,
        )
        self.assertEqual(len(items), len(dates))
        for item in items:
            self.assertEqual(item["description"], "")
            self.assertEqual(item["assignee"], "")
            self.assertEqual(item["due_date"], "2026-09-30")
        serializer = SubtaskBatchSerializer(data={"issue": "CHN-42", "items": items})
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_excel_invalid_dates_are_reported_instead_of_silently_discarded(self):
        from rest_framework.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            workbook_items(
                workbook_upload(["Title", "Due"], [["Review", "31.02.2026"]]),
                [{"column": "Title", "field": "summary"}, {"column": "Due", "field": "duedate"}],
            )

    @patch("integrations.jira.subtask_executor.require_jira_session")
    @patch("integrations.jira.subtask_executor.jira_connector_for")
    def test_dynamic_labels_are_preserved_alongside_server_markers(self, connector_for, _session):
        source, _created = enqueue_subtask_batch(
            self.user, "CHN-42", [self.project],
            [{"summary": "Review", "fields": {"labels": ["review"]}}],
            "subtask-labels-001",
        )
        client = Mock()
        client.find_issue_by_label.return_value = None
        client.get_subtask_fields.return_value = [{
            "id": "labels", "name": "Labels", "required": True,
            "schema": {"type": "array", "items": "string"},
        }]
        client.create_subtask_from_fields.return_value = SimpleNamespace(key="CHN-100")
        connector_for.return_value = client
        claimed = claim_next_job("subtask-worker", eligible_kinds=(JOB_KIND,))
        with bind_execution(claimed):
            result = execute_jira_subtask_batch(claimed)
        labels = client.build_subtask_fields.call_args.args[4]["labels"]
        self.assertEqual(labels, [
            "review", f"awcenter-st-{source.parameters['operation_id']}-1", "aw-center-subtask"
        ])
        result.path.unlink(missing_ok=True)


def workbook_upload(columns, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(columns)
    for row in rows:
        sheet.append(row)
    from io import BytesIO

    content = BytesIO()
    workbook.save(content)
    return SimpleUploadedFile(
        "source.xlsx",
        content.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
