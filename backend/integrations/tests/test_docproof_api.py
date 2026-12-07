"""Regression tests for the DocProof integration helpers."""

from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import requests
from django.test import SimpleTestCase, override_settings
from requests.exceptions import RequestException, Timeout

from integrations import docproof_views as views
from integrations.docproof import (
    SESSION_PROBE_NUMBER, base_url, configure_client, DocProofSessionRejected, search_document_issue,
    validate_connection,
)


class DocProofHelperTests(SimpleTestCase):
    """Verify DocProof parsing helpers preserve the public response behavior."""

    def test_find_latest_edms_object_id_uses_highest_pr_number(self):
        entries = [
            {"content": {"properties": {"pr_status": "DRAFT", "pr_no": 9, "id": "draft"}}},
            {"content": {"properties": {"pr_status": "EDMS", "pr_no": 1, "id": "old"}}},
            {"content": {"properties": {"pr_status": "EDMS", "pr_no": 3, "id": "new"}}},
        ]

        self.assertEqual(views.find_latest_edms_object_id(entries), "new")

    def test_find_document_issue_supports_existing_docproof_types(self):
        entries = [
            {"content": {"type": "ignored", "properties": {"issue": 1}}},
            {"content": {"type": "dprf_cdcp_document", "properties": {"issue": 7}}},
        ]

        self.assertEqual(views.find_document_issue(entries), 7)

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    def test_session_cookie_uses_only_the_configured_host_and_path(self):
        client = Mock()
        configure_client(client, "opaque.session")
        client.cookies.set.assert_called_once_with(
            "JSESSIONID", "opaque.session", domain="docproof.example.test", path="/proof", secure=True,
        )
        with self.assertRaises(DocProofSessionRejected):
            configure_client(client, "invalid; cookie=value")


class DocProofSearchTests(SimpleTestCase):
    """Verify the search flow without calling the external DocProof service."""

    @override_settings(DOCPROOF_URL="https://docproof.example.test")
    def test_search_issue_number_uses_params_and_timeout(self):
        client = self.build_client([
            {"total": 1, "entries": self.search_entries()},
            {"entries": self.document_entries(5)},
        ])

        self.assertEqual(views.search_issue_number("ABC-123", client), (5, None))
        client.get.assert_any_call(
            f"{views.base_url()}/realtime-queries/dprf_search_proof_readin",
            params={"inline": "true", "input_document_number": "ABC-123"},
            timeout=views.REQUEST_TIMEOUT_SECONDS,
            stream=True,
            verify=client.verify,
            allow_redirects=False,
        )

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("requests.Session.send")
    def test_connection_probe_uses_only_cookie_and_synthetic_document_number(self, send):
        rejected = requests.Response()
        rejected.status_code = 403
        rejected._content = b""
        rejected._content_consumed = True
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"total": 0, "entries": []}'
        response._content_consumed = True
        send.side_effect = (response, rejected)
        with patch("requests.sessions.get_netrc_auth", return_value=("ambient", "password")) as netrc:
            validate_connection("owner.session")
        netrc.assert_not_called()
        request, anonymous_request = (call.args[0] for call in send.call_args_list)
        self.assertEqual(request.headers["Cookie"], "JSESSIONID=owner.session")
        self.assertEqual(urlsplit(request.url).hostname, "docproof.example.test")
        self.assertEqual(parse_qs(urlsplit(request.url).query)["input_document_number"], [SESSION_PROBE_NUMBER])
        self.assertNotIn("owner.session", request.url)
        self.assertEqual(anonymous_request.url, request.url)
        self.assertNotIn("Cookie", anonymous_request.headers)
        self.assertNotIn("Authorization", anonymous_request.headers)

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("requests.Session.send")
    def test_connect_rejects_a_search_that_also_accepts_anonymous_requests(self, send):
        from integrations.connections.service import ConnectionsError

        response = requests.Response()
        response.status_code = 200
        response._content = b'{"total": 0, "entries": []}'
        response._content_consumed = True
        send.return_value = response
        with self.assertRaises(ConnectionsError) as error:
            validate_connection("owner.session")
        self.assertEqual(error.exception.code, "DOCPROOF_UNAVAILABLE")
        self.assertEqual(send.call_count, 2)

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("requests.Session.send")
    def test_connect_rejects_redirect_to_sign_in(self, send):
        from integrations.connections.service import ConnectionsError

        response = requests.Response()
        response.status_code = 302
        response.headers["Location"] = "https://docproof.example.test/proof/login"
        response._content = b""
        response._content_consumed = True
        send.return_value = response
        with self.assertRaises(ConnectionsError) as error:
            validate_connection("owner.session")
        self.assertEqual(error.exception.code, "INTEGRATION_CREDENTIAL_INVALID")
        send.assert_called_once()

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("integrations.connections.service.invalidate_credential")
    @patch("integrations.connections.service.require_credential", return_value=("owner.session", 1))
    @patch("requests.Session.send")
    def test_search_invalidates_only_an_owner_session_rejected_upstream(self, send, require, invalidate):
        from integrations.connections.service import ConnectionsError

        response = requests.Response()
        response.status_code = 401
        response._content = b""
        response._content_consumed = True
        send.return_value = response
        owner = object()
        with self.assertRaises(ConnectionsError) as error:
            search_document_issue("SYNTHETIC-1", owner=owner)
        self.assertEqual(error.exception.code, "INTEGRATION_CONNECTION_REQUIRED")
        require.assert_called_once_with(owner, "docproof", with_version=True)
        invalidate.assert_called_once_with(owner, "docproof", "owner.session", version=1)

    @override_settings(DEBUG=False, DOCPROOF_URL="https://user:secret@docproof.example.test")
    def test_base_url_rejects_embedded_credentials(self):
        with self.assertRaises(RequestException):
            base_url()

    @override_settings(DOCPROOF_MAX_RESPONSE_BYTES=4)
    def test_response_size_is_bounded_even_without_content_length(self):
        response = Mock()
        response.status_code = 200
        response.headers = {}
        response.iter_content.return_value = [b"12345"]

        with self.assertRaises(RequestException):
            views.search_issue_number("ABC-123", self.build_http_client(response))

    def test_search_response_uses_one_owner_scoped_lookup(self):
        owner = object()
        with patch("integrations.docproof_views.search_document_issue", return_value=(4, None)) as lookup:
            response = views.search_response("ABC-123", owner=owner)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, 4)
        lookup.assert_called_once_with("ABC-123", owner=owner)

    def test_search_response_sanitizes_upstream_failures(self):
        with patch(
            "integrations.docproof_views.search_document_issue",
            side_effect=Timeout("https://secret.internal/path"),
        ):
            response = views.search_response("ABC-123", owner=Mock())

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["code"], "DOCPROOF_UNAVAILABLE")
        self.assertNotIn("secret.internal", response.data["detail"])

    def test_search_response_keeps_missing_document_status(self):
        with patch("integrations.docproof_views.search_document_issue", return_value=(None, "missing")):
            response = views.search_response("UNKNOWN", owner=Mock())

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOCPROOF_NOT_FOUND")
        self.assertIn("UNKNOWN", response.data["detail"])

    def test_search_response_keeps_unpublished_document_message(self):
        with patch("integrations.docproof_views.search_document_issue", return_value=(None, "unpublished")):
            response = views.search_response("DRAFT", owner=Mock())

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOCPROOF_UNPUBLISHED")
        self.assertEqual(response.data["detail"], "Can not find published document in EDMS: DRAFT")

    def build_client(self, payloads):
        client = Mock()
        responses = []
        for payload in payloads:
            response = Mock()
            response.status_code = 200
            response.headers = {}
            response.iter_content.return_value = [
                __import__("json").dumps(payload).encode("utf-8")
            ]
            responses.append(response)
        client.get.side_effect = responses
        return client

    @staticmethod
    def build_http_client(response):
        client = Mock()
        client.get.return_value = response
        return client

    def search_entries(self):
        return [{"content": {"properties": {"pr_status": "EDMS", "pr_no": 1, "id": "42"}}}]

    def document_entries(self, issue):
        return [{"content": {"type": "dprf_technical_document", "properties": {"issue": issue}}}]
