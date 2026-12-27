"""Public failure details must identify the action or field without copying diagnostics."""

import errno
import sqlite3
from types import SimpleNamespace

from django.core.exceptions import RequestDataTooBig
from django.db import IntegrityError, OperationalError
from django.test import SimpleTestCase
from rest_framework.exceptions import ErrorDetail, ParseError, PermissionDenied, ValidationError
from rest_framework.response import Response

from awcenter.api_errors import api_exception_handler, normalize_error_response


class FailureDetailsTests(SimpleTestCase):
    def test_nested_validation_locates_row_without_including_metadata_or_invalid_values(self):
        error = ValidationError({
            "reviewers": [{}, {"email": ["Enter a valid email address."]}],
            "status": [ErrorDetail("private-input is not a choice", code="invalid_choice")],
            "non_field_errors": ["The date range is reversed."],
        })
        response = api_exception_handler(error, {})
        data = normalize_error_response(response).data
        self.assertIn("Reviewers", data["detail"])
        self.assertIn("2", data["detail"])
        self.assertIn("Email", data["detail"])
        self.assertIn("Enter a valid email address.", data["detail"])
        self.assertIn("Status", data["detail"])
        self.assertIn("The date range is reversed.", data["detail"])
        self.assertNotIn("private-input", str(data))
        self.assertNotIn("non_field_errors", data["detail"])
        self.assertEqual(data["errors"]["reviewers"][1]["email"], ["Enter a valid email address."])
        self.assertEqual(data["code"], "VALIDATION_ERROR")

    def test_legacy_field_errors_and_list_errors_never_render_python_containers(self):
        for data in ({"document_no": ["Duplicate number."]}, [{"document_no": ["Duplicate number."]}]):
            with self.subTest(data=data):
                response = normalize_error_response(Response(data, status=400))
                self.assertIn("Document number", response.data["detail"])
                self.assertIn("Duplicate number.", response.data["detail"])
                self.assertNotIn("{", response.data["detail"])

    def test_explicit_detail_has_priority_over_auxiliary_error_metadata(self):
        data = {"detail": "The selection changed.", "code": "VERSION_CONFLICT",
                "errors": {"expected": 3, "current": 4}}
        self.assertEqual(normalize_error_response(Response(data, status=409)).data["detail"], data["detail"])

    def test_parser_and_request_verification_errors_do_not_display_technical_reasons(self):
        for error, keyword, guidance in (
            (ParseError("JSON parse error - private-input"), "JSON", "form"),
            (PermissionDenied("CSRF Failed: private-input"), "session", "cookies"),
        ):
            with self.subTest(error=type(error)):
                response = normalize_error_response(api_exception_handler(error, {}))
                self.assertIn(keyword, response.data["detail"])
                self.assertIn(guidance, response.data["recovery_hint"])
                self.assertNotIn("private-input", str(response.data))

    def test_status_only_responses_explain_what_was_rejected(self):
        for status, keyword in ((413, "size"), (415, "format"), (429, "requests"), (504, "time")):
            with self.subTest(status=status):
                response = normalize_error_response(Response(None, status=status))
                self.assertIn(keyword, response.data["detail"].lower())

    def test_infrastructure_failures_are_distinct_and_do_not_leak_diagnostics(self):
        locked = OperationalError("private-input")
        locked.__cause__ = sqlite3.OperationalError("private-input")
        locked.__cause__.sqlite_errorcode = sqlite3.SQLITE_BUSY
        request = SimpleNamespace(request_id="test-request", method="POST",
                                  resolver_match=SimpleNamespace(url_name="compliance-import-preview"))
        for error, status, code, word, hint in (
            (locked, 503, "CONTENT_STORAGE_BUSY", "busy", "seconds"),
            (OperationalError("private-input"), 500, "DATABASE_OPERATION_FAILED", "database", "administrator"),
            (IntegrityError("private-input"), 409, "DATA_CONFLICT", "conflict", "latest"),
            (OSError(errno.ENOSPC, "private-input"), 507, "SERVER_STORAGE_FULL", "space", "space"),
            (FileNotFoundError("private-input"), 500, "SERVER_FILE_MISSING", "file", "administrator"),
            (PermissionError("private-input"), 500, "SERVER_ACCESS_DENIED", "permission", "administrator"),
            (TimeoutError("private-input"), 504, "OPERATION_TIMEOUT", "time", "completed"),
            (ConnectionError("private-input"), 502, "DEPENDENCY_CONNECTION_FAILED", "connect", "service"),
            (RequestDataTooBig("private-input"), 413, "UPLOAD_TOO_LARGE", "size", "size"),
            (RuntimeError("private-input"), 500, "INTERNAL_ERROR", "preview", "completed"),
        ):
            with self.subTest(code=code), self.assertLogs("awcenter.api_errors", level="ERROR") as logs:
                response = normalize_error_response(api_exception_handler(error, {"request": request}))
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.data["code"], code)
                self.assertIn(word, response.data["detail"].lower())
                self.assertIn("preview", response.data["detail"].lower())
                self.assertIn(hint, response.data["recovery_hint"].lower())
                self.assertEqual(response.data["request_id"], "test-request")
                self.assertNotIn("private-input", str(response.data))
                self.assertNotIn("private-input", str(logs.output))
