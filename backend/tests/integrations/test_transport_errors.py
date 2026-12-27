"""Stable public causes without provider text or guessed errors."""

from json import JSONDecodeError

from django.test import SimpleTestCase
from requests import Response, exceptions

from integrations.transport_errors import http_failure, transport_failure


class TransportFailureTests(SimpleTestCase):
    def test_recognizes_status_and_read_errors_without_exposing_provider_data(self):
        response = Response()
        response.status_code = 504
        for error, suffix in (
            (exceptions.HTTPError("private", response=response), "TIMEOUT"),
            (exceptions.ChunkedEncodingError("private"), "CONNECTION_FAILED"),
            (exceptions.ContentDecodingError("private"), "INVALID_RESPONSE"),
            (exceptions.TooManyRedirects("private"), "INVALID_RESPONSE"),
            (JSONDecodeError("private", "private", 0), "INVALID_RESPONSE"),
        ):
            with self.subTest(kind=type(error)):
                detail, code = transport_failure("Teamcenter", error)
                self.assertEqual(code, f"TEAMCENTER_{suffix}")
                self.assertIn("Teamcenter", detail)
                self.assertNotIn("private", detail)

    def test_leaves_unknown_failures_and_access_decisions_to_the_adapter(self):
        for status in (None, 401, 403, 404, 409):
            self.assertIsNone(http_failure("JIRA", status))
        self.assertIsNone(transport_failure("JIRA", RuntimeError("timeout")))
        self.assertIsNone(transport_failure("JIRA", exceptions.HTTPError("private")))
