"""Personal Teamcenter sessions and reference document lookup."""
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from requests import Session
from requests.exceptions import ReadTimeout, SSLError
from rest_framework.test import APIClient

from integrations.connections.models import PersonalIntegrationConnection
from integrations.connections.service import clear_ephemeral_connection
from .test_teamcenter_connector import reply

CONNECTION = "/api/integrations/teamcenter/connection/"
LOOKUP = "/api/integrations/teamcenter/document-issue/"
COOKIES = {"jsessionid": "synthetic-session", "xsrf_token": "synthetic%2Btoken", "_csrf": "synthetic-csrf"}


@override_settings(
    TEAMCENTER_BASE_URL="https://tc.example.test/tc",
    INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode(),
)
class PersonalTeamcenterTests(TestCase):
    def setUp(self):
        # The DRF connection throttle outlives each transactional test user.
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="reader")
        key = f"throttle_personal_integration_connect_{self.user.pk}"
        cache.delete(key)
        self.addCleanup(cache.delete, key)
        self.client.force_authenticate(self.user)
        self.post = self.enterContext(patch.object(Session, "post", autospec=True))
        self.post.return_value = reply({"serverVersion": "V2506.1"})

    def connect(self):
        response = self.client.post(CONNECTION, COOKIES, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["state"], "connected")
        return response

    def lookup(self):
        return self.client.post(LOOKUP, {"document_number": "DOC-1"}, format="json")

    def test_connection_is_scoped_and_ephemeral(self):
        self.assertEqual(self.lookup().status_code, 409)
        response = self.connect()
        record = PersonalIntegrationConnection.objects.get(owner=self.user)
        self.assertIsNotNone(record.expires_at)
        for value in COOKIES.values():
            self.assertNotIn(value, record.ciphertext + str(response.data) + str(self.client.get(CONNECTION).data))
        self.assertEqual(self.client.post("/api/integrations/teamcenter/search/", {}).status_code, 403)
        self.client.force_authenticate(get_user_model().objects.create_user(username="another"))
        self.assertEqual(self.lookup().status_code, 409)
        self.assertEqual(self.client.get(CONNECTION).data["state"], "disconnected")
        self.post.assert_called_once()
        clear_ephemeral_connection(self.user)
        record.refresh_from_db()
        self.assertEqual(record.ciphertext, "")

    def test_rejects_invalid_cookie_inputs_before_network(self):
        for data in [{}, {"jsessionid": "alone"}, {**COOKIES, "token": "extra"},
                     {**COOKIES, "xsrf_token": "%0d%0aBad"}, {**COOKIES, "jsessionid": "a;b"}]:
            self.assertEqual(self.client.post(CONNECTION, data, format="json").status_code, 400)
        self.post.assert_not_called()

    def test_session_and_csrf_are_required_for_connection_and_lookup(self):
        browser = APIClient(enforce_csrf_checks=True)
        self.assertEqual(browser.get(CONNECTION).status_code, 403)
        browser.force_login(self.user)
        self.assertEqual(browser.post(CONNECTION, COOKIES, format="json").status_code, 403)
        self.assertEqual(browser.post(LOOKUP, {"document_number": "A"}, format="json").status_code, 403)
        self.assertEqual(browser.delete(CONNECTION).status_code, 403)
        self.post.assert_not_called()

    def test_expired_cookie_cannot_be_used(self):
        self.connect()
        PersonalIntegrationConnection.objects.filter(owner=self.user).update(expires_at=timezone.now())
        self.assertEqual(self.lookup().status_code, 409)
        self.assertEqual(self.client.get(CONNECTION).data["state"], "disconnected")
        self.post.assert_called_once()

    def test_login_redirect_rejected_without_forwarding_credentials(self):
        self.post.return_value = reply({}, 302)
        response = self.client.post(CONNECTION, COOKIES, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PersonalIntegrationConnection.objects.get(owner=self.user).ciphertext, "")
        self.post.assert_called_once()

    @patch("integrations.teamcenter.transport.TeamcenterTransport.backoff")
    def test_connection_reports_tls_failure_without_storing_session(self, _backoff):
        self.post.side_effect = SSLError("private")
        response = self.client.post(CONNECTION, COOKIES, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.data["code"], "TEAMCENTER_TLS_FAILED")
        self.assertIn("secure connection", response.data["detail"])
        self.assertNotIn("private", str(response.data))
        self.assertEqual(PersonalIntegrationConnection.objects.get(owner=self.user).ciphertext, "")

    @patch("integrations.teamcenter.transport.TeamcenterTransport.backoff")
    def test_lookup_reports_causes_without_losing_the_session_or_exposing_service_data(self, _backoff):
        self.connect()
        oversized = reply({})
        oversized.headers["Content-Length"] = str(2**31)
        for result, code, detail in (
            (ReadTimeout("private"), "TEAMCENTER_TIMEOUT", "respond"),
            (reply({"private": True}, 404), "TEAMCENTER_ENDPOINT_NOT_FOUND", "endpoint"),
            (reply({"private": True}, 429), "TEAMCENTER_RATE_LIMITED", "too many requests"),
            (reply({"private": True}, 503), "TEAMCENTER_SERVICE_UNAVAILABLE", "service"),
            (reply(["private"]), "TEAMCENTER_INVALID_RESPONSE", "response"),
            (oversized, "TEAMCENTER_RESPONSE_TOO_LARGE", "size limit"),
            (reply({"partialErrors": [{"messages": ["private"]}]}), "TEAMCENTER_SERVICE_REJECTED", "part"),
        ):
            with self.subTest(code=code):
                self.post.side_effect = result if isinstance(result, Exception) else None
                self.post.return_value = result
                response = self.lookup()
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.data["code"], code)
                self.assertIn(detail, response.data["detail"].lower())
                self.assertNotIn("private", str(response.data))
                self.assertEqual(self.client.get(CONNECTION).data["state"], "connected")

    def test_invalid_session_disconnected_and_no_fallback(self):
        self.connect()
        self.post.return_value = reply({}, 401)
        self.assertEqual(self.lookup().status_code, 502)
        self.assertEqual(self.client.get(CONNECTION).data["state"], "disconnected")
        self.assertEqual(self.lookup().status_code, 409)
        self.assertEqual(self.post.call_count, 2)

    def test_document_issue_reads_only_offset_aware_release_dates_from_finder(self):
        self.connect()

        def model(value, status="Released"):
            return {"props": {
                "awp0CellProperties": {"dbValues": [r"ID\:DOC-1", r"Revision\:A"]},
                "release_status_list": {"uiValues": [status]},
                "date_released": {"dbValues": [value], "uiValues": ["localized"]},
            }}

        models = {
            "A": model("2026-12-31T23:15:00-0500"),
            "B": model("2026-12-31T23:15:00"),
            "C": model("2026-02-30T12:00:00Z"),
            "D": model("2026-12-31T23:15:00Z", "In Work"),
        }
        self.post.return_value = reply({"plain": list(models), "modelObjects": models})
        rows = self.lookup().json()["results"]
        self.assertEqual([row["released_at"] for row in rows], ["2026-12-31T23:15:00-05:00", None, None, None])
        search = self.post.call_args.kwargs["json"]["body"]["searchInput"]
        self.assertIn("date_released", search["attributesToInflate"])
        self.assertEqual(self.post.call_count, 2)

    def test_missing_finder_dates_are_read_together_by_revision_uid(self):
        self.connect()
        models = {
            uid: {"type": "ItemRevision", "props": {
                "awp0CellProperties": {"dbValues": [r"ID\:DOC-1", r"Revision\:" + uid]},
                "release_status_list": {"uiValues": ["Released"]},
            }}
            for uid in ("A", "B")
        }
        self.post.side_effect = [
            reply({"plain": list(models), "modelObjects": models}),
            reply({"modelObjects": {"B": {"props": {"date_released": {"dbValues": ["2026-01-01T00:15:00Z"]}}}}}),
        ]
        rows = self.lookup().json()["results"]
        self.assertEqual([row["released_at"] for row in rows], [None, "2026-01-01T00:15:00+00:00"])
        self.assertEqual(self.post.call_args.kwargs["json"]["body"], {
            "objects": [{"uid": uid, "type": "ItemRevision"} for uid in models],
            "attributes": ["date_released"],
        })

    def test_optional_date_error_preserves_issue_but_expired_session_is_rejected(self):
        self.connect()
        finder = {"plain": ["A"], "modelObjects": {"A": {"props": {
            "awp0CellProperties": {"dbValues": [r"ID\:DOC-1", r"Revision\:A"]},
            "release_status_list": {"uiValues": ["Released"]},
        }}}}
        self.post.side_effect = [
            reply(finder), reply({"partialErrors": ["private"]}), reply(finder), reply({}, 401),
        ]
        with self.assertLogs("integrations.teamcenter.operations", level="WARNING") as logged:
            row, = self.lookup().json()["results"]
        self.assertNotIn("private", str(logged.output))
        self.assertEqual((row["issue"], row["released_at"]), ("A", None))
        self.assertEqual(self.lookup().data["code"], "TEAMCENTER_AUTH_FAILED")

    def test_document_issue_uses_only_direct_revision_hits_in_server_order(self):
        self.connect()

        def model(rev):
            return {"props": {"awp0CellProperties": {"dbValues": [
                r"Name\:Sample", r"ID\:DOC-1", r"Revision\:" + rev, r"Other\:private",
            ]}}}

        self.post.return_value = reply({"totalFound": 8, "ServiceData": {
            "plain": ["b", "blank", "a"], "modelObjects": {
                "a": model("A"), "b": model("B"), "blank": model(""), "related": model("D"),
            },
        }})
        response = self.lookup()
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["issue"] for row in response.data["results"]], ["B", "A"])
        self.assertEqual(response.data["next_start"], 3)
        self.assertNotIn("private", str(response.data))
        search = self.post.call_args.kwargs["json"]["body"]["searchInput"]
        self.assertEqual(search["searchCriteria"]["searchString"], "DOC-1")
        self.assertEqual(search["providerName"], "Awp0FullTextSearchProvider")
        self.post.return_value = reply({"totalFound": 0})
        self.assertEqual(self.lookup().data, {"results": [], "next_start": None})
        self.assertEqual(self.client.delete(CONNECTION).status_code, 204)
        self.assertEqual(self.lookup().status_code, 409)
