"""Regression coverage for restored Watcher workflows."""
from types import SimpleNamespace as NS
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from jira import JIRAError
from requests.exceptions import ConnectionError as RequestConnectionError
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment
from integrations.jira.client import JiraConnector
from integrations.jira.workflow_models import JiraTrackedIssue
from tests.fixtures.jira_access import grant_jira
from tests.fixtures.workflow import CatalogTestMixin

BULK_STATUS_URL = "/api/integrations/jira/records/status/"


@override_settings(JIRA_URL="https://jira.example.test")
class WatcherTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("watcher-owner")
        grant_jira(self.user, "watcher")
        self.project = Project.objects.get(slug="hys")
        ProjectRoleAssignment.objects.create(user=self.user, project=self.project,
            domain="jira", role="operator")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def issue(self, *, subtask=False):
        return NS(key="CHN-42", fields=NS(summary="Change document",
            components=[NS(name="HYS")], issuetype=NS(subtask=subtask),
            status=NS(name="In Progress", statusCategory=NS(key="indeterminate")),
            subtasks=[NS(key="CHN-43", fields=NS(summary="Safety", status=NS(
                name="In Review", statusCategory=NS(key="indeterminate"))))],
            customfield_45000="ECD-1", customfield_45001="A", customfield_45002="DCC-1"))

    def record(self):
        record = JiraTrackedIssue.objects.create(owner=self.user, issue="CHN-42", title="Change")
        record.projects.add(self.project)
        return record

    def status_batch(self, *records):
        return self.client.post(BULK_STATUS_URL, {
            "record_ids": [str(record.pk) for record in records],
        }, format="json")

    @patch("requests.sessions.Session.request")
    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_page_sync_reaches_jira_once_preserving_names_without_leaking_raw_fields(self, factory, send):
        first, second = self.record(), self.record()
        second.issue = "CHN-82"
        second.save(update_fields=["issue"])
        factory.return_value = JiraConnector("https://jira.example.test", "fixture-session")
        common = {
            "components": [{"name": "HYS"}], "issuetype": {"subtask": False},
            "status": {"name": "In Review"}, "subtasks": [],
            "customfield_45004": {"value": "Minor"}, "attachment": [{"content": "private"}],
        }
        send.return_value.status_code = 200
        send.return_value.__enter__.return_value = send.return_value
        send.return_value.json.return_value = {
            "startAt": 0, "total": 2, "names": {"customfield_45004": "Classification"},
            "issues": [
                {"key": second.issue, "fields": {**common, "summary": "Second"}},
                {"key": first.issue, "fields": {**common, "summary": "First"}},
            ],
        }
        response = self.status_batch(first, second)
        self.assertEqual(response.status_code, 200, response.content)
        results = response.data["results"]
        self.assertEqual([entry["status"]["title"] for entry in results], ["First", "Second"])
        self.assertIn({"id": "customfield_45004", "label": "Classification", "value": "Minor"},
                      results[0]["status"]["detail_fields"])
        self.assertNotIn("private", str(response.data))
        send.assert_called_once()
        self.assertEqual(send.call_args.args, ("GET", "https://jira.example.test/rest/api/2/search"))

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_page_sync_checks_scope_before_a_single_bulk_read_and_keeps_order(self, factory):
        first, second = self.record(), self.record()
        second.issue = "CHN-51"
        second.save(update_fields=["issue"])
        second_issue = self.issue()
        second_issue.key = second.issue
        second_issue.fields.summary = "Another document"
        second_issue.fields.components = []
        second_issue.names = {"customfield_45000": "Custom ECD"}
        factory.return_value.get_issues_bulk.return_value = [second_issue, self.issue()]
        response = self.status_batch(second, first)
        self.assertEqual(response.status_code, 200, response.content)
        results = response.data["results"]
        self.assertEqual([item["id"] for item in results], [str(second.pk), str(first.pk)])
        self.assertEqual([item["status"]["title"] for item in results], ["Another document", "Change document"])
        self.assertEqual(results[0]["status"]["detail_fields"][0]["label"], "Custom ECD")
        self.assertEqual(results[0]["status"]["components"], [])
        self.assertEqual(results[1]["status"]["subtasks"][0]["status"], "In Review")
        for record in (first, second):
            record.refresh_from_db()
            self.assertEqual(record.version, 2)
        factory.assert_called_once_with(self.user)
        factory.return_value.get_issue.assert_not_called()
        factory.return_value.get_issues_bulk.assert_called_once_with(
            ["CHN-51", "CHN-42"], fields="*all,-attachment,-comment,-issuelinks,-worklog",
            include_field_names=True, allow_missing=True,
        )

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_page_reads_do_not_add_sql_queries_per_unchanged_row(self, factory):
        records = [self.record() for _ in range(8)]
        for index, record in enumerate(records, 1):
            record.title = "Change document"
            record.issue = f"CHN-{index}"
            record.components = ["HYS"]
            record.save()
        self.assertTrue(self.user.has_perm("integrations.use_jira_watcher"))
        counts = []
        for size in (2, 8):
            issues = [self.issue() for _ in range(size)]
            for record, issue in zip(records[:size], issues, strict=True):
                issue.key = record.issue
            factory.return_value.get_issues_bulk.return_value = issues
            with CaptureQueriesContext(connection) as queries:
                response = self.status_batch(*records[:size])
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual([item["status"]["record_version"] for item in response.data["results"]], [1] * size)
            counts.append(len(queries))
        self.assertEqual(counts[0], counts[1])

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_status_batch_rejects_invalid_unauthorized_and_mixed_rows_before_io(self, factory):
        first, second = self.record(), self.record()
        for payload in (
            {"record_ids": []}, {"record_ids": ["invalid"]},
            {"record_ids": [str(first.pk)] * 2}, {"record_ids": [str(uuid4()) for _ in range(26)]},
            {"record_ids": [str(first.pk)], "JSESSIONID": "invalid"},
        ):
            with self.subTest(keys=payload.keys()):
                self.assertEqual(self.client.post(BULK_STATUS_URL, payload, format="json").status_code, 400)
        second.projects.set([Project.objects.get(slug="gokbey_jandarma")])
        self.assertEqual(self.status_batch(first, second).status_code, 403)
        second.owner = get_user_model().objects.create_user("another-owner")
        second.save(update_fields=["owner"])
        self.assertEqual(self.status_batch(first, second).status_code, 404)
        self.client.force_authenticate(second.owner)
        self.assertEqual(self.status_batch(first, second).status_code, 403)
        factory.assert_not_called()

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_page_sync_reports_missing_invalid_and_stale_rows_without_overwriting_them(self, factory):
        missing, mismatch, stale, valid = (self.record() for _ in range(4))
        for index, record in enumerate([missing, mismatch, stale], start=50):
            record.issue = f"CHN-{index}"
            record.save(update_fields=["issue"])
        moved = self.issue()
        moved.key = mismatch.issue
        moved.fields.components = [NS(name="GOKBEY")]
        outdated = self.issue()
        outdated.key = stale.issue

        def read_after_mutation(*args, **kwargs):
            stale.version += 1
            stale.save(update_fields=["version"])
            return [None, moved, outdated, self.issue()]

        factory.return_value.get_issues_bulk.side_effect = read_after_mutation
        response = self.status_batch(missing, mismatch, stale, valid)
        self.assertEqual(response.status_code, 200, response.content)
        results = response.data["results"]
        self.assertEqual([item["error"]["code"] for item in results[:3]], [
            "JIRA_RESOURCE_NOT_FOUND", "DCC_PROJECT_MISMATCH", "DCC_RECORD_VERSION_CONFLICT",
        ])
        self.assertEqual(results[3]["status"]["record_version"], 2)
        for record in (missing, mismatch, stale):
            record.refresh_from_db()
            self.assertEqual(record.title, "Change")
        factory.return_value.get_issue.assert_not_called()

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_page_sync_rechecks_access_after_io_and_sanitizes_session_errors(self, factory):
        first, second = self.record(), self.record()
        bulk = factory.return_value.get_issues_bulk
        bulk.side_effect = JIRAError(status_code=401, text="private error")
        response = self.status_batch(first, second)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.data["code"], "JIRA_SESSION_INVALID")
        self.assertNotIn("private error", str(response.data))

        def read_after_reassignment(*args, **kwargs):
            second.owner = get_user_model().objects.create_user("reassigned")
            second.save(update_fields=["owner"])
            return [self.issue(), self.issue()]

        bulk.side_effect = read_after_reassignment
        self.assertEqual(self.status_batch(first, second).status_code, 404)
        first.refresh_from_db()
        self.assertEqual(first.version, 1)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_page_sync_rechecks_permission_revocation_during_issue_read(self, factory):
        first, second = self.record(), self.record()

        def read_after_revocation(*args, **kwargs):
            self.user.user_permissions.clear()
            return [self.issue(), self.issue()]

        factory.return_value.get_issues_bulk.side_effect = read_after_revocation
        self.assertEqual(self.status_batch(first, second).status_code, 404)
        first.refresh_from_db()
        self.assertEqual(first.version, 1)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_single_sync_rechecks_permission_revocation_after_read(self, factory):
        record = self.record()

        def read_after_revocation(**kwargs):
            self.user.user_permissions.clear()
            return self.issue()

        factory.return_value.get_issue.side_effect = read_after_revocation
        response = self.client.post(f"/api/integrations/jira/records/{record.id}/status/", {})
        self.assertEqual(response.status_code, 403)
        record.refresh_from_db()
        self.assertEqual(record.version, 1)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_import_url_resolves_title_projects_and_rejects_duplicate(self, factory):
        factory.return_value.get_issue.return_value = self.issue()
        payload = {"issue": "https://jira.example.test/browse/CHN-42"}
        first = self.client.post("/api/integrations/jira/records/import/", payload, format="json")
        second = self.client.post("/api/integrations/jira/records/import/", payload, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["title"], "Change document")
        self.assertEqual(first.data["project_slugs"], ["hys"])
        self.assertEqual(first.data["components"], ["HYS"])
        self.assertEqual(second.status_code, 409)
        self.assertEqual(JiraTrackedIssue.objects.count(), 1)
        factory.return_value.set_issue.assert_called_with("CHN-42")

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_import_requires_watcher_access_and_parent_task(self, factory):
        factory.return_value.get_issue.return_value = self.issue(subtask=True)
        response = self.client.post("/api/integrations/jira/records/import/", {"issue": "CHN-42"})
        self.assertEqual(response.status_code, 400)
        factory.return_value.get_issue.return_value = self.issue()
        self.user.user_permissions.clear()
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        response = self.client.post("/api/integrations/jira/records/import/", {"issue": "CHN-42"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(JiraTrackedIssue.objects.exists())

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_live_status_treats_in_review_as_unfinished_and_bounds_payload(self, factory):
        record = self.record()
        factory.return_value.get_issue.return_value = self.issue()
        response = self.client.post(f"/api/integrations/jira/records/{record.id}/status/", {})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data["completed"])
        self.assertEqual(response.data["subtasks"][0]["status"], "In Review")
        self.assertEqual(response.data["subtasks"][0]["jira_issue_url"],
                         "https://jira.example.test/browse/CHN-43")
        self.assertNotIn("fields", response.data)
        self.assertNotIn("raw", response.data)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_outsider_cannot_trigger_jira_lookup(self, factory):
        record = self.record()
        self.client.force_authenticate(grant_jira(get_user_model().objects.create_user("outsider"), "watcher"))
        response = self.client.post(f"/api/integrations/jira/records/{record.id}/status/", {})
        self.assertEqual(response.status_code, 404)
        factory.assert_not_called()

    def test_filters_apply_before_pagination(self):
        record = self.record()
        record.active = False
        record.save()
        self.assertEqual(self.client.get("/api/integrations/jira/records/?active=true").data["count"], 1)
        self.assertEqual(self.client.get("/api/integrations/jira/records/?issue=CHN&active=false").data["count"], 1)
        self.assertEqual(self.client.get("/api/integrations/jira/records/?title=missing").data["count"], 0)

    @patch("integrations.jira.watcher_assessment.request_assessment", return_value="1: Safety: Major - Review")
    @patch("integrations.jira.watcher_assessment.parse_ecr_pdf")
    def test_pdf_assessment_uses_canonical_parser_and_adapter(self, parse, assess):
        parse.return_value = {"title": "Change", "justification": "Reason"}
        response = self.client.post("/api/integrations/jira/assessments/", {
            "project_slugs": ["hys"],
            "file": SimpleUploadedFile("ecr.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"),
        }, format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("Safety", response.data["assessment"])
        self.assertIn("Reason", assess.call_args.args[0])
        self.assertIn("Human Factors", assess.call_args.args[0])

    def test_assessment_sends_exactly_the_approved_fields_without_mutating_snapshot(self):
        import json
        from integrations.jira.watcher_assessment import assessment_prompt

        fields = (
            "ecr_number", "title", "project", "change_class", "change_type", "effectivity",
            "track_type", "record_of_change", "requestor", "originator", "ata", "subata",
            "initiator", "justification", "proposed_solution", "nonimplementation_consequence",
            "impacted_groups",
        )
        snapshot = {name: f"synthetic-{name}" for name in fields}
        snapshot["future_private_field"] = "synthetic-not-approved"
        original = snapshot.copy()

        prompt = assessment_prompt(snapshot)
        outgoing = json.loads(prompt.split("\nBelge verisi:\n", 1)[1])

        self.assertEqual(set(outgoing), set(fields))
        for name in fields:
            self.assertEqual(outgoing[name], f"synthetic-{name}")
        self.assertNotIn("synthetic-not-approved", prompt)
        self.assertEqual(snapshot, original)
        for panel in (
            "Structural Panel Assessment", "Software Panel Assessment", "Systems Engineering Assessment",
            "Avionics & Electrical & E3 Panel Assessment", "Flight Panel Assessment",
            "Mission Systems Assessment", "Safety Panel Assessment", "Human Factors Panel Assessment",
            "ICA (Instructions for Continued Airworthiness) Panel Assessment",
        ):
            self.assertIn(panel, prompt)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_invalid_and_foreign_urls_never_reach_jira(self, factory):
        for reference in ("https://untrusted.example/browse/CHN-42", "CHN-42 garbage",
                          "https://jira.example.test/browse/CHN-42/extra", "CHN-0",
                          "https://[bad/browse/CHN-42"):
            with self.subTest(reference=reference):
                response = self.client.post("/api/integrations/jira/records/import/", {"issue": reference})
                self.assertEqual(response.status_code, 400)
        factory.assert_not_called()

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_legacy_credentials_rejected(self, factory):
        record = self.record()
        for url in ("/api/integrations/jira/records/import/", f"/api/integrations/jira/records/{record.id}/status/"):
            response = self.client.post(url, {"issue": "CHN-42", "JSESSIONID": "unusable"})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["code"], "JIRA_SESSION_CANONICAL_REQUIRED")
        factory.assert_not_called()

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_done_category_and_empty_subtasks_use_correct_completion(self, factory):
        record = self.record()
        issue = self.issue()
        issue.fields.subtasks[0].fields.status = NS(name="Accepted", statusCategory=NS(key="done"))
        factory.return_value.get_issue.return_value = issue
        url = f"/api/integrations/jira/records/{record.id}/status/"
        self.assertTrue(self.client.post(url, {}).data["completed"])
        issue.fields.subtasks = []
        self.assertFalse(self.client.post(url, {}).data["completed"])
        issue.fields.status = NS(name="Closed")
        self.assertTrue(self.client.post(url, {}).data["completed"])

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_project_drift_and_subtask_limit_are_rejected(self, factory):
        record = self.record()
        issue = self.issue()
        factory.return_value.get_issue.return_value = issue
        record.projects.set([Project.objects.get(slug="gokbey_jandarma")])
        ProjectRoleAssignment.objects.create(user=self.user, project=Project.objects.get(slug="gokbey_jandarma"), domain="jira", role="operator")
        url = f"/api/integrations/jira/records/{record.id}/status/"
        self.assertEqual(self.client.post(url, {}).status_code, 409)
        issue.fields.subtasks *= 201
        self.assertEqual(self.client.post(url, {}).data["code"], "DCC_TOO_MANY_SUBTASKS")

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_jira_failure_does_not_expose_upstream_text(self, factory):
        factory.return_value.get_issue.side_effect = JIRAError(status_code=500, text="private upstream details")
        response = self.client.post("/api/integrations/jira/records/import/", {"issue": "CHN-42"})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private upstream", str(response.data))
        self.assertIn("request_id", response.data)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_watcher_distinguishes_session_access_missing_issue_and_transport(self, factory):
        for error, code in (
            (JIRAError(status_code=401, text="private"), "JIRA_SESSION_INVALID"),
            (JIRAError(status_code=403, text="private"), "JIRA_ACCESS_DENIED"),
            (JIRAError(status_code=404, text="private"), "JIRA_RESOURCE_NOT_FOUND"),
            (RequestConnectionError("private"), "JIRA_CONNECTION_FAILED"),
        ):
            with self.subTest(code=code):
                factory.return_value.get_issue.side_effect = error
                response = self.client.post("/api/integrations/jira/records/import/", {"issue": "CHN-42"})
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.data["code"], code)
                self.assertIn("Watcher", response.data["detail"])
                self.assertNotIn("private", str(response.data))
                self.assertFalse(JiraTrackedIssue.objects.exists())

    @patch("integrations.jira.watcher_assessment.parse_ecr_pdf")
    def test_assessment_access_and_upload_validation_happen_before_parsing(self, parse):
        response = self.client.post("/api/integrations/jira/assessments/", {
            "project_slugs": ["hys"],
            "file": SimpleUploadedFile("ecr.pdf", b"not a pdf", content_type="application/pdf"),
        }, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.user.user_permissions.clear()
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        response = self.client.post("/api/integrations/jira/assessments/", {"project_slugs": ["hys"]}, format="multipart")
        self.assertEqual(response.status_code, 403)
        parse.assert_not_called()

    @patch("integrations.jira.watcher_assessment.request_assessment")
    @patch("integrations.jira.watcher_assessment.parse_ecr_pdf")
    def test_assessment_reports_parser_and_service_errors(self, parse, assess):
        from automations.ecr_parser import EcrPdfParseError
        from integrations.assessment import AssessmentServiceError
        for failure in ("parse", "service"):
            parse.side_effect = EcrPdfParseError("internal") if failure == "parse" else None
            parse.return_value = {"title": "Change"}
            assess.side_effect = AssessmentServiceError("Service unavailable.", "ASSESSMENT_UNAVAILABLE", 503)
            response = self.client.post("/api/integrations/jira/assessments/", {
                "project_slugs": ["hys"],
                "file": SimpleUploadedFile("ecr.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"),
            }, format="multipart")
            self.assertEqual(response.status_code, 400 if failure == "parse" else 503)
            self.assertNotIn("internal", str(response.data))

    def test_watcher_unsafe_endpoints_require_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        for url in ("/api/integrations/jira/records/import/", "/api/integrations/jira/assessments/", BULK_STATUS_URL):
            self.assertEqual(client.post(url, {}).status_code, 403)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_import_uses_canonical_key_when_jira_redirects(self, factory):
        issue = self.issue()
        issue.key = "NEW_2-42"
        factory.return_value.get_issue.return_value = issue
        response = self.client.post("/api/integrations/jira/records/import/", {"issue": "OLD-42"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["issue"], "NEW_2-42")

    def test_publication_tracking_does_not_overwrite_existing_record(self):
        from integrations.jira.record_services import track_published_issue
        existing = self.record()
        tracked = track_published_issue(self.user, existing.issue, "New title", [self.project])
        self.assertEqual(tracked.pk, existing.pk)
        self.assertEqual(tracked.title, "Change")
        self.assertEqual(JiraTrackedIssue.objects.count(), 1)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_sync_refreshes_trusted_title_and_separates_parent_completion(self, factory):
        record = self.record()
        issue = self.issue()
        issue.fields.subtasks[0].fields.status = NS(name="Accepted", statusCategory=NS(key="done"))
        factory.return_value.get_issue.return_value = issue
        response = self.client.post(f"/api/integrations/jira/records/{record.id}/status/", {})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["completed"])
        self.assertFalse(response.data["issue_completed"])
        record.refresh_from_db()
        self.assertEqual(record.title, "Change document")
        self.assertEqual(response.data["record_version"], record.version)
        self.assertEqual(record.version, 2)
        self.client.post(f"/api/integrations/jira/records/{record.id}/status/", {})
        record.refresh_from_db()
        self.assertEqual(record.version, 2)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_detail_fields_use_issue_names_and_safe_display_values(self, factory):
        record = self.record()
        issue = self.issue()
        issue.names = {"customfield_12345": "Applicability", "customfield_54321": "Unknown"}
        issue.fields.customfield_12345 = [NS(value="Variant A"), NS(value="Variant B")]
        issue.fields.customfield_54321 = NS(internal="do not expose object representation")
        issue.fields.attachment = [{"content": "do not expose URL"}]
        issue.fields.assignee = NS(displayName="Example user", emailAddress="excluded@example.test")
        factory.return_value.get_issue.return_value = issue
        response = self.client.post(f"/api/integrations/jira/records/{record.id}/status/", {})
        self.assertEqual(response.status_code, 200)
        values = {item["id"]: item for item in response.data["detail_fields"]}
        self.assertEqual(values["customfield_12345"], {
            "id": "customfield_12345", "label": "Applicability", "value": "Variant A, Variant B"})
        self.assertEqual(values["assignee"]["value"], "Example user")
        self.assertEqual(values["customfield_54321"]["value"], "")
        self.assertNotIn("attachment", values)
        self.assertNotIn("excluded@example.test", str(response.data))
        self.assertEqual(response.data["project_slugs"], ["hys"])

    def test_manual_title_and_active_changes_are_rejected(self):
        record = self.record()
        for key, value in (("title", "Manual title"), ("active", False)):
            response = self.client.patch(f"/api/integrations/jira/records/{record.id}/", {
                key: value, "version": record.version}, format="json")
            self.assertEqual(response.status_code, 400)
        record.refresh_from_db()
        self.assertEqual(record.title, "Change")
        self.assertEqual(record.version, 1)
        self.assertNotIn("active", self.client.get("/api/integrations/jira/records/").data["results"][0])

    def test_preferences_are_user_bound_and_preserve_unrelated_settings(self):
        preferences = self.user.preferences
        preferences.extra_settings = {"other": {"keep": True}}
        preferences.save()
        url = "/api/integrations/jira/watcher/preferences/"
        self.assertEqual(self.client.get(url).data, {"outstanding_only": False, "detail_fields": {}, "component_fields": {}})
        response = self.client.patch(url, {"project_slug": "hys", "detail_field_ids": [
            "customfield_45000", "priority"], "outstanding_only": True}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"outstanding_only": True,
            "detail_fields": {"hys": ["customfield_45000", "priority"]}, "component_fields": {}})
        self.client.patch(url, {"outstanding_only": False}, format="json")
        self.client.patch(url, {"project_slug": "hys", "detail_field_ids": []}, format="json")
        preferences.refresh_from_db()
        self.assertEqual(preferences.extra_settings["other"], {"keep": True})
        self.assertEqual(self.client.get(url).data["detail_fields"], {"hys": []})
        other = get_user_model().objects.create_user("other-preferences")
        self.client.force_authenticate(grant_jira(other, "watcher"))
        self.assertEqual(self.client.get(url).data, {"outstanding_only": False, "detail_fields": {}, "component_fields": {}})

    def test_dormant_project_preferences_survive_unrelated_edits(self):
        url = "/api/integrations/jira/watcher/preferences/"
        selection = {"project_slug": "hys", "detail_field_ids": ["priority"]}
        self.assertEqual(self.client.patch(url, selection, format="json").status_code, 200)
        self.project.enabled = False
        self.project.save(update_fields=["enabled"])
        self.assertEqual(self.client.get(url).data["detail_fields"], {})
        response = self.client.patch(url, {"outstanding_only": True}, format="json")
        self.assertEqual(response.data["detail_fields"], {})
        self.project.enabled = True
        self.project.save(update_fields=["enabled"])
        self.assertEqual(self.client.get(url).data["detail_fields"], {"hys": ["priority"]})

    def test_preferences_validate_scope_and_bounded_field_ids(self):
        url = "/api/integrations/jira/watcher/preferences/"
        for payload in ({"detail_field_ids": ["priority"]},
                        {"project_slug": "hys"},
                        {"project_slug": "hys", "detail_field_ids": ["attachment"]},
                        {"project_slug": "hys", "detail_field_ids": ["priority"] * 201}):
            self.assertEqual(self.client.patch(url, payload, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"project_slug": "gokbey_jandarma", "detail_field_ids": []},
                                          format="json").status_code, 200)
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.patch(url, {"outstanding_only": True}, format="json").status_code, 403)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_stale_sync_cannot_overwrite_a_newer_record_mutation(self, factory):
        record = self.record()
        def read_after_mutation(**kwargs):
            record.version += 1
            record.save(update_fields=["version"])
            return self.issue()
        factory.return_value.get_issue.side_effect = read_after_mutation
        response = self.client.post(f"/api/integrations/jira/records/{record.id}/status/", {})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "DCC_RECORD_VERSION_CONFLICT")
        record.refresh_from_db()
        self.assertEqual(record.title, "Change")
        self.assertEqual(record.version, 2)

    def test_project_filter_applies_before_pagination(self):
        self.record()
        self.assertEqual(self.client.get("/api/integrations/jira/records/?project_slug=hys").data["count"], 1)
        self.assertEqual(self.client.get("/api/integrations/jira/records/?project_slug=gokbey_jandarma").data["count"], 0)
        self.assertEqual(self.client.get("/api/integrations/jira/records/?project_slug=unknown").status_code, 400)

    def test_account_preference_save_does_not_erase_watcher_settings(self):
        # Cache a stale preferences instance as overlapping authenticated requests can do.
        self.assertEqual(self.user.preferences.extra_settings, {})
        response = self.client.patch("/api/integrations/jira/watcher/preferences/", {
            "project_slug": "hys", "detail_field_ids": ["priority"]}, format="json")
        self.assertEqual(response.status_code, 200)
        response = self.client.patch("/api/users/preferences/", {"theme": "dark"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["extra_settings"]["watcher"]["detail_fields"], {"hys": ["priority"]})
        self.assertEqual(self.client.get("/api/integrations/jira/watcher/preferences/").data["detail_fields"], {"hys": ["priority"]})

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_component_snapshot_and_none_keep_existing_project_authorization(self, factory):
        record = self.record()
        issue = self.issue()
        issue.fields.components = []
        factory.return_value.get_issue.return_value = issue
        response = self.client.post(f"/api/integrations/jira/records/{record.pk}/status/", {})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["components"], [])
        self.assertEqual(response.data["project_slugs"], ["hys"])
        record.refresh_from_db()
        self.assertEqual(record.components, [])
        self.assertEqual(self.client.get("/api/integrations/jira/records/").data["results"][0]["components"], [])
        self.project.module_links.filter(domain="jira").delete()
        self.assertEqual(self.client.post(f"/api/integrations/jira/records/{record.pk}/status/", {}).status_code, 404)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_component_preferences_require_an_authorized_tracked_match_and_preserve_other_preferences(self, factory):
        record = self.record()
        factory.return_value.get_issue.return_value = self.issue()
        self.client.post(f"/api/integrations/jira/records/{record.pk}/status/", {})
        url = "/api/integrations/jira/watcher/preferences/"
        payload = {"record_id": str(record.pk), "component_name": "HYS", "detail_field_ids": ["priority"]}
        response = self.client.patch(url, payload, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["component_fields"], {"component:HYS": ["priority"]})
        self.assertEqual(self.client.patch(url, {**payload, "component_name": "Absent"}, format="json").status_code, 400)
        self.client.patch(url, {"outstanding_only": True}, format="json")
        self.assertEqual(self.client.get(url).data["component_fields"], {"component:HYS": ["priority"]})
        self.client.post("/api/users/preferences/reset/")
        self.assertEqual(self.client.get(url).data["component_fields"], {})
        self.client.force_authenticate(grant_jira(get_user_model().objects.create_user("component-outsider"), "watcher"))
        self.assertEqual(self.client.patch(url, payload, format="json").status_code, 404)

    @patch("integrations.jira.watcher_service.jira_connector_for")
    def test_none_component_preference_round_trip_and_invalid_shapes(self, factory):
        record = self.record()
        issue = self.issue()
        issue.fields.components = []
        factory.return_value.get_issue.return_value = issue
        self.client.post(f"/api/integrations/jira/records/{record.pk}/status/", {})
        url = "/api/integrations/jira/watcher/preferences/"
        payload = {"record_id": str(record.pk), "component_name": None, "detail_field_ids": []}
        response = self.client.patch(url, payload, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["component_fields"], {"none": []})
        for invalid in ({"component_name": "HYS", "detail_field_ids": []},
                        {"record_id": str(record.pk), "detail_field_ids": []},
                        {**payload, "component_name": ""}, {**payload, "detail_field_ids": ["attachment"]}):
            self.assertEqual(self.client.patch(url, invalid, format="json").status_code, 400)
