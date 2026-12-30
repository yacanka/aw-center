"""Acceptance tests for Numarator-backed cover page allocation."""

from tests.fixtures.workflow import CatalogTestMixin
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from awcenter.job_executors import resolve_job_executor
from integrations.connections.models import PersonalIntegrationConnection
from integrations.connections.service import seal_credential
from integrations.connections.workflows import disconnect
from integrations.numarator.client import (
    AllocationIdentity, GeneratedNumber, NumaratorAuthenticationError, NumaratorConflictError,
    NumaratorNotSentError, NumaratorTemporaryError,
)
from jobs.models import Job, JobStatus
from jobs.worker import claim_next_job, execute_claimed_job, recover_expired_job
from orgs.models import Panel, PanelAtaChapter, Project, ProjectRoleAssignment

from compliance.models import ComplianceDocument, CoverPage, CoverPageNumberAllocation, DocumentFollow


NUMARATOR_SETTINGS = {
    "NUMARATOR_BASE_URL": "https://numarator.example.test",
    "INTEGRATION_CREDENTIAL_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
}
TOKEN = "dnk_test_secret"


@override_settings(**NUMARATOR_SETTINGS)
class CoverPageNumberingTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.formats = self.enterContext(patch("projects.configuration.numarator_project_formats",
                                               return_value={"hys": ["COVER_PAGE"]}))
        self.media_directory = Path(tempfile.mkdtemp())
        self.private_media_override = override_settings(
            PRIVATE_MEDIA_ROOT=self.media_directory / "private"
        )
        self.private_media_override.enable()
        self.project = Project.objects.get(slug="hys")
        self.panel = Panel.objects.create(
            project=self.project,
            name="Flight",
            discipline="Systems",
            ata="27-00",
        )
        self.editor = get_user_model().objects.create_user("number-editor")
        self.viewer = get_user_model().objects.create_user("number-viewer")
        for user, role in (
            (self.editor, ProjectRoleAssignment.Role.EDITOR),
            (self.viewer, ProjectRoleAssignment.Role.VIEWER),
        ):
            ProjectRoleAssignment.objects.create(
                project=self.project,
                domain=ProjectRoleAssignment.Domain.COMPLIANCE,
                role=role,
                user=user,
            )
        self.client = APIClient()
        self.client.force_authenticate(self.editor)
        self.url = "/api/projects/hys/compliance-documents/number-allocations/"
        self.connection_url = "/api/integrations/numarator/connection/"
        self.connect_numbering(TOKEN)

    def connect_numbering(self, token):
        connection, _ = PersonalIntegrationConnection.objects.get_or_create(
            owner=self.editor, provider="numarator",
        )
        connection.state = PersonalIntegrationConnection.State.CONNECTED
        connection.version += 1
        connection.ciphertext = seal_credential(self.editor, "numarator", token)
        connection.save()

    def tearDown(self):
        self.private_media_override.disable()
        shutil.rmtree(self.media_directory, ignore_errors=True)

    def payload(self, operation_id=None, *, name="Generated document"):
        return {
            "client_operation_id": str(operation_id or uuid4()),
            "document": {
                "panel": self.panel.pk,
                "cover_page": {"issue": "A"},
                "document_name": name,
            },
        }

    def test_duplicate_draft_identity_is_rejected_before_allocating_a_number(self):
        cover = CoverPage.objects.create(project=self.project, number="NUMARATOR-PENDING")
        ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Generated document", panel=self.panel,
        )
        response = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(CoverPageNumberAllocation.objects.exists())
        self.assertFalse(Job.objects.exists())
        payload = self.payload()
        payload["document"]["document_no"] = "TD-2"
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 202)

    def test_company_scopes_drafts_and_distinguishes_open_allocations(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-1")
        ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Generated document", company="First", panel=self.panel,
        )
        payload = self.payload()
        payload["document"]["company"] = " FIRST "
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        self.assertFalse(Job.objects.exists())
        payload["document"]["company"] = "Second"
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 202, response.data)
        allocation, = self.client.get(self.url).data["results"]
        self.assertEqual(allocation["company"], "Second")

    def test_editor_can_enqueue_idempotently_but_viewer_cannot(self):
        payload = self.payload()

        first = self.client.post(self.url, payload, format="json")
        replay = self.client.post(self.url, payload, format="json")
        self.client.force_authenticate(self.viewer)
        rejected = self.client.post(self.url, self.payload(), format="json")

        self.assertEqual(first.status_code, 202)
        self.assertEqual(replay.status_code, 202)
        self.assertEqual(first.data["id"], replay.data["id"])
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(CoverPageNumberAllocation.objects.count(), 1)
        self.assertEqual(Job.objects.count(), 1)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_creation_needs_integrate_and_add_through_worker_completion(self, client_class):
        grants = ProjectRoleAssignment.objects.filter(user=self.editor, project=self.project)
        grants.update(can_integrate=False)
        self.assertEqual(self.client.post(self.url, self.payload(), format="json").status_code, 403)
        grants.update(can_add=False, can_integrate=True)
        self.assertEqual(self.client.post(self.url, self.payload(), format="json").status_code, 403)
        grants.update(can_add=True, can_edit=False)
        target = ComplianceDocument.objects.create(
            project=self.project, document_name="Waiting", panel=self.panel,
            cover_page=CoverPage.objects.create(project=self.project, number=""),
        )
        edit = {**self.payload(name=target.document_name), "document_id": str(target.pk)}
        self.assertEqual(self.client.post(self.url, edit, format="json").status_code, 403)
        pending = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(pending.status_code, 202, pending.data)
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(41, "CP-41", "COVER_PAGE", "active", "request-1")
        client.mark_used.return_value = GeneratedNumber(41, "CP-41", "COVER_PAGE", "used", "request-2")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(allocation.document.cover_page.number, "CP-41")

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_permission_revoked_after_remote_allocation_preserves_number_without_binding(self, client_class):
        grants = ProjectRoleAssignment.objects.filter(user=self.editor, project=self.project)

        def revoke(**kwargs):
            grants.update(can_integrate=False)
            return GeneratedNumber(42, "CP-42", "COVER_PAGE", "active", "request-1")

        client = client_class.return_value
        client.generate_number.side_effect = revoke
        pending = self.client.post(self.url, self.payload(), format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        self.assertEqual(allocation.remote_id, 42)
        self.assertEqual(allocation.current_job.error_code, "PROJECT_ROLE_REQUIRED")
        self.assertFalse(ComplianceDocument.objects.exists())
        resume = f"{self.url}{allocation.pk}/resume/"
        self.assertEqual(self.client.post(resume, {"version": allocation.version}, format="json").status_code, 403)
        grants.update(can_integrate=True)
        self.assertEqual(self.client.post(resume, {"version": allocation.version}, format="json").status_code, 202)
        client.reconcile_allocation.return_value = GeneratedNumber(42, "CP-42", "COVER_PAGE", "active", "check")
        client.mark_used.return_value = GeneratedNumber(42, "CP-42", "COVER_PAGE", "used", "request-2")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        client.generate_number.assert_called_once()
        allocation.refresh_from_db()
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)

    def test_confirmed_disconnect_cancels_unsent_work_and_requires_the_original_key(self):
        created = self.client.post(self.url, self.payload(), format="json")
        allocation = CoverPageNumberAllocation.objects.get(pk=created.data["id"])
        warning = self.client.delete(self.connection_url)
        self.assertEqual(warning.status_code, 409, warning.data)
        self.assertEqual(warning.data["code"], "NUMARATOR_OPEN_ALLOCATIONS")
        self.assertEqual(warning.data["open_allocations"], 1)
        self.assertEqual(allocation.current_job.status, JobStatus.QUEUED)

        disconnected = self.client.delete(self.connection_url, {
            "confirm_open_allocations": True,
            "connection_version": warning.data["connection_version"],
        }, format="json")
        self.assertEqual(disconnected.status_code, 204)
        allocation.current_job.refresh_from_db()
        self.assertEqual(allocation.current_job.status, JobStatus.CANCELLED)
        options_url = self.url.replace("number-allocations", "numbering-options")
        options = self.client.get(options_url).data
        self.assertTrue(options["configured"])
        self.assertFalse(options["available"])
        self.assertEqual(options["formats"], [])
        self.assertEqual(self.client.post(self.url, self.payload(), format="json").status_code, 409)

        resume_url = f"{self.url}{allocation.id}/resume/"
        self.connect_numbering("dnk_different_key")
        denied = self.client.post(resume_url, {"version": allocation.version}, format="json")
        self.assertEqual(denied.data["code"], "NUMARATOR_CREDENTIAL_CHANGED")
        self.assertEqual(Job.objects.count(), 1)
        self.connect_numbering(TOKEN)
        resumed = self.client.post(resume_url, {"version": allocation.version}, format="json")
        self.assertEqual(resumed.status_code, 202, resumed.data)
        self.assertEqual(Job.objects.count(), 2)

    @patch("integrations.numarator.connection.NumaratorClient")
    def test_connect_verifies_worker_format_without_putting_key_in_job(self, client_class):
        disconnect(self.editor, "numarator")
        result = self.client.post(self.connection_url, {"token": TOKEN}, format="json")
        self.assertEqual(result.status_code, 202, result.data)
        self.assertEqual(result.data["state"], "checking")
        self.assertNotIn(TOKEN, str(result.data))
        client_class.assert_not_called()

        job = Job.objects.get(kind="integrations.validate_numarator_connection", owner=self.editor)
        self.assertEqual(set(job.parameters), {"connection_version"})
        with job.input_file.open("rb") as artifact:
            self.assertNotIn(TOKEN.encode(), artifact.read())
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        self.assertEqual(self.client.get(self.connection_url).data["state"], "connected")
        client_class.assert_called_once_with(token=TOKEN)
        client_class.return_value.describe_format.assert_called_once_with("COVER_PAGE")
        client_class.return_value.generate_number.assert_not_called()

    @patch("integrations.numarator.connection.NumaratorClient")
    def test_key_without_any_permitted_format_never_becomes_connected(self, client_class):
        from integrations.numarator.client import NumaratorRejectedError

        disconnect(self.editor, "numarator")
        client_class.return_value.describe_format.side_effect = NumaratorRejectedError("Denied")
        self.assertEqual(self.client.post(self.connection_url, {"token": TOKEN}, format="json").status_code, 202)
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        self.assertEqual(self.client.get(self.connection_url).data["state"], "disconnected")
        self.assertEqual(Job.objects.get().error_code, "NUMARATOR_FORMAT_ACCESS_REQUIRED")
        client_class.return_value.generate_number.assert_not_called()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_disconnect_while_format_is_read_prevents_number_generation(self, client_class):
        response = self.client.post(self.url, self.payload(), format="json")
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        connection = PersonalIntegrationConnection.objects.get(owner=self.editor, provider="numarator")

        def read_format(_format):
            disconnect(self.editor, "numarator", confirm=True, version=connection.version)
            return {"fields": []}

        client_class.return_value.describe_format.side_effect = read_format
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation.current_job.refresh_from_db()
        self.assertEqual(allocation.current_job.error_code, "INTEGRATION_CONNECTION_REQUIRED")
        client_class.return_value.generate_number.assert_not_called()
        client_class.assert_called_once_with(token=TOKEN)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_reconnecting_the_same_key_does_not_restart_a_running_attempt(self, client_class):
        response = self.client.post(self.url, self.payload(), format="json")
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        connection = PersonalIntegrationConnection.objects.get(owner=self.editor, provider="numarator")

        def read_format(_format):
            disconnect(self.editor, "numarator", confirm=True, version=connection.version)
            self.connect_numbering(TOKEN)
            return {"fields": []}

        client_class.return_value.describe_format.side_effect = read_format
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation.current_job.refresh_from_db()
        self.assertEqual(allocation.current_job.error_code, "NUMARATOR_CONNECTION_CHANGED")
        client_class.return_value.generate_number.assert_not_called()

        resumed = self.client.post(f"{self.url}{allocation.id}/resume/", {
            "version": allocation.version,
        }, format="json")
        self.assertEqual(resumed.status_code, 202, resumed.data)
        new_job = Job.objects.get(pk=resumed.data["job"]["id"])
        self.assertNotEqual(new_job.id, allocation.current_job_id)
        self.assertEqual(new_job.parameters["connection_version"], connection.version + 2)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_failed_old_request_does_not_disconnect_new_same_key_connection(self, client_class):
        self.client.post(self.url, self.payload(), format="json")
        connection = PersonalIntegrationConnection.objects.get(owner=self.editor, provider="numarator")

        def read_format(_format):
            disconnect(self.editor, "numarator", confirm=True, version=connection.version)
            self.connect_numbering(TOKEN)
            raise NumaratorAuthenticationError("Numarator rejected this key.")

        client_class.return_value.describe_format.side_effect = read_format
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        connection.refresh_from_db()
        self.assertEqual(connection.state, PersonalIntegrationConnection.State.CONNECTED)
        self.assertEqual(connection.version, 3)
        client_class.return_value.generate_number.assert_not_called()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_legacy_allocation_never_executes_with_personal_key(self, client_class):
        response = self.client.post(self.url, self.payload(), format="json")
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        CoverPageNumberAllocation.objects.filter(pk=allocation.pk).update(
            credential_fingerprint="abcd1234abcd1234",
        )
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation.current_job.refresh_from_db()
        self.assertEqual(allocation.current_job.error_code, "NUMARATOR_CREDENTIAL_CHANGED")
        client_class.assert_not_called()

    def test_unattached_allocation_is_listed_by_status_and_current_owner(self):
        pending = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(pending.status_code, 202)
        page = self.client.get(self.url, {"status": "requested"})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.data["results"][0]["id"], pending.data["id"])
        self.assertEqual(page.data["results"][0]["document_name"], "Generated document")
        self.assertTrue(page.data["results"][0]["can_resume"])
        self.assertEqual(self.client.get(self.url, {"status": "use_pending"}).data["count"], 0)
        self.assertEqual(self.client.get(self.url, {"status": "bogus"}).status_code, 400)
        other = get_user_model().objects.create_user("another-editor")
        ProjectRoleAssignment.objects.create(project=self.project, user=other, domain="compliance", role="editor")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(self.url).data["count"], 0)

    def test_project_manager_can_review_another_users_allocation_but_cannot_resume_it(self):
        response = self.client.post(self.url, self.payload(), format="json")
        manager = get_user_model().objects.create_user("number-manager")
        ProjectRoleAssignment.objects.create(
            project=self.project, user=manager, domain="compliance", role="manager",
        )
        detail_url = f'{self.url}{response.data["id"]}/'
        self.client.force_authenticate(manager)
        self.assertEqual(self.client.get(detail_url).status_code, 200)
        self.assertFalse(self.client.get(detail_url).data["can_resume"])
        self.assertFalse(self.client.get(self.url).data["results"][0]["can_resume"])

        resumed = self.client.post(f"{detail_url}resume/", {"version": 1}, format="json")

        self.assertEqual(resumed.status_code, 403)
        self.assertEqual(Job.objects.count(), 1)

    def test_same_operation_with_different_document_is_rejected(self):
        operation_id = uuid4()
        self.client.post(self.url, self.payload(operation_id), format="json")

        response = self.client.post(
            self.url,
            self.payload(operation_id, name="Different document"),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "NUMARATOR_ALLOCATION_CONFLICT")

    def test_resume_rejects_a_stale_allocation_version(self):
        response = self.client.post(self.url, self.payload(), format="json")
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        allocation.version = 2
        allocation.save(update_fields=["version", "updated_at"])

        resumed = self.client.post(
            f"{self.url}{allocation.id}/resume/",
            {"version": 1},
            format="json",
        )

        self.assertEqual(resumed.status_code, 409)
        self.assertEqual(resumed.data["code"], "VERSION_CONFLICT")
        self.assertEqual(Job.objects.count(), 1)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_named_empty_panel_survives_numbering_preview_and_worker(self, client_class):
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(
            43, "CP-2026-0043", "COVER_PAGE", "active", "num-request-1",
        )
        client.mark_used.return_value = GeneratedNumber(
            43, "CP-2026-0043", "COVER_PAGE", "used", "num-request-2",
        )
        payload = self.payload()
        payload["document"].update(panel=None, panel_name="New panel", ata=None)
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 202, response.data)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        self.assertEqual(allocation.document_snapshot["panel_assignments"], [
            {"panel": None, "name": "New panel", "ata_chapters": []},
        ])
        self.assertFalse(Panel.objects.filter(project=self.project, name="New panel").exists())
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation.refresh_from_db()
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(allocation.document.panel.name, "New panel")
        self.assertEqual(allocation.document.panel.ata, "")
        replay = self.client.post(self.url, payload, format="json")
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(replay.data["id"], response.data["id"])
        self.assertEqual(Job.objects.count(), 1)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_worker_creates_document_and_marks_number_used(self, client_class):
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(
            41, "CP-2026-0041", "COVER_PAGE", "active", "num-request-1"
        )
        client.mark_used.return_value = GeneratedNumber(
            41, "CP-2026-0041", "COVER_PAGE", "used", "num-request-2"
        )
        response = self.client.post(self.url, self.payload(), format="json")

        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)

        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        allocation.current_job.refresh_from_db()
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(allocation.current_job.status, JobStatus.SUCCEEDED)
        self.assertEqual(allocation.document.cover_page.number, "CP-2026-0041")
        self.assertEqual(ComplianceDocument.objects.count(), 1)
        client.generate_number.assert_called_once()
        client.mark_used.assert_called_once_with(41, expected=AllocationIdentity(
            remote_id=41, number="CP-2026-0041", format_code="COVER_PAGE", context_data={"project": self.project.slug},
            external_reference=str(allocation.id),
            metadata={"source": "aw-center", "project": self.project.slug, "allocation_id": str(allocation.id)},
        ))

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_calendar_dates_survive_idempotent_allocation_and_worker_execution(self, client_class):
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(
            42, "CP-2026-0042", "COVER_PAGE", "active", "num-request-1",
        )
        client.mark_used.return_value = GeneratedNumber(
            42, "CP-2026-0042", "COVER_PAGE", "used", "num-request-2",
        )
        payload = self.payload()
        dates = {
            "target_date": "2026-11-06",
            "revised_target_date": "2026-11-07",
            "release_date": "2026-11-08",
        }
        payload["document"].update(dates)

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 202, response.data)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        for field, value in dates.items():
            self.assertEqual(allocation.document_snapshot[field], value)
        replay = self.client.post(self.url, payload, format="json")
        self.assertEqual(replay.status_code, 202, replay.data)
        self.assertEqual(replay.data["id"], response.data["id"])
        self.assertEqual(Job.objects.count(), 1)

        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)

        allocation.refresh_from_db()
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(allocation.current_job.status, JobStatus.SUCCEEDED)
        self.assertEqual(allocation.document.target_date, date(2026, 11, 6))
        self.assertEqual(allocation.document.revised_target_date, date(2026, 11, 7))
        self.assertEqual(allocation.document.release_date, date(2026, 11, 8))
        completed_replay = self.client.post(self.url, payload, format="json")
        self.assertEqual(completed_replay.status_code, 200, completed_replay.data)
        for field, value in dates.items():
            self.assertEqual(completed_replay.data["document"][field], value)
        payload["document"]["target_date"] = "2026-11-09"
        conflict = self.client.post(self.url, payload, format="json")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.data["code"], "NUMARATOR_ALLOCATION_CONFLICT")
        self.assertEqual(CoverPageNumberAllocation.objects.count(), 1)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_worker_rejects_an_allocation_after_project_is_disabled(self, client_class):
        response = self.client.post(self.url, self.payload(), format="json")
        self.project.enabled = False
        self.project.save(update_fields=["enabled"])

        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)

        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        allocation.current_job.refresh_from_db()
        self.assertEqual(allocation.current_job.status, JobStatus.FAILED)
        self.assertEqual(allocation.current_job.error_code, "PROJECT_ROLE_REQUIRED")
        self.assertEqual(ComplianceDocument.objects.count(), 0)
        client_class.assert_not_called()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_worker_assigns_number_to_existing_unnumbered_document(self, client_class):
        ProjectRoleAssignment.objects.filter(user=self.editor).update(can_add=False)
        cover_page = CoverPage.objects.create(project=self.project, number="", issue="A")
        document = ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=cover_page,
            document_name="Waiting for a number",
            document_no="TD-ORIGINAL",
        )
        follow = DocumentFollow.objects.create(user=self.editor, document=document)
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(
            43, "CP-2026-0043", "COVER_PAGE", "active", "num-request-1"
        )
        client.mark_used.return_value = GeneratedNumber(
            43, "CP-2026-0043", "COVER_PAGE", "used", "num-request-2"
        )
        payload = self.payload(name=document.document_name)
        payload["document_id"] = str(document.id)
        payload["document"]["document_no"] = "TD-EDITED"

        response = self.client.post(self.url, payload, format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)

        document.refresh_from_db()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(document.cover_page.number, "CP-2026-0043")
        self.assertEqual(document.version, 2)
        self.assertEqual(ComplianceDocument.objects.count(), 1)
        self.assertTrue(DocumentFollow.objects.filter(pk=follow.pk, document=document).exists())

    def test_deleted_target_cannot_start_numbering_after_validation(self):
        from compliance.numbering import create_allocation

        document, payload = self.existing_payload()

        def delete_before_enqueue(**kwargs):
            document.delete()
            return create_allocation(**kwargs)

        with patch("compliance.numbering_views.create_allocation", side_effect=delete_before_enqueue):
            response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "VERSION_CONFLICT")
        self.assertFalse(CoverPageNumberAllocation.objects.exists())
        self.assertFalse(Job.objects.exists())

    def test_existing_document_allocation_rejects_missing_document_or_shared_cover_page(self):
        cover_page = CoverPage.objects.create(project=self.project, number="", issue="A")
        existing = ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=cover_page,
            document_name="Existing document",
        )
        missing_response = self.client.post(
            self.url,
            {**self.payload(name=existing.document_name), "document_id": str(uuid4())},
            format="json",
        )
        ComplianceDocument.objects.create(
            project=self.project,
            panel=self.panel,
            cover_page=cover_page,
            document_name="Shared-cover document",
        )
        shared_response = self.client.post(
            self.url,
            {**self.payload(name=existing.document_name), "document_id": str(existing.pk)},
            format="json",
        )

        self.assertEqual(missing_response.status_code, 400)
        self.assertEqual(shared_response.status_code, 400)
        self.assertEqual(CoverPageNumberAllocation.objects.count(), 0)
        self.assertEqual(Job.objects.count(), 0)

    def test_manual_document_accepts_a_blank_number_without_enqueuing_an_allocation(self):
        response = self.client.post(
            "/api/projects/hys/compliance-documents/",
            {
                "panel": self.panel.pk,
                "cover_page": {"number": "", "issue": "A"},
                "document_name": "Number later",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        document = ComplianceDocument.objects.get(pk=response.data["id"])
        self.assertEqual(document.cover_page.number, "")
        self.assertEqual(document.cover_page.issue, "A")
        self.assertFalse(CoverPageNumberAllocation.objects.exists())
        self.assertFalse(Job.objects.exists())

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_use_notification_retry_does_not_create_another_document(self, client_class):
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(
            42, "CP-2026-0042", "COVER_PAGE", "active", "num-request-1"
        )
        client.mark_used.side_effect = NumaratorTemporaryError("Numarator did not respond in time.")
        response = self.client.post(self.url, self.payload(), format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])

        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.USE_PENDING)
        self.assertEqual(ComplianceDocument.objects.count(), 1)
        self.assertEqual(allocation.current_job.status, JobStatus.FAILED)
        self.assertIn("document is saved", allocation.current_job.message)
        self.assertIn("did not respond in time", allocation.error_detail)

        client.mark_used.side_effect = None
        client.reconcile_allocation.return_value = client.generate_number.return_value
        client.mark_used.return_value = GeneratedNumber(
            42, "CP-2026-0042", "COVER_PAGE", "used", "num-request-2"
        )
        resumed = self.client.post(
            f"{self.url}{allocation.id}/resume/",
            {"version": allocation.version},
            format="json",
        )
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)

        allocation.refresh_from_db()
        self.assertEqual(resumed.status_code, 202)
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(ComplianceDocument.objects.count(), 1)
        client.generate_number.assert_called_once()
        self.assertEqual(client.mark_used.call_count, 2)

    def resume_numbering(self, allocation):
        resumed = self.client.post(
            f"{self.url}{allocation.id}/resume/", {"version": allocation.version}, format="json",
        )
        self.assertEqual(resumed.status_code, 202, resumed.data)
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation.refresh_from_db()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_missing_generation_response_reconciles_by_original_snapshot_before_binding(self, client_class):
        client = client_class.return_value
        client.generate_number.side_effect = NumaratorTemporaryError("Numarator did not respond in time.")
        pending = self.client.post(self.url, self.payload(), format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.RECONCILIATION_REQUIRED)
        self.assertIsNone(allocation.remote_id)
        client.reconcile_allocation.return_value = GeneratedNumber(49, "CP-49", "COVER_PAGE", "active", "read")
        client.mark_used.return_value = GeneratedNumber(49, "CP-49", "COVER_PAGE", "used", "used")

        self.resume_numbering(allocation)

        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(allocation.document.cover_page.number, "CP-49")
        client.generate_number.assert_called_once()
        client.describe_format.assert_called_once()
        client.reconcile_allocation.assert_called_once()
        expected = client.reconcile_allocation.call_args.args[0]
        self.assertEqual(expected.format_code, allocation.format_code)
        self.assertEqual(expected.external_reference, str(allocation.id))
        self.assertEqual(expected.context_data, allocation.context_data)
        self.assertEqual(expected.metadata, client.generate_number.call_args.kwargs["metadata"])
        self.assertEqual(client.mark_used.call_args.kwargs["expected"].remote_id, 49)
        client.mark_used.assert_called_once()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_expired_worker_with_no_matching_number_never_reissues_even_after_another_resume(self, client_class):
        pending = self.client.post(self.url, self.payload(), format="json")
        claimed = claim_next_job("expired-worker")
        Job.objects.filter(pk=claimed.pk).update(lease_expires_at=timezone.now() - timedelta(seconds=1))
        recover_expired_job(claimed.pk)
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        self.assertEqual(allocation.current_job.status, JobStatus.RECONCILIATION_REQUIRED)
        client = client_class.return_value
        client.reconcile_allocation.side_effect = NumaratorConflictError("Allocation not verified.")

        for _ in range(2):
            self.resume_numbering(allocation)
            self.assertEqual(allocation.current_job.status, JobStatus.RECONCILIATION_REQUIRED)
            self.assertIsNone(allocation.remote_id)
        client.generate_number.assert_not_called()
        client.mark_used.assert_not_called()
        self.assertEqual(client.reconcile_allocation.call_count, 2)
        self.assertFalse(ComplianceDocument.objects.exists())

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_lease_loss_during_generation_is_recoverable_after_job_retention(self, client_class):
        pending = self.client.post(self.url, self.payload(), format="json")
        claimed = claim_next_job("expired-worker")
        client = client_class.return_value

        def lose_lease(**kwargs):
            Job.objects.filter(pk=claimed.pk).update(lease_expires_at=timezone.now() - timedelta(seconds=1))
            return GeneratedNumber(53, "CP-53", "COVER_PAGE", "active", "lost")

        client.generate_number.side_effect = lose_lease
        execute_claimed_job(claimed, resolve_job_executor)
        recover_expired_job(claimed.pk)
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        self.assertIsNone(allocation.remote_id)
        self.assertEqual(allocation.current_job.status, JobStatus.RECONCILIATION_REQUIRED)
        # A retained allocation survives the original job's SET_NULL on cleanup.
        allocation.current_job = None
        allocation.save(update_fields=["current_job"])
        client.reconcile_allocation.return_value = GeneratedNumber(53, "CP-53", "COVER_PAGE", "active", "read")
        client.mark_used.return_value = GeneratedNumber(53, "CP-53", "COVER_PAGE", "used", "used")
        self.resume_numbering(allocation)
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(allocation.document.cover_page.number, "CP-53")
        client.generate_number.assert_called_once()
        client.reconcile_allocation.assert_called_once()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_throttled_generation_can_use_the_original_idempotency_key_on_resume(self, client_class):
        client = client_class.return_value
        client.generate_number.side_effect = [
            NumaratorNotSentError("Numarator rate limit."),
            GeneratedNumber(54, "CP-54", "COVER_PAGE", "active", "created"),
        ]
        client.mark_used.return_value = GeneratedNumber(54, "CP-54", "COVER_PAGE", "used", "used")
        pending = self.client.post(self.url, self.payload(), format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        self.assertEqual(allocation.current_job.status, JobStatus.FAILED)
        self.assertTrue(allocation.current_job.retryable)
        self.resume_numbering(allocation)
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        first, second = client.generate_number.call_args_list
        self.assertEqual(first, second)
        client.reconcile_allocation.assert_not_called()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_unbound_used_replay_cannot_number_an_existing_blank_cover(self, client_class):
        document, payload = self.existing_payload()
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(50, "CP-50", "COVER_PAGE", "used", "replay")
        pending = self.client.post(self.url, payload, format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)

        document.refresh_from_db()
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        self.assertEqual(allocation.current_job.status, JobStatus.RECONCILIATION_REQUIRED)
        self.assertEqual(document.cover_page.number, "")
        self.assertEqual(document.version, 1)
        client.mark_used.assert_not_called()

    def test_ambiguous_usage_readback_finishes_without_rebinding_or_another_patch(self):
        from integrations.numarator.client import NumaratorClient
        from tests.integrations.test_numarator_client import FakeSession, number_record, result

        pending = self.client.post(self.url, self.payload(), format="json")
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])
        record = number_record(
            context_data=allocation.context_data, external_reference=str(allocation.id),
            metadata={"source": "aw-center", "project": self.project.slug, "allocation_id": str(allocation.id)},
        )
        used = {**record, "status": "used", "valid": False, "used_at": "2026-01-01T00:00:00Z"}
        detail = result(used)
        detail.headers["X-Request-ID"] = "verified"
        session = FakeSession(
            result({"code": allocation.format_code, "required_context": []}),
            result(record),
            result({"id": record["id"], "status": "used", "valid": False}),
            result([used], pagination={"count": 1, "total_pages": 1, "current_page": 1, "page_size": 2, "next": None}),
            detail,
        )
        with patch("compliance.numbering_executor.NumaratorClient", side_effect=lambda token: NumaratorClient(
            token=token, session=session,
        )):
            execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
            allocation.refresh_from_db()
            document_id = allocation.document_id
            self.assertEqual(allocation.current_job.status, JobStatus.RECONCILIATION_REQUIRED)
            self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.USE_PENDING)
            self.resume_numbering(allocation)

        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)
        self.assertEqual(allocation.document_id, document_id)
        self.assertEqual(allocation.remote_request_id, "verified")
        self.assertEqual(ComplianceDocument.objects.count(), 1)
        self.assertEqual([call[0] for call in session.calls], ["GET", "POST", "PATCH", "GET", "GET"])
        self.assertEqual(session.calls[2][2]["json"], {"status": "used"})
        self.assertEqual(session.calls[3][2]["params"]["external_reference"], str(allocation.id))

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_recovery_checks_credential_again_after_readback_before_binding(self, client_class):
        client = client_class.return_value
        client.generate_number.side_effect = NumaratorConflictError("The response was interrupted.")
        pending = self.client.post(self.url, self.payload(), format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=pending.data["id"])

        def reconnect(expected):
            self.connect_numbering(TOKEN)
            return GeneratedNumber(52, "CP-52", "COVER_PAGE", "active", "read")

        client.reconcile_allocation.side_effect = reconnect
        self.resume_numbering(allocation)
        self.assertEqual(allocation.current_job.error_code, "NUMARATOR_CONNECTION_CHANGED")
        self.assertFalse(ComplianceDocument.objects.exists())
        client.mark_used.assert_not_called()
        client.generate_number.assert_called_once()

    def test_options_expose_readiness_without_secret_values(self):
        response = self.client.get(
            "/api/projects/hys/compliance-documents/numbering-options/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "provider": "numarator",
                "configured": True,
                "available": True,
                "supports": ["create_document", "assign_existing_document"],
                "formats": ["COVER_PAGE"],
            },
        )
        self.assertNotIn("dnk_", response.content.decode("utf-8"))
        self.assertNotIn("numarator.example.test", response.content.decode("utf-8"))

    def test_format_selection_is_required_allowlisted_and_idempotent(self):
        self.formats.return_value = {"hys": ["COVER_PAGE", "CP_ALT"]}
        options = self.client.get(self.url.replace("number-allocations", "numbering-options"))
        self.assertEqual(options.data["formats"], ["COVER_PAGE", "CP_ALT"])
        payload = self.payload()
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        payload["format_code"] = "OTHER_PROJECT"
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        payload["format_code"] = "CP_ALT"
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(CoverPageNumberAllocation.objects.get(pk=response.data["id"]).format_code, "CP_ALT")
        payload["format_code"] = "COVER_PAGE"
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 409)
        self.assertEqual(Job.objects.count(), 1)

    def existing_payload(self, name="Unnumbered"):
        cover = CoverPage.objects.create(project=self.project, number="", issue="A")
        document = ComplianceDocument.objects.create(
            project=self.project, panel=self.panel, cover_page=cover, document_name=name,
        )
        payload = self.payload(name="Edited before numbering")
        payload["document_id"] = str(document.pk)
        payload["document"]["version"] = document.version
        payload["document"]["notes"] = "Saved with the selected number"
        payload["document"]["cover_page"] = {"issue": "B", "version": cover.version}
        return document, payload

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_existing_allocation_saves_edits_and_replays_after_completion(self, client_class):
        document, payload = self.existing_payload()
        client = client_class.return_value
        client.generate_number.return_value = GeneratedNumber(45, "CP-0045", "COVER_PAGE", "active", "")
        client.mark_used.return_value = GeneratedNumber(45, "CP-0045", "COVER_PAGE", "used", "")
        response = self.client.post(self.url, payload, format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        replay = self.client.post(self.url, payload, format="json")
        document.refresh_from_db()
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["id"], response.data["id"])
        self.assertEqual(document.document_name, "Edited before numbering")
        self.assertEqual(document.notes, "Saved with the selected number")
        self.assertEqual(document.cover_page.number, "CP-0045")
        self.assertEqual(document.cover_page.issue, "B")
        self.assertEqual(document.version, 2)
        self.assertEqual(document.cover_page.version, 2)
        self.assertEqual(Job.objects.count(), 1)

    def test_existing_allocation_rejects_stale_versions_and_duplicate_operations(self):
        document, payload = self.existing_payload()
        payload["document"]["version"] = 20
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 409)
        payload["document"]["version"] = document.version
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 202)
        payload["client_operation_id"] = str(uuid4())
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 409)
        self.assertEqual(Job.objects.count(), 1)

    def test_unfinished_existing_allocation_can_be_reopened_only_by_its_actor(self):
        document, payload = self.existing_payload()
        created = self.client.post(self.url, payload, format="json")
        restored = self.client.get(self.url, {"document_id": str(document.pk)})
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.data["allocation"]["id"], created.data["id"])
        self.assertEqual(restored.data["allocation"]["format_code"], "COVER_PAGE")
        other = get_user_model().objects.create_user("another-number-editor")
        ProjectRoleAssignment.objects.create(
            project=self.project, domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR, user=other,
        )
        self.client.force_authenticate(other)
        hidden = self.client.get(self.url, {"document_id": str(document.pk)})
        self.assertIsNone(hidden.data["allocation"])
        self.assertEqual(self.client.get(self.url, {"document_id": "invalid"}).status_code, 400)
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(self.url, {"document_id": str(document.pk)}).status_code, 403)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_edit_during_remote_allocation_does_not_overwrite_or_mark_used(self, client_class):
        document, payload = self.existing_payload()
        response = self.client.post(self.url, payload, format="json")
        def concurrent_edit(**kwargs):
            document.version += 1
            document.document_name = "Another editor's change"
            document.save()
            return GeneratedNumber(46, "CP-0046", "COVER_PAGE", "active", "")
        client_class.return_value.generate_number.side_effect = concurrent_edit
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        document.refresh_from_db()
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.RECONCILIATION_REQUIRED)
        self.assertEqual(document.cover_page.number, "")
        self.assertEqual(document.document_name, "Another editor's change")
        client_class.return_value.mark_used.assert_not_called()

    def test_missing_cover_page_filter_is_scoped_paginated_and_excludes_deleted(self):
        first, _ = self.existing_payload("First")
        second, _ = self.existing_payload("Second")
        removed, _ = self.existing_payload("Removed")
        removed.delete()
        numbered, _ = self.existing_payload("Numbered")
        numbered.cover_page.number = "CP-EXISTING"
        numbered.cover_page.save()
        other_project = Project.objects.exclude(pk=self.project.pk).first()
        other_cover = CoverPage.objects.create(project=other_project, number="", issue="A")
        ComplianceDocument.objects.create(project=other_project, cover_page=other_cover, document_name="Other project")
        url = self.url.replace("number-allocations/", "")
        self.client.force_authenticate(self.viewer)
        response = self.client.get(url, {"missing_cover_page": "true", "page_size": 1})
        next_page = self.client.get(url, {"missing_cover_page": "true", "page_size": 1, "page": 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertIsNotNone(response.data["next"])
        self.assertEqual(
            {response.data["results"][0]["id"], next_page.data["results"][0]["id"]},
            {str(first.pk), str(second.pk)},
        )
        present = self.client.get(url, {"missing_cover_page": "false"})
        self.assertEqual(present.data["count"], 1)
        self.assertEqual(present.data["results"][0]["id"], str(numbered.pk))
        self.assertEqual(self.client.get(url, {"missing_cover_page": "invalid"}).status_code, 400)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(url, {"missing_cover_page": "true"}).status_code, 403)

    @patch("compliance.numbering_formats.NumaratorClient")
    def test_format_fields_are_read_by_worker_with_owner_scoped_artifact(self, client_class):
        client_class.return_value.describe_format.return_value = {
            "code": "COVER_PAGE", "fields": [
                {"key": "department", "required": False, "default": "GEN", "max_length": 10},
                {"key": "branch", "required": True, "default": None, "max_length": 3},
            ],
        }
        url = self.url.replace("number-allocations", "numbering-options")
        payload = {"client_operation_id": str(uuid4()), "format_code": "COVER_PAGE"}
        response = self.client.post(url, payload, format="json")
        replay = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["id"], replay.data["id"])
        client_class.assert_not_called()
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.status, JobStatus.SUCCEEDED)
        result = self.client.get(f"/api/jobs/{job.id}/download/")
        self.assertEqual(result.status_code, 200)
        import json
        data = json.loads(b"".join(result.streaming_content))
        self.assertEqual(data["fields"][0]["default"], "GEN")
        self.assertEqual(data["schema_version"], 1)
        client_class.return_value.close.assert_called_once()
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(f"/api/jobs/{job.id}/download/").status_code, 404)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 403)

    def test_format_read_rejects_other_project_format_and_requires_csrf(self):
        url = self.url.replace("number-allocations", "numbering-options")
        payload = {"client_operation_id": str(uuid4()), "format_code": "OTHER"}
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 400)
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.editor)
        payload["format_code"] = "COVER_PAGE"
        self.assertEqual(csrf_client.post(url, payload, format="json").status_code, 403)
        self.assertEqual(Job.objects.count(), 0)

    def test_format_job_preserves_safe_authentication_failure(self):
        from integrations.numarator.client import NumaratorClient
        from tests.integrations.test_numarator_client import FakeResponse, FakeSession

        remote = FakeResponse({"detail": "private upstream data"}, status_code=401)
        client = NumaratorClient(token=TOKEN, session=FakeSession(remote))
        url = self.url.replace("number-allocations", "numbering-options")
        response = self.client.post(url, {
            "client_operation_id": str(uuid4()), "format_code": "COVER_PAGE",
        }, format="json")
        self.assertEqual(response.status_code, 202)
        with patch("compliance.numbering_formats.NumaratorClient", return_value=client):
            execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.status, JobStatus.FAILED)
        self.assertEqual(job.error_code, "INTEGRATION_CONNECTION_REQUIRED")
        self.assertIn("API key", job.message)
        self.assertNotIn("private upstream data", job.message)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_custom_context_is_persisted_sent_and_part_of_idempotency(self, client_class):
        client = client_class.return_value
        client.describe_format.return_value = {"fields": [
            {"key": "department", "required": False, "default": "GEN", "max_length": 10},
        ]}
        client.generate_number.return_value = GeneratedNumber(81, "CP-ENG-81", "COVER_PAGE", "active", "")
        client.mark_used.return_value = GeneratedNumber(81, "CP-ENG-81", "COVER_PAGE", "used", "")
        payload = self.payload()
        payload["context_data"] = {"department": "ENG"}
        first = self.client.post(self.url, payload, format="json")
        self.assertEqual(first.status_code, 202)
        self.assertEqual(first.data["context_data"], {"department": "ENG"})
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        self.assertEqual(client.generate_number.call_args.kwargs["context_data"], {"department": "ENG"})
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 200)
        payload["context_data"]["department"] = "GEN"
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 409)
        self.assertEqual(Job.objects.count(), 1)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_document_keywords_are_resolved_persisted_and_sent(self, client_class):
        client = client_class.return_value
        client.describe_format.return_value = {"fields": [
            {"key": key, "required": True, "default": None, "max_length": 4}
            for key in ("ata", "moc")
        ]}
        client.generate_number.return_value = GeneratedNumber(81, "CP-2700-0", "COVER_PAGE", "active", "")
        client.mark_used.return_value = GeneratedNumber(81, "CP-2700-0", "COVER_PAGE", "used", "")
        payload = self.payload()
        payload["document"]["moc"] = "0"
        payload["context_data"] = {"ata": "wrong", "moc": "9", "ATA": "manual"}
        first = self.client.post(self.url, payload, format="json")
        expected = {"ata": "2700", "moc": "0", "ATA": "manual"}
        self.assertEqual(first.status_code, 202)
        self.assertEqual(first.data["context_data"], expected)
        self.panel.refresh_from_db()
        self.assertEqual(self.panel.ata, "27-00")
        PanelAtaChapter.objects.create(project=self.project, panel=self.panel, ata="21-00")
        self.panel.refresh_from_db()
        self.assertEqual(self.panel.ata, "21-00")
        replay = self.client.post(self.url, payload, format="json")
        self.assertEqual(replay.status_code, 202, replay.data)
        self.assertEqual(replay.data["context_data"], expected)
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        self.assertEqual(client.generate_number.call_args.kwargs["context_data"], expected)
        allocation = CoverPageNumberAllocation.objects.get(pk=first.data["id"])
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.COMPLETED)

    def test_numbering_sends_only_the_multiple_token_and_keeps_the_exact_methods(self):
        payload = self.payload()
        payload["document"]["moc_values"] = ["6", "4"]
        payload["context_data"] = {"moc": "9"}
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 202, response.data)
        self.assertEqual(response.data["context_data"]["moc"], "M")
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        self.assertEqual(allocation.document_snapshot["moc_values"], ["4", "6"])

    def test_numbering_requires_one_assigned_chapter_for_a_multi_ata_document(self):
        PanelAtaChapter.objects.create(project=self.project, panel=self.panel, ata="28-00")
        payload = self.payload()
        del payload["document"]["panel"]
        payload["document"]["panel_assignments"] = [{
            "panel": self.panel.pk, "name": self.panel.name, "ata_chapters": ["27-00", "28-00"],
        }]
        payload["document"]["unassigned_ata_chapters"] = ["99-00"]
        payload["context_data"] = {"ata": "2700"}
        for extra in ({}, {"ata_chapter": "99-00"}):
            with self.subTest(extra=extra):
                rejected = self.client.post(self.url, {**payload, **extra}, format="json")
                self.assertEqual(rejected.status_code, 400, rejected.data)
                self.assertIn("ata_chapter", rejected.data["errors"])
        self.assertFalse(Job.objects.exists())

        payload["ata_chapter"] = "28-00"
        accepted = self.client.post(self.url, payload, format="json")
        self.assertEqual(accepted.status_code, 202, accepted.data)
        self.assertEqual(accepted.data["context_data"], {"ata": "2800"})
        replay = self.client.post(self.url, payload, format="json")
        self.assertEqual(replay.data["id"], accepted.data["id"])
        conflict = self.client.post(self.url, {**payload, "ata_chapter": "27-00"}, format="json")
        self.assertEqual(conflict.status_code, 409, conflict.data)
        self.assertEqual(Job.objects.count(), 1)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_missing_document_keyword_cannot_be_replaced_by_manual_input(self, client_class):
        client = client_class.return_value
        client.describe_format.return_value = {"fields": [
            {"key": "moc", "required": True, "default": None, "max_length": 1},
        ]}
        payload = self.payload()
        payload["context_data"] = {"moc": "3"}
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.data["context_data"], {})
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        self.assertEqual(allocation.current_job.error_code, "NUMARATOR_CONTEXT_INVALID")
        client.generate_number.assert_not_called()

    def test_existing_document_keywords_use_existing_values_when_omitted(self):
        cover = CoverPage.objects.create(project=self.project, number="")
        document = ComplianceDocument.objects.create(
            project=self.project, panel=self.panel, cover_page=cover, document_name="Existing", moc="2",
        )
        payload = self.payload(name="Existing")
        del payload["document"]["panel"]
        payload["document_id"] = str(document.pk)
        payload["context_data"] = {"ata": "", "moc": ""}
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["context_data"], {"ata": "2700", "moc": "2"})

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_missing_required_context_never_consumes_a_number(self, client_class):
        client = client_class.return_value
        client.describe_format.return_value = {"fields": [
            {"key": "branch", "required": True, "default": None, "max_length": 3},
        ]}
        response = self.client.post(self.url, self.payload(), format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        self.assertEqual(allocation.current_job.status, JobStatus.FAILED)
        self.assertEqual(allocation.current_job.error_code, "NUMARATOR_CONTEXT_INVALID")
        client.generate_number.assert_not_called()

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_select_context_accepts_only_provider_option_codes(self, client_class):
        client = client_class.return_value
        client.describe_format.return_value = {"fields": [{
            "key": "branch", "type": "select", "required": True, "max_length": 3,
            "options": [{"label": "Engineering", "code": "ENG"}],
        }]}
        payload = {**self.payload(), "context_data": {"branch": "BAD"}}
        response = self.client.post(self.url, payload, format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        self.assertEqual(allocation.current_job.error_code, "NUMARATOR_CONTEXT_INVALID")
        client.generate_number.assert_not_called()

    def test_context_rejects_nested_null_and_oversized_values(self):
        for context in ({"key": {}}, {"key": None}, {"key": "x" * 8193}, []):
            with self.subTest(context_type=type(context).__name__):
                payload = self.payload()
                payload["context_data"] = context
                self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        self.assertEqual(Job.objects.count(), 0)

    @patch("compliance.numbering_executor.NumaratorClient")
    def test_invalid_format_metadata_fails_without_external_write_reconciliation(self, client_class):
        client = client_class.return_value
        client.describe_format.side_effect = NumaratorConflictError("Invalid format contract")
        response = self.client.post(self.url, self.payload(), format="json")
        execute_claimed_job(claim_next_job("numbering-worker"), resolve_job_executor)
        allocation = CoverPageNumberAllocation.objects.get(pk=response.data["id"])
        self.assertEqual(allocation.current_job.status, JobStatus.FAILED)
        self.assertEqual(allocation.current_job.error_code, "NUMARATOR_FORMAT_UNAVAILABLE")
        self.assertEqual(allocation.status, CoverPageNumberAllocation.Status.REQUESTED)
        client.generate_number.assert_not_called()
