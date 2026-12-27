from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from integrations.connections import service
from .test_teamcenter_connector import SESSION

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from requests.cookies import RequestsCookieJar
from rest_framework.test import APIClient

from awcenter.job_executors import resolve_job_executor
from jobs.models import Job, JobStatus
from tests.jobs.base import JobTestCase
from jobs.worker import claim_next_job, execute_claimed_job

from integrations.teamcenter.config import TeamcenterClientConfig
from integrations.teamcenter.exceptions import (
    TeamcenterConfigurationError,
    TeamcenterConnectionError,
    TeamcenterProtocolError,
    TeamcenterServiceError,
)
from integrations.teamcenter.protocol import make_envelope, raise_for_partial_errors
from integrations.teamcenter.response import read_bounded_content
from integrations.teamcenter.config import validate_transport_security
from integrations.teamcenter.transport import TeamcenterTransport


class TeamcenterProtocolTests(SimpleTestCase):
    """Verify Teamcenter protocol and configuration behavior."""

    def test_envelope_contains_required_header_and_body(self):
        """SOA calls include empty state and policy headers."""
        envelope = make_envelope({"uids": ["UID-1"]})

        self.assertEqual(envelope["body"], {"uids": ["UID-1"]})
        self.assertEqual(envelope["header"], {"state": {}, "policy": {}})

    def test_partial_errors_raise_service_error(self):
        """Nested ServiceData partial errors cannot pass as success."""
        payload = {"ServiceData": {"partialErrors": [{"code": 42, "messages": ["Denied"]}]}}

        with self.assertRaises(TeamcenterServiceError):
            raise_for_partial_errors(payload)

    def test_cookie_configuration_requires_credentials(self):
        """Cookie mode fails closed when credentials are absent."""
        with self.assertRaises(TeamcenterConfigurationError):
            TeamcenterClientConfig(base_url="https://teamcenter.example/tc")

    def test_cookie_configuration_accepts_server_side_session(self):
        """Cookie mode accepts an explicitly configured JSESSIONID."""
        config = TeamcenterClientConfig(
            base_url="https://teamcenter.example/tc",
            csrf_token="test-token",
            jsessionid="secret-session",
        )

        self.assertEqual(config.jsessionid, "secret-session")

    def test_configuration_rejects_unbounded_retries(self):
        """External read retries remain within a bounded operational range."""
        with self.assertRaises(TeamcenterConfigurationError):
            TeamcenterClientConfig(
                base_url="https://teamcenter.example/tc",
                jsessionid="test-session",
                csrf_token="test-token",
                max_read_retries=100,
            )

    def test_configuration_rejects_credential_and_query_bearing_urls(self):
        for url in (
            "https://user:secret@teamcenter.example/tc",
            "https://teamcenter.example/tc?redirect=https://attacker.test",
            "https:///missing-host",
        ):
            with self.subTest(url=url), self.assertRaises(TeamcenterConfigurationError):
                TeamcenterClientConfig(base_url=url, jsessionid="test-session", csrf_token="test-token")

    @override_settings(DEBUG=False)
    def test_production_rejects_insecure_transport(self):
        """Production cannot disable TLS or use a plain HTTP Teamcenter URL."""
        with self.assertRaises(TeamcenterConfigurationError):
            validate_transport_security("http://teamcenter.example/tc", False)


class TeamcenterTransportTests(SimpleTestCase):
    """Verify Teamcenter transport URL and CSRF behavior."""

    def test_service_url_uses_configured_root(self):
        """Service paths stay below the configured REST root."""
        transport = TeamcenterTransport(self.config(), self.session())

        url = transport.service_url("Core-2007-09-DataManagement/loadObjects")

        self.assertEqual(
            url,
            "https://teamcenter.example/tc/RestServices/Core-2007-09-DataManagement/loadObjects",
        )

    def test_transport_disables_redirects(self):
        session = self.session()
        response = Mock(status_code=200, headers={})
        session.get.return_value = response
        transport = TeamcenterTransport(self.config(), session)

        transport.get_bootstrap_response()

        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])

    def test_sync_csrf_copies_cookie_to_header(self):
        """The XSRF cookie is mirrored into Teamcenter's request header."""
        session = self.session()
        session.cookies.set("XSRF-TOKEN", "token-value", domain="teamcenter.example", path="/")
        transport = TeamcenterTransport(self.config(), session)

        token = transport.sync_csrf_token()

        self.assertEqual(token, "token-value")
        self.assertEqual(session.headers["X-XSRF-TOKEN"], "token-value")

    def test_response_size_guard_checks_streamed_content(self):
        """Streamed responses larger than the limit are rejected before JSON parsing."""
        transport = TeamcenterTransport(self.config(), self.session())
        response = Mock(headers={}, encoding="utf-8")
        response.iter_content.return_value = [b"x" * (transport.config.max_response_bytes + 1)]

        with self.assertRaises(TeamcenterProtocolError):
            read_bounded_content(response, transport.config.max_response_bytes)

    @staticmethod
    def config() -> TeamcenterClientConfig:
        """Return valid test configuration."""
        return TeamcenterClientConfig(
            base_url="https://teamcenter.example/tc", jsessionid="test-session", csrf_token="test-token"
        )

    @staticmethod
    def session() -> Mock:
        """Return a requests-compatible mocked session."""
        session = Mock()
        session.headers = {}
        session.cookies = RequestsCookieJar()
        return session


@override_settings(
    TEAMCENTER_BASE_URL="https://teamcenter.example/tc",
    TEAMCENTER_SERVICE_ROOT="RestServices",
    TEAMCENTER_VERIFY_SSL="true",
)
class TeamcenterApiTests(TestCase):
    """Verify authentication, validation, and API response behavior."""

    def setUp(self):
        """Create an authenticated non-administrator API client."""
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="teamcenter-user")
        self.client.force_authenticate(self.user)

    def test_status_never_returns_credentials(self):
        """Configuration status exposes readiness without secret values."""
        response = self.client.get(reverse("teamcenter_status"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["configured"])
        self.assertNotIn("username", response.data)
        self.assertNotIn("password", response.data)

    @patch("integrations.teamcenter.views.execute_with_client")
    def test_load_objects_delegates_validated_uids(self, execute_client):
        """A valid object-load request reaches the isolated client service."""
        self.user.is_staff = True
        execute_client.return_value = {"objects": []}

        response = self.client.post(
            reverse("teamcenter_load_objects"), {"uids": ["UID-1"]}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        operation = execute_client.call_args.args[0]
        fake_client = Mock()
        fake_client.load_objects.return_value = {"objects": []}
        operation(fake_client)
        fake_client.load_objects.assert_called_once_with(["UID-1"])

    def test_invalid_query_criteria_are_rejected(self):
        """Parallel query entries and values must have equal lengths."""
        self.user.is_staff = True
        payload = {"query_uid": "QUERY", "entries": ["Name"], "values": ["A", "B"]}

        response = self.client.post(reverse("teamcenter_execute_query"), payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "VALIDATION_ERROR")
        self.assertIn("one value for each Teamcenter query entry", response.data["detail"])

    def test_invalid_related_object_shows_nested_field_without_echoing_bad_choice(self):
        self.user.is_staff = True
        response = self.client.post(
            reverse("teamcenter_related"), {"object": {}, "relation": "private choice"}, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("uid", response.data["detail"].lower())
        self.assertIn("relation", response.data["detail"].lower())
        self.assertNotIn("private choice", str(response.data))

    def test_property_updates_require_administrator(self):
        """A normal authenticated user cannot mutate Teamcenter properties."""
        response = self.client.post(
            reverse("teamcenter_property_update_job"),
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="teamcenter-test-1",
        )

        self.assertEqual(response.status_code, 403)


@override_settings(
    INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode(),
    TEAMCENTER_BASE_URL="https://teamcenter.internal.example",
    TEAMCENTER_SERVICE_ROOT="RestServices",
    TEAMCENTER_VERIFY_SSL=True,
)
class TeamcenterJobTests(JobTestCase):
    """Verify durable property update creation and uncertain-write handling."""

    def setUp(self):
        super().setUp()
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.connect()

    def connect(self):
        version = service.start_validation(self.user, "teamcenter", SESSION)
        self.assertTrue(service.finish_validation(self.user, "teamcenter", version, True))

    def test_cannot_enqueue_without_a_personal_session(self):
        service.disconnect(self.user, "teamcenter")
        response = self.client.post(
            reverse("teamcenter_property_update_job"), self.update_payload(), format="json",
            HTTP_IDEMPOTENCY_KEY="no-session",
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Job.objects.exists())

    @patch("integrations.teamcenter.services.TeamcenterClient")
    def test_reconnect_fences_an_already_queued_write(self, client):
        response = self.client.post(
            reverse("teamcenter_property_update_job"), self.update_payload(), format="json",
            HTTP_IDEMPOTENCY_KEY="before-reconnect",
        )
        self.assertEqual(response.status_code, 201)
        service.disconnect(self.user, "teamcenter")
        self.connect()
        execute_claimed_job(claim_next_job("teamcenter-worker"), resolve_job_executor)
        job = Job.objects.get()
        self.assertEqual((job.status, job.error_code), (JobStatus.FAILED, "INTEGRATION_CONNECTION_CHANGED"))
        client.assert_not_called()

    @patch("integrations.teamcenter.job_executor.execute_with_client")
    def test_property_update_is_idempotent_and_runs_only_in_worker(self, execute_client):
        payload = self.update_payload()

        first = self.client.post(
            reverse("teamcenter_property_update_job"),
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="teamcenter-write-1",
        )
        replay = self.client.post(
            reverse("teamcenter_property_update_job"),
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="teamcenter-write-1",
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(Job.objects.count(), 1)
        execute_client.assert_not_called()

        execute_claimed_job(claim_next_job("teamcenter-worker"), resolve_job_executor)

        job = Job.objects.get()
        self.assertEqual(job.status, JobStatus.SUCCEEDED)
        self.assertEqual(job.result_summary["updated_objects"], 1)
        execute_client.assert_called_once()

    def test_reconciliation_proposal_requires_both_current_staff_and_job_ownership(self):
        created = self.client.post(reverse("teamcenter_property_update_job"), self.update_payload(),
                                   format="json", HTTP_IDEMPOTENCY_KEY="teamcenter-proposal")
        url = reverse("teamcenter_update_proposal", args=[created.data["id"]])
        self.assertEqual(self.client.get(url).data, self.update_payload())
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.other_user.is_staff = True
        self.other_user.save(update_fields=["is_staff"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_reconciliation_proposal_does_not_treat_tampering_as_a_missing_file(self):
        created = self.client.post(reverse("teamcenter_property_update_job"), self.update_payload(),
                                   format="json", HTTP_IDEMPOTENCY_KEY="proposal-integrity")
        job = Job.objects.get(pk=created.data["id"])
        job.input_sha256 = "0" * 64
        job.save(update_fields=["input_sha256"])
        url = reverse("teamcenter_update_proposal", args=[job.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "TEAMCENTER_PROPOSAL_UNAVAILABLE")
        self.assertIn("integrity", response.data["detail"])
        self.assertNotIn("Controlled value", str(response.data))

    @patch("integrations.teamcenter.job_executor.execute_with_client")
    def test_revocation_between_enqueue_and_claim_prevents_external_write(self, execute_client):
        response = self.client.post(
            reverse("teamcenter_property_update_job"), self.update_payload(), format="json",
            HTTP_IDEMPOTENCY_KEY="teamcenter-revoked",
        )
        self.assertEqual(response.status_code, 201)
        self.user.is_staff = False
        self.user.save(update_fields=["is_staff"])
        execute_claimed_job(claim_next_job("teamcenter-worker"), resolve_job_executor)
        job = Job.objects.get()
        self.assertEqual((job.status, job.error_code), (JobStatus.FAILED, "TEAMCENTER_WRITE_FORBIDDEN"))
        execute_client.assert_not_called()

    @patch(
        "integrations.teamcenter.job_executor.execute_with_client",
        side_effect=TeamcenterConnectionError("connection lost"),
    )
    def test_connection_loss_after_write_requires_reconciliation(self, _execute_client):
        self.client.post(
            reverse("teamcenter_property_update_job"),
            self.update_payload(),
            format="json",
            HTTP_IDEMPOTENCY_KEY="teamcenter-write-2",
        )

        execute_claimed_job(claim_next_job("teamcenter-worker"), resolve_job_executor)

        job = Job.objects.get()
        self.assertEqual(job.status, JobStatus.RECONCILIATION_REQUIRED)
        self.assertFalse(job.retryable)
        self.assertIn("connect to Teamcenter", job.message)
        self.assertIn("Check each property", job.message)
        self.assertNotIn("connection lost", job.message)

    @patch("integrations.teamcenter.job_executor.execute_with_client", side_effect=TeamcenterServiceError([]))
    def test_partial_write_requires_reconciliation(self, execute_client):
        self.client.post(reverse("teamcenter_property_update_job"), self.update_payload(),
                         format="json", HTTP_IDEMPOTENCY_KEY="teamcenter-partial")
        execute_claimed_job(claim_next_job("teamcenter-worker"), resolve_job_executor)
        job = Job.objects.get()
        self.assertEqual(job.status, JobStatus.RECONCILIATION_REQUIRED)
        self.assertFalse(job.retryable)
        self.assertIn("part of the request", job.message)
        self.assertIn("Check each property", job.message)
        execute_client.assert_called_once()

    @staticmethod
    def update_payload():
        return {
            "updates": [
                {
                    "object": {"uid": "UID-1", "type": "WorkspaceObject"},
                    "properties": {"object_name": ["Controlled value"]},
                }
            ]
        }
