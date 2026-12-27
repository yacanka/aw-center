"""Contract tests for the bounded Numarator client."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests

from django.test import SimpleTestCase, override_settings

from integrations.numarator.client import (
    NumaratorClient, NumaratorConfigurationError, NumaratorConflictError, NumaratorRejectedError,
    NumaratorTemporaryError,
)


class FakeResponse:
    def __init__(self, payload, *, status_code=201, headers=None):
        self.body = json.dumps(payload).encode("utf-8")
        self.status_code = status_code
        self.headers = headers or {}
        self.closed = False

    def iter_content(self, chunk_size):
        yield self.body

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.headers = {}
        self.calls = []
        self.verify = None

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.response

    def close(self):
        pass


@override_settings(
    DEBUG=False,
    NUMARATOR_BASE_URL="https://numarator.example.test",
    NUMARATOR_API_KEY="dnk_secret",
    NUMARATOR_VERIFY_SSL=True,
    NUMARATOR_CONNECT_TIMEOUT_SECONDS=3,
    NUMARATOR_READ_TIMEOUT_SECONDS=10,
    NUMARATOR_MAX_RESPONSE_BYTES=1024,
)
class NumaratorClientTests(SimpleTestCase):
    def test_empty_user_token_never_uses_shared_credential(self):
        with self.assertRaises(NumaratorConfigurationError):
            NumaratorClient(token="")

    def test_client_sends_only_the_supplied_user_credential(self):
        session = FakeSession(FakeResponse({}))
        NumaratorClient(token="dnk_personal", session=session)
        prepared = requests.Request("GET", "https://numarator.example.test", auth=session.auth).prepare()
        self.assertEqual(prepared.headers["X-API-Key"], "dnk_personal")

    def test_custom_ca_is_not_replaced_by_process_wide_requests_bundle(self):
        with TemporaryDirectory() as directory:
            certificate = Path(directory) / "numarator.pem"
            certificate.touch()
            response = FakeResponse({"success": True, "data": {
                "code": "COVER_PAGE", "required_context": [],
            }})
            with override_settings(NUMARATOR_CERTIFICATE_FILE=certificate), patch.dict(
                os.environ, {"REQUESTS_CA_BUNDLE": "/different-service-ca.pem"},
            ), requests.Session() as session, patch.object(session, "send", return_value=response) as send:
                result = NumaratorClient(token="dnk_secret", session=session).describe_format("COVER_PAGE")
            self.assertEqual(result["fields"], [])
            self.assertEqual(send.call_args.kwargs["verify"], str(certificate))

    def test_rejections_identify_configuration_problem_without_upstream_body(self):
        for status, expected in (
            (401, "API key"), (403, "permission"), (404, "endpoint"),
        ):
            with self.subTest(status=status):
                response = FakeResponse({"detail": "private upstream data"}, status_code=status)
                with self.assertRaises(NumaratorRejectedError) as raised:
                    NumaratorClient(token="dnk_secret", session=FakeSession(response)).describe_format("COVER_PAGE")
                self.assertIn(expected, str(raised.exception))
                self.assertNotIn("private upstream data", str(raised.exception))
                self.assertTrue(response.closed)

    def test_tls_failure_explains_certificate_check_without_raw_exception(self):
        with requests.Session() as session, patch.object(
            session, "request", side_effect=requests.exceptions.SSLError("private host and path"),
        ):
            with self.assertRaises(NumaratorTemporaryError) as raised:
                NumaratorClient(token="dnk_secret", session=session).describe_format("COVER_PAGE")
        self.assertIn("TLS", str(raised.exception))
        self.assertNotIn("private host", str(raised.exception))

    def test_transport_and_overload_causes_are_preserved_without_raw_server_text(self):
        for cause, expected in (
            (requests.exceptions.ReadTimeout("private-marker"), "respond in time"),
            (requests.exceptions.ConnectionError("private-marker"), "could not connect"),
        ):
            with self.subTest(cause=type(cause)), requests.Session() as session, patch.object(
                session, "request", side_effect=cause,
            ):
                with self.assertRaises(NumaratorTemporaryError) as raised:
                    NumaratorClient(token="dnk_secret", session=session).describe_format("COVER_PAGE")
                self.assertIn(expected, str(raised.exception))
                self.assertNotIn("private-marker", str(raised.exception))
        for status, expected in ((429, "too many"), (503, "service"), (504, "timed out")):
            with self.subTest(status=status):
                response = FakeResponse({"detail": "private-marker"}, status_code=status)
                with self.assertRaises(NumaratorTemporaryError) as raised:
                    NumaratorClient(token="dnk_secret", session=FakeSession(response)).describe_format("COVER_PAGE")
                self.assertIn(expected, str(raised.exception))
                self.assertNotIn("private-marker", str(raised.exception))
                self.assertTrue(response.closed)

    def test_unreadable_response_remains_uncertain_and_is_closed(self):
        response = FakeResponse({})
        with patch.object(response, "iter_content", side_effect=requests.exceptions.ChunkedEncodingError("private-marker")):
            with self.assertRaises(NumaratorConflictError) as raised:
                NumaratorClient(token="dnk_secret", session=FakeSession(response)).describe_format("COVER_PAGE")
        self.assertIn("interrupted", str(raised.exception))
        self.assertNotIn("private-marker", str(raised.exception))
        self.assertTrue(response.closed)

    def test_generate_uses_private_endpoint_and_idempotency_header(self):
        response = FakeResponse(
            {
                "success": True,
                "data": {
                    "id": 7,
                    "document_number": "CP-0007",
                    "format_code": "COVER_PAGE",
                    "status": "active",
                },
            },
            headers={"X-Request-ID": "remote-request"},
        )
        session = FakeSession(response)
        client = NumaratorClient(token="dnk_secret", session=session)

        result = client.generate_number(
            format_code="COVER_PAGE",
            context_data={"project": "ozgur"},
            metadata={"source": "aw-center"},
            external_reference="allocation-id",
            idempotency_key="awc-cover-page:allocation-id",
        )

        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(url, "https://numarator.example.test/api/private/v1/numbers/")
        self.assertEqual(kwargs["headers"]["Idempotency-Key"], "awc-cover-page:allocation-id")
        self.assertEqual(result.number, "CP-0007")
        self.assertEqual(result.request_id, "remote-request")
        self.assertNotIn("dnk_secret", str(session.calls))
        self.assertTrue(response.closed)

    @override_settings(NUMARATOR_MAX_RESPONSE_BYTES=5)
    def test_oversized_response_is_rejected_and_closed(self):
        response = FakeResponse({"success": True, "data": {}})
        session = FakeSession(response)

        with self.assertRaises(NumaratorConflictError):
            NumaratorClient(token="dnk_secret", session=session).mark_used(1)

        self.assertTrue(response.closed)

    def test_format_contract_exposes_only_input_metadata(self):
        response = FakeResponse({"success": True, "data": {
            "code": "COVER_PAGE", "internal": "not exposed",
            "required_context": [{"key": "department", "required": False, "default": "GEN", "max_length": 10}],
        }})
        session = FakeSession(response)
        result = NumaratorClient(token="dnk_secret", session=session).describe_format("COVER_PAGE")
        self.assertEqual(result, {"code": "COVER_PAGE", "fields": [
            {"key": "department", "required": False, "default": "GEN", "max_length": 10},
        ]})
        self.assertEqual(session.calls[0][0:2], ("GET", "https://numarator.example.test/api/private/v1/formats/COVER_PAGE/"))
        self.assertIsNone(session.calls[0][2]["json"])
        self.assertTrue(response.closed)

    def test_format_contract_rejects_missing_fields_instead_of_assuming_no_input(self):
        response = FakeResponse({"success": True, "data": {"code": "COVER_PAGE"}})
        with self.assertRaises(NumaratorConflictError):
            NumaratorClient(token="dnk_secret", session=FakeSession(response)).describe_format("COVER_PAGE")
