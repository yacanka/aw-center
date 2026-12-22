"""Personal Teamcenter sessions and reference document lookup."""
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from requests import Session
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

    def test_invalid_session_disconnected_and_no_fallback(self):
        self.connect()
        self.post.return_value = reply({}, 401)
        self.assertEqual(self.lookup().status_code, 502)
        self.assertEqual(self.client.get(CONNECTION).data["state"], "disconnected")
        self.assertEqual(self.lookup().status_code, 409)
        self.assertEqual(self.post.call_count, 2)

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
