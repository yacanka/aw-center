"""Tests for the non-secret integration capability catalog."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from unittest.mock import patch

from integrations.catalog import integration_catalog
from integrations.probe_adapters import PROBE_ADAPTERS
from tests.integrations.ai.test_ai_config import ABSENT_CONFIGURATION, CENTRAL_CONFIGURATION


class IntegrationHubTests(TestCase):
    """Verify safe integration discovery for authenticated users."""

    def setUp(self):
        """Create an authenticated API client."""

        self.client = APIClient()
        self.user = get_user_model().objects.create_user("bridge-user", password="pass")

    def test_anonymous_user_cannot_discover_integrations(self):
        """Integration metadata remains inside the authenticated application."""

        response = self.client.get("/api/integrations/")

        self.assertIn(response.status_code, {401, 403})

    @override_settings(
        JIRA_URL="https://jira.internal.example",
        TEAMCENTER_BASE_URL="https://teamcenter.internal.example",
        DOCPROOF_URL="https://docproof.internal.example",
        DOCPROOF_USERNAME="service-user",
        DOCPROOF_PASSWORD="service-password",
        NUMARATOR_BASE_URL="https://numarator.internal.example",
        NUMARATOR_CREDENTIAL_ID="numbering-service",
    )
    def test_catalog_reports_capabilities_without_secrets(self):
        """Response contains readiness but never credentials or internal URLs."""
        self.enterContext(patch("projects.configuration.numarator_project_formats",
                                return_value={"ozgur": ["COVER_PAGE"]}))

        self.client.force_authenticate(self.user)
        response = self.client.get("/api/integrations/")
        serialized = response.content.decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["integrations"]), 8)
        integrations = {item["id"]: item for item in response.json()["integrations"]}
        self.assertEqual(integrations["jira"]["route"], "/jira")
        self.assertEqual(integrations["teamcenter"]["route"], "/teamcenter")
        self.assertTrue(integrations["teamcenter"]["connection"]["can_connect"])
        for integration in ("jira", "teamcenter", "docproof", "numarator"):
            self.assertTrue(integrations[integration]["configured"], integration)
            self.assertEqual(integrations[integration]["status"], "ready", integration)
        self.assertNotIn("service-password", serialized)
        self.assertNotIn("internal.example", serialized)

    def test_catalog_contract_uses_unique_identifiers(self):
        """Frontend cards receive stable identifiers and capability lists."""

        self.client.force_authenticate(self.user)
        integrations = self.client.get("/api/integrations/").json()["integrations"]
        identifiers = [item["id"] for item in integrations]
        self.assertNotIn("ai", identifiers)
        self.assertNotIn("ai", PROBE_ADAPTERS)

        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertTrue(all(isinstance(item["capabilities"], list) for item in integrations))
        self.assertIn("ai-chat", identifiers)
        for item in integrations:
            with self.subTest(integration=item["id"]):
                self.assertGreater(len(item["details"]), len(item["description"]))
                self.assertNotIn(item["description"], item["details"])

    @override_settings(**ABSENT_CONFIGURATION)
    def test_ai_chat_catalog_discloses_only_configuration_readiness(self):
        for configured in (False, True):
            with self.subTest(configured=configured), override_settings(
                **(CENTRAL_CONFIGURATION if configured else {})
            ):
                item = next(entry for entry in integration_catalog() if entry["id"] == "ai-chat")
                self.assertEqual(item["configured"], configured)
                self.assertEqual(item["status"], "ready" if configured else "attention")
                self.assertIsNone(item["route"])
                self.assertNotIn("health", item)
                self.assertNotIn("central.example.test", str(item))
                self.assertNotIn("synthetic-central-token", str(item))

    @patch("integrations.api.claim_refresh_slot", return_value=True)
    @patch("integrations.api.probe_catalog")
    def test_live_probe_is_explicit_and_supports_refresh(
        self, probe_catalog_mock, claim_refresh_slot_mock
    ):
        """The API runs live checks only when an authenticated user requests them."""

        probe_catalog_mock.side_effect = lambda catalog, refresh: catalog
        self.client.force_authenticate(self.user)

        self.client.get("/api/integrations/")
        probe_catalog_mock.assert_not_called()

        response = self.client.get("/api/integrations/?probe=true&refresh=true")

        self.assertEqual(response.status_code, 200)
        probe_catalog_mock.assert_called_once()
        self.assertTrue(probe_catalog_mock.call_args.kwargs["refresh"])
        claim_refresh_slot_mock.assert_called_once_with(self.user.pk)
