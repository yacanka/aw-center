"""Contract tests for the bounded Numarator client."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import requests

from django.test import SimpleTestCase, override_settings

from integrations.numarator.client import (
    AllocationIdentity, NumaratorClient, NumaratorConfigurationError, NumaratorConflictError, NumaratorRejectedError,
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
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.headers = {}
        self.calls = []
        self.verify = None

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return next(self.responses)

    def close(self):
        pass


def number_record(**changes):
    return {
        "id": 7, "document_number": "CP-0007", "format_code": "COVER_PAGE",
        "external_reference": "allocation-id", "context_data": {"branch": "HQ", "index": 1},
        "metadata": {"source": "aw-center", "project": "example", "allocation_id": "allocation-id"},
        "status": "active", "valid": True, "used_at": None, "cancelled_at": None,
        "revision_number": 1, "is_latest": True,
        **changes,
    }


def expected_identity(**changes):
    record = number_record()
    return AllocationIdentity(**{
        "format_code": record["format_code"], "external_reference": record["external_reference"],
        "context_data": record["context_data"], "metadata": record["metadata"],
        "remote_id": record["id"], "number": record["document_number"], **changes,
    })


def result(data, **extra):
    return FakeResponse({"success": True, "data": data, **extra}, status_code=200)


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
                "data": number_record(context_data={"project": "ozgur"}, metadata={"source": "aw-center"}),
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

    def test_list_formats_uses_bounded_local_pagination_and_sanitizes_select_fields(self):
        page = {"count": 2, "total_pages": 2, "page_size": 1}
        session = FakeSession(
            result([{"code": "FIRST", "required_context": [], "private": "hidden"}],
                   pagination={**page, "current_page": 1, "next": "https://elsewhere.invalid/"}),
            result([{"code": "SECOND", "required_context": [{
                "key": "dept", "type": "select", "required": True,
                "options": [{"label": "Engineering", "code": "ENG"}],
            }]}], pagination={**page, "current_page": 2, "next": None}),
        )
        formats = NumaratorClient(token="personal", session=session).list_formats()
        self.assertEqual(formats[0], {"code": "FIRST", "fields": []})
        field = formats[1]["fields"][0]
        self.assertEqual(field["max_length"], 3)
        self.assertEqual(field["options"], [{"label": "Engineering", "code": "ENG"}])
        self.assertEqual([call[2]["params"]["page"] for call in session.calls], [1, 2])
        for method, url, kwargs in session.calls:
            self.assertEqual((method, url), ("GET", "https://numarator.example.test/api/private/v1/formats/"))
            self.assertFalse(kwargs["allow_redirects"])

    def test_preview_only_uses_the_non_persisting_format_action_even_on_failure(self):
        session = FakeSession(result({"preview": "CP-0001"}), result({"document_number": "CP-0002"}))
        client = NumaratorClient(token="personal", session=session)
        self.assertEqual(client.preview_number(format_code="CP", context_data={"branch": "HQ"}), "CP-0001")
        with self.assertRaises(NumaratorConflictError):
            client.preview_number(format_code="CP", context_data={"branch": "HQ"})
        for code in (".", "..", "../numbers", "a/b", None):
            with self.subTest(code=code), self.assertRaises(NumaratorRejectedError):
                client.preview_number(format_code=code, context_data={})
        self.assertEqual(len(session.calls), 2)
        for method, url, kwargs in session.calls:
            self.assertEqual((method, url), ("POST", "https://numarator.example.test/api/private/v1/formats/CP/preview/"))
            self.assertEqual(kwargs["json"], {"context_data": {"branch": "HQ"}})
            self.assertNotIn("Idempotency-Key", kwargs["headers"])

    def test_get_number_rejects_invalid_identifiers_and_mismatched_readback(self):
        session = FakeSession(result(number_record(id=8)), result(number_record(id=True)))
        client = NumaratorClient(token="personal", session=session)
        for remote_id in (0, -1, True, "7", None):
            with self.subTest(remote_id=remote_id), self.assertRaises(NumaratorRejectedError):
                client.get_number(remote_id)
        for remote_id in (7, 1):
            with self.subTest(remote_id=remote_id), self.assertRaises(NumaratorConflictError):
                client.get_number(remote_id)
        self.assertEqual(len(session.calls), 2)

    def test_reference_search_rejects_ambiguous_partial_and_unrelated_matches(self):
        record = number_record()
        for page in (
            result([record, record]),
            result([record], pagination={"count": 2, "total_pages": 2, "current_page": 1, "page_size": 1}),
            result([number_record(external_reference="other")]),
            result([number_record(format_code="OTHER")]),
        ):
            with self.subTest(response=page), self.assertRaises(NumaratorConflictError):
                NumaratorClient(token="personal", session=FakeSession(page)).find_by_reference(
                    format_code="COVER_PAGE", external_reference="allocation-id",
                )
        session = FakeSession(result([]))
        client = NumaratorClient(token="personal", session=session)
        self.assertIsNone(client.find_by_reference(format_code="CP", external_reference="a&status=used"))
        method, url, kwargs = session.calls[0]
        self.assertEqual((method, url), ("GET", "https://numarator.example.test/api/private/v1/numbers/"))
        self.assertEqual(kwargs["params"]["format_code"], "CP")
        self.assertEqual(kwargs["params"]["external_reference"], "a&status=used")
        self.assertEqual(kwargs["params"]["page_size"], 2)

    def test_reconcile_unknown_id_verifies_unique_reference_and_exact_detail_without_writing(self):
        record = number_record(status="used", valid=False, used_at="2026-01-01T00:00:00Z")
        session = FakeSession(result([record]), result(record))
        client = NumaratorClient(token="personal", session=session)
        found = client.reconcile_allocation(expected_identity(remote_id=None, number=""))
        self.assertEqual((found.remote_id, found.number, found.status), (7, "CP-0007", "used"))
        self.assertEqual([call[0] for call in session.calls], ["GET", "GET"])
        self.assertTrue(session.calls[1][1].endswith("/numbers/7/"))

    def test_cancel_only_changes_a_verified_active_unused_allocation(self):
        record = number_record()
        cancelled = number_record(status="cancelled", valid=False, cancelled_at="2026-01-01T00:00:00Z")
        session = FakeSession(result([record]), result(record), result(cancelled))
        client = NumaratorClient(token="personal", session=session)
        confirm_unused = Mock(return_value=True)
        confirmed = client.cancel_number(expected_identity(), confirm_unused=confirm_unused, reason="Withdrawn")
        confirm_unused.assert_called_once_with()
        self.assertEqual(confirmed.status, "cancelled")
        self.assertEqual([call[0] for call in session.calls], ["GET", "GET", "PATCH"])
        self.assertTrue(session.calls[-1][1].endswith("/numbers/7/status/"))
        self.assertEqual(session.calls[-1][2]["json"], {"status": "cancelled", "reason": "Withdrawn"})

    def test_cancellation_fails_closed_on_uncertain_ownership_revision_or_usage(self):
        for changes in (
            {"metadata": {"source": "aw-center", "project": "other", "allocation_id": "allocation-id"}},
            {"context_data": {"branch": "HQ", "index": True}}, {"external_reference": "other"},
            {"id": 9}, {"document_number": "CP-DIFFERENT"}, {"format_code": "OTHER"},
            {"revision_number": 2}, {"is_latest": False}, {"valid": False}, {"used_at": "already-used"},
            {"status": "used", "valid": False}, {"status": "cancelled", "valid": False},
            {"status": "custom_paused", "valid": False},
        ):
            with self.subTest(changes=changes):
                session = FakeSession(result([number_record()]), result(number_record(**changes)))
                client = NumaratorClient(token="personal", session=session)
                with self.assertRaises(NumaratorConflictError):
                    client.cancel_number(expected_identity(), confirm_unused=lambda: True)
                self.assertTrue(all(call[0] == "GET" for call in session.calls))
        session = FakeSession(result([number_record()]), result(number_record()))
        client = NumaratorClient(token="personal", session=session)
        with self.assertRaises(NumaratorConflictError):
            client.cancel_number(expected_identity(), confirm_unused=lambda: False)
        self.assertTrue(all(call[0] == "GET" for call in session.calls))

    def test_cancellation_rejects_missing_identity_or_false_status_confirmation(self):
        session = FakeSession(result([number_record()]), result(number_record()), result(number_record()))
        client = NumaratorClient(token="personal", session=session)
        for changes in (
            {"remote_id": None, "number": ""}, {"metadata": {}},
            {"metadata": {"source": "another-app", "project": "example", "allocation_id": "allocation-id"}},
        ):
            with self.subTest(changes=changes), self.assertRaises(NumaratorRejectedError):
                client.cancel_number(expected_identity(**changes), confirm_unused=lambda: True)
        self.assertFalse(session.calls)
        with self.assertRaises(NumaratorConflictError):
            client.cancel_number(expected_identity(), confirm_unused=lambda: True)
        self.assertEqual([call[0] for call in session.calls], ["GET", "GET", "PATCH"])

    def test_reconcile_blocks_status_drift_or_no_result_without_writing(self):
        for responses in (
            [result([])],
            [result([number_record(status="used", valid=False)]), result(number_record())],
        ):
            session = FakeSession(*responses)
            with self.subTest(responses=responses), self.assertRaises(NumaratorConflictError):
                NumaratorClient(token="personal", session=session).reconcile_allocation(expected_identity())
            self.assertTrue(all(call[0] == "GET" for call in session.calls))

    def test_generation_rejects_different_allocation_without_echoing_provider_data(self):
        session = FakeSession(result(number_record(metadata={"private": "untrusted"})))
        client = NumaratorClient(token="personal", session=session)
        expected = expected_identity()
        with self.assertRaises(NumaratorConflictError) as error:
            client.generate_number(
                format_code=expected.format_code, metadata=expected.metadata, context_data=expected.context_data,
                external_reference=expected.external_reference, idempotency_key="contract-test",
            )
        self.assertNotIn("untrusted", str(error.exception))
        self.assertEqual(len(session.calls), 1)

    def test_mark_used_requires_full_confirmation_of_the_requested_allocation(self):
        for record in (
            {"id": 7, "status": "used", "valid": False},
            number_record(status="used", valid=False, metadata={}),
            number_record(status="used", valid=False, is_latest=False),
        ):
            client = NumaratorClient(token="personal", session=FakeSession(result(record)))
            with self.subTest(record=record), self.assertRaises(NumaratorConflictError):
                client.mark_used(7, expected=expected_identity())
