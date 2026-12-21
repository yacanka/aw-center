from datetime import timedelta
from unittest.mock import patch

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from integrations.connections.models import PersonalIntegrationConnection
from integrations.connections.service import (
    ConnectionsError, credential_fingerprint, finish_validation, invalidate_credential,
    require_credential, seal_credential,
)
from integrations.credential_keys import credential_cipher
from integrations.jira.sessions import session_cipher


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

    def test_docproof_expired_session_is_not_exposed(self):
        record = PersonalIntegrationConnection.objects.create(
            owner=self.owner, provider="docproof", state="connected", version=1,
            ciphertext=seal_credential(self.owner, "docproof", "synthetic-session"),
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        response = self.client.get(BASE + "docproof/connection/")
        self.assertEqual(response.json()["state"], "disconnected")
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
