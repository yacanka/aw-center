from datetime import timedelta
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from integrations.connections import service
from integrations.connections.identity import DocProofUser
from integrations.connections.models import PersonalIntegrationConnection
from integrations.connections.service import (
    ConnectionsError, credential_fingerprint, finish_validation, invalidate_credential,
    require_credential, seal_credential,
)
from integrations.credential_keys import credential_cipher
from integrations.jira.sessions import session_cipher
from orgs.models import Project, ProjectRoleAssignment
from tests.fixtures.workflow import seed_projects


BASE = "/api/integrations/"


@override_settings(
    INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii"),
    AI_API_URL="https://ai.example.test/chat",
    AI_API_MODEL_ID="assistant",
    AI_API_ALLOWED_HOSTS="ai.example.test",
    DOCPROOF_URL="https://docproof.example.test",
    NUMARATOR_BASE_URL="https://numbering.example.test",
)
class PersonalConnectionTests(TestCase):
    def setUp(self):
        # Transactional fixtures reuse user IDs, but DRF throttle windows outlive them.
        self.enterContext(override_settings(CACHES={"default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": self.id(),
        }}))
        self.enterContext(patch("projects.configuration.numarator_project_formats",
                                return_value={"test": ["COVER_PAGE"]}))
        user = get_user_model()
        self.owner = user.objects.create_user("owner", password="test")
        self.other = user.objects.create_user("other", password="test")
        self.client.force_login(self.owner)

    @patch("integrations.connections.ai_chat.validate_connection")
    @patch("integrations.connections.service.provider_configured", return_value=True)
    def test_connection_state_and_secret_are_owner_scoped(self, configured, validate):
        url = BASE + "ai-chat/connection/"
        connected = self.client.post(url, {"token": "synthetic-secret"}, content_type="application/json")
        self.assertEqual(connected.status_code, 200)
        self.assertEqual(connected.json(), {"state": "connected", "version": 1})
        validate.assert_called_once_with("synthetic-secret")
        self.assertIn("no-store", connected["Cache-Control"])
        self.assertEqual(require_credential(self.owner, "ai-chat"), "synthetic-secret")
        record = PersonalIntegrationConnection.objects.get(owner=self.owner)
        self.assertNotIn("synthetic-secret", record.ciphertext)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).json()["state"], "disconnected")
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(require_credential(self.owner, "ai-chat"), "synthetic-secret")
        self.client.force_login(self.owner)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(finish_validation(self.owner, "ai-chat", 1, True))
        record.refresh_from_db()
        self.assertEqual((record.state, record.ciphertext, record.version), ("disconnected", "", 2))
        reconnected = self.client.post(url, {"token": "synthetic-secret"}, content_type="application/json")
        self.assertEqual(reconnected.status_code, 200)
        invalidate_credential(self.owner, "ai-chat", "synthetic-secret", version=1)
        stale_disconnect = self.client.delete(url, {"connection_version": 1}, content_type="application/json")
        self.assertEqual(stale_disconnect.json()["code"], "INTEGRATION_CONNECTION_CHANGED")
        self.assertEqual(require_credential(self.owner, "ai-chat", with_version=True), ("synthetic-secret", 3))

    def test_mutations_require_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.owner)
        url = BASE + "ai-chat/connection/"
        self.assertEqual(client.post(url, {"token": "synthetic"}, format="json").status_code, 403)
        self.assertEqual(client.delete(url).status_code, 403)

    @patch("integrations.ai.client.complete_text", return_value="OK")
    def test_connect_uses_only_fixed_prompt_and_the_supplied_token(self, complete):
        response = self.client.post(BASE + "ai-chat/connection/", {"token": "owner-token"}, format="json")
        self.assertEqual(response.status_code, 200)
        complete.assert_called_once()
        messages, = complete.call_args.args
        self.assertEqual([message.content for message in messages], ["Reply with OK only."])
        self.assertEqual(complete.call_args.kwargs["configuration"].token, "owner-token")

    @patch("integrations.ai.transport.tls_post")
    def test_plain_text_connection_check_requires_the_requested_acknowledgement(self, post):
        provider = post.return_value.__enter__.return_value
        provider.status_code = 200
        provider.headers = {"Content-Type": "text/plain"}
        url = BASE + "ai-chat/connection/"
        provider.iter_content.return_value = [b"private upstream error"]
        response = self.client.post(url, {"token": "owner-token"}, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["code"], "AI_RESPONSE_INVALID")
        self.assertNotIn(b"private", response.content)
        self.assertEqual(self.client.get(url).json()["state"], "disconnected")
        provider.iter_content.return_value = [b"OK\r\n"]
        response = self.client.post(url, {"token": "owner-token"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "connected")

    @override_settings(AWCENTER_DEPLOYMENT_MODE="development")
    def test_master_key_derives_separate_provider_and_environment_ciphers(self):
        providers = ("jira", "ai-chat", "docproof", "numarator")
        ciphertexts = {provider: credential_cipher(provider).encrypt(b"fixture") for provider in providers}
        self.assertEqual(session_cipher().decrypt(ciphertexts["jira"]), b"fixture")
        for provider in providers:
            for source, ciphertext in ciphertexts.items():
                with self.subTest(provider=provider, source=source):
                    if provider == source:
                        self.assertEqual(credential_cipher(provider).decrypt(ciphertext), b"fixture")
                    else:
                        with self.assertRaises(InvalidToken):
                            credential_cipher(provider).decrypt(ciphertext)
        with override_settings(AWCENTER_DEPLOYMENT_MODE="windows-native"):
            for provider, ciphertext in ciphertexts.items():
                with self.subTest(provider=provider), self.assertRaises(InvalidToken):
                    credential_cipher(provider).decrypt(ciphertext)

    @patch("integrations.connections.ai_chat.validate_connection")
    @patch("integrations.connections.service.provider_configured", return_value=True)
    def test_legacy_ciphertext_prompts_for_reconnection(self, configured, validate):
        ciphertext = Fernet(settings.INTEGRATION_CREDENTIAL_ENCRYPTION_KEY).encrypt(b"fixture").decode("ascii")
        record = PersonalIntegrationConnection.objects.create(
            owner=self.owner, provider="ai-chat", state="connected", version=1, ciphertext=ciphertext,
        )
        url = BASE + "ai-chat/connection/"
        self.assertEqual(self.client.get(url).json()["state"], "disconnected")
        response = self.client.post(url, {"token": "reconnected"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(require_credential(self.owner, "ai-chat"), "reconnected")
        record.refresh_from_db()
        self.assertEqual(record.version, 3)

    @patch("integrations.connections.service.provider_configured", return_value=True)
    def test_loading_connection_does_not_erase_it_when_encryption_key_is_unavailable(self, configured):
        record = PersonalIntegrationConnection.objects.create(
            owner=self.owner, provider="ai-chat", state="connected", version=1,
            ciphertext=seal_credential(self.owner, "ai-chat", "synthetic-token"),
        )
        ciphertext = record.ciphertext
        for key in ("", Fernet.generate_key().decode("ascii")):
            with self.subTest(has_key=bool(key)), override_settings(INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=key):
                self.assertEqual(self.client.get(BASE + "ai-chat/connection/").status_code, 200)
                with self.assertRaises(ConnectionsError) as error:
                    require_credential(self.owner, "ai-chat")
                self.assertEqual(error.exception.code, "INTEGRATION_STORAGE_UNAVAILABLE")
                record.refresh_from_db()
                self.assertEqual(record.ciphertext, ciphertext)
        self.assertEqual(require_credential(self.owner, "ai-chat"), "synthetic-token")

    @patch("requests.Session.send")
    def test_docproof_remembers_only_the_connected_owners_member(self, send):
        seed_projects()
        ProjectRoleAssignment.objects.create(
            project=Project.objects.get(slug="hys"), user=self.owner, domain="compliance", role="editor",
        )
        url = BASE + "docproof/connection/"
        member = DocProofUser("demo-login", "Deneme Üyesi", "demo@example.test")
        upstream = Mock(status_code=200, headers={"Content-Type": "application/json"})
        upstream.iter_content.return_value = [
            '{"content":{"properties":{"name":"Deneme Üyesi","login_name":"demo-login",'
            '"member_email":"demo@example.test","user_privileges":16}}}'.encode()
        ]
        send.side_effect = [upstream, Mock(status_code=401)]
        response = self.client.post(url, {"jsessionid": "demo.session"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"state": "connected", "version": 1, "name": member.name})
        self.assertEqual(send.call_args_list[0].args[0].headers["Cookie"], "JSESSIONID=demo.session")
        self.assertEqual(service.require_docproof_user(self.owner), member)
        self.assertEqual(require_credential(self.owner, "docproof", with_version=True), ("demo.session", 1))
        record = PersonalIntegrationConnection.objects.get(owner=self.owner, provider="docproof")
        for field in ("demo.session", member.name, member.login_name, member.member_email):
            self.assertNotIn(field, record.ciphertext)
        for path in (url, BASE):
            result = self.client.get(path)
            self.assertEqual(result.status_code, 200)
            data = result.json()
            if path == BASE:
                data = next(item["connection"] for item in data["integrations"] if item["id"] == "docproof")
            self.assertEqual(data["name"], member.name)
            for private in ("demo.session", member.login_name, member.member_email):
                self.assertNotIn(private, result.content.decode())
        self.client.force_login(self.other)
        self.assertNotIn("name", self.client.get(url).json())
        self.assertEqual(send.call_count, 2)
        with self.assertRaises(ConnectionsError):
            service.require_docproof_user(self.other)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.delete(url).status_code, 204)
        record.refresh_from_db()
        self.assertEqual(record.ciphertext, "")
        self.assertNotIn("name", self.client.get(url).json())
        with self.assertRaises(ConnectionsError):
            service.require_docproof_user(self.owner)

    @patch("integrations.connections.service.can_connect", return_value=True)
    @patch("requests.Session.send")
    def test_docproof_login_page_does_not_establish_a_connection(self, send, allowed):
        send.return_value = Mock(status_code=200, headers={"Content-Type": "text/html; charset=UTF-8"})
        url = BASE + "docproof/connection/"
        response = self.client.post(url, {"jsessionid": "rejected.session"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "INTEGRATION_CREDENTIAL_INVALID")
        send.assert_called_once()
        record = PersonalIntegrationConnection.objects.get(owner=self.owner, provider="docproof")
        self.assertEqual((record.state, record.ciphertext), ("disconnected", ""))
        self.assertNotIn("name", self.client.get(url).json())

    @patch("integrations.connections.service.can_connect", return_value=True)
    @patch("integrations.docproof.validate_connection")
    def test_docproof_reconnect_replaces_member_and_stale_failure_cannot_clear_it(self, validate, allowed):
        url = BASE + "docproof/connection/"
        old = DocProofUser("previous", "Previous User", "old@example.test")
        new = DocProofUser("new", "New User", "")
        validate.side_effect = [old, new]
        for member in (old, new):
            response = self.client.post(url, {"jsessionid": "same.session"}, content_type="application/json")
            self.assertEqual(response.json()["name"], member.name)
            if member == old:
                self.assertEqual(self.client.delete(url).status_code, 204)
        invalidate_credential(self.owner, "docproof", "same.session", version=1)
        self.assertEqual(service.require_docproof_user(self.owner), new)
        invalidate_credential(self.owner, "docproof", "same.session", version=3)
        self.assertNotIn("name", self.client.get(url).json())

    def test_docproof_expired_session_is_not_exposed(self):
        record = PersonalIntegrationConnection.objects.create(
            owner=self.owner, provider="docproof", state="connected", version=1,
            ciphertext=seal_credential(
                self.owner, "docproof", "synthetic-session",
                docproof_user=DocProofUser("test", "Test Member", "test@example.test"),
            ),
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        response = self.client.get(BASE + "docproof/connection/")
        self.assertEqual(response.json()["state"], "disconnected")
        self.assertNotIn("name", response.json())
        self.assertNotIn("synthetic-session", response.content.decode())
        record.refresh_from_db()
        self.assertEqual(record.ciphertext, "")

    @patch("integrations.numarator.connection.open_allocations", return_value=2)
    def test_numarator_disconnect_requires_explicit_confirmation(self, open_allocations):
        PersonalIntegrationConnection.objects.create(
            owner=self.owner, provider="numarator", state="connected", version=7,
            ciphertext=seal_credential(self.owner, "numarator", "numbering-key"),
        )
        url = BASE + "numarator/connection/"
        warning = self.client.delete(url)
        self.assertEqual(warning.status_code, 409)
        self.assertEqual(warning.json()["open_allocations"], 2)
        open_allocations.assert_called_once_with(
            self.owner, credential_fingerprint(self.owner, "numarator", "numbering-key"),
        )
        confirmed = self.client.delete(url, {
            "confirm_open_allocations": True, "connection_version": warning.json()["connection_version"],
        }, content_type="application/json")
        self.assertEqual(confirmed.status_code, 204)
        with self.assertRaises(ConnectionsError):
            require_credential(self.owner, "numarator")
