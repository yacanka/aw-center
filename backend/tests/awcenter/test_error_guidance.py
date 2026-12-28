from django.test import SimpleTestCase
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from awcenter.api_errors import ApiErrorContractMiddleware, build_error_payload
from awcenter.error_guidance import guidance_for


class UnexpectedFailureView(APIView):
    """Raise an unexpected exception containing data that must stay private."""

    authentication_classes = []
    permission_classes = []

    def get(self, request):
        """Raise an exception outside DRF's built-in hierarchy."""

        raise RuntimeError("credential-value-must-not-leak")


class ErrorGuidanceTests(SimpleTestCase):
    """Verify safe, actionable recovery metadata for API failures."""

    def test_shared_error_codes_expose_only_safe_recovery_reasons(self):
        for code, status_code, detail, reason in (
            ("FORBIDDEN", 403, "CSRF Failed: hidden", "csrf"),
            ("FORBIDDEN", 403, "Access denied.", None),
            ("VALIDATION_ERROR", 400, "Invalid link.", "reset_link"),
            ("VALIDATION_ERROR", 400, "Invalid format.", None),
        ):
            with self.subTest(code=code, reason=reason):
                payload = build_error_payload({"detail": detail}, status_code, code=code)
                self.assertEqual(payload.get("reason"), reason)
                self.assertEqual(payload["code"], code)
                self.assertNotIn("hidden", str(payload))

    def test_guidance_never_requires_a_hidden_reference(self):
        for code, status_code in (
            ("DCC_CAPTURE_FAILED", 502), ("JOB_EXECUTION_FAILED", 400),
            ("UNKNOWN", 500), ("UNKNOWN", 400),
        ):
            with self.subTest(code=code, status=status_code):
                hint = guidance_for(code, status_code).recovery_hint
                self.assertNotIn("reference", hint.lower())
                self.assertLessEqual(len(hint), 160)

    def test_guidance_matches_the_actual_recovery_action(self):
        for code, expected in (
            ("AUTHENTICATION_FAILED", "caps lock"),
            ("NOT_AUTHENTICATED", "sign in"),
            ("INVITATION_INVALID", "new invitation"),
            ("INTEGRATION_CONNECTION_REQUIRED", "connect"),
            ("UPLOAD_SIGNATURE_MISMATCH", "extension"),
            ("PANEL_IMPORT_PREVIEW_EXPIRED", "new preview"),
            ("JIRA_CONTENT_VERSION_CONFLICT", "latest"),
            ("JIRA_PUBLICATION_RECONCILIATION_REQUIRED", "do not"),
            ("JOB_EXECUTION_FAILED", "job center"),
        ):
            with self.subTest(code=code):
                self.assertIn(expected, guidance_for(code, 400).recovery_hint.lower())

    def test_known_domain_error_has_specific_non_retryable_guidance(self):
        """Deterministic file-policy failures should not encourage blind retries."""

        payload = build_error_payload(
            {"detail": "Too large."}, 400, code="UPLOAD_TOO_LARGE"
        )

        self.assertFalse(payload["retryable"])
        self.assertIn("file size", payload["recovery_hint"])

    def test_specific_steps_preserve_the_underlying_retry_policy(self):
        for status_code, retryable in ((400, False), (503, True)):
            guidance = guidance_for("INTEGRATION_CONNECTION_REQUIRED", status_code)
            self.assertEqual(guidance.retryable, retryable)
            self.assertIn("Connect", guidance.recovery_hint)

    def test_shared_codes_keep_contextual_guidance_through_response_normalization(self):
        for code, status_code, detail, expected in (
            ("VALIDATION_ERROR", 400, "Token is invalid or has expired.", "reset link"),
            ("FORBIDDEN", 403, "CSRF Failed: test reason", "cookies"),
            ("FORBIDDEN", 403, "Access denied.", "administrator"),
        ):
            with self.subTest(code=code, detail=detail):
                payload = build_error_payload({"detail": detail}, status_code, code=code)
                self.assertIn(expected, payload["recovery_hint"])
                response = Response(payload, status=status_code)
                middleware = ApiErrorContractMiddleware(lambda request: response)
                result = middleware.process_template_response(APIRequestFactory().get("/"), response)
                self.assertEqual(result.data["recovery_hint"], payload["recovery_hint"])
                self.assertNotIn("test reason", result.data["recovery_hint"])

    def test_transient_status_has_retryable_fallback(self):
        """Unknown server failures should permit one bounded retry."""

        guidance = guidance_for("NEW_BRIDGE_FAILURE", status.HTTP_503_SERVICE_UNAVAILABLE)

        self.assertTrue(guidance.retryable)
        self.assertIn("Retry once", guidance.recovery_hint)

    def test_domain_prefix_covers_new_integration_codes(self):
        """New bridge codes inherit safe guidance before explicit cataloging."""

        guidance = guidance_for("TEAMCENTER_NEW_FAILURE", 400)

        self.assertTrue(guidance.retryable)
        self.assertNotIn("http", guidance.recovery_hint.lower())

    def test_compdoc_import_guidance_points_to_audit_evidence(self):
        """Import failures should direct users to evidence instead of blind retry."""

        guidance = guidance_for("COMPDOC_IMPORT_FAILED", 500)

        self.assertFalse(guidance.retryable)
        self.assertIn("audit", guidance.recovery_hint)

    def test_existing_standard_response_is_enriched_by_middleware(self):
        """Legacy standard payloads gain guidance without changing their detail."""

        response = Response(
            {"detail": "Wait.", "code": "THROTTLED"},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
        request = APIRequestFactory().get("/contract/")
        request.request_id = "recovery-123"
        middleware = ApiErrorContractMiddleware(lambda value: response)

        normalized = middleware.process_template_response(request, response)

        self.assertEqual(normalized.data["detail"], "Wait.")
        self.assertTrue(normalized.data["retryable"])
        self.assertEqual(normalized.data["request_id"], "recovery-123")

    def test_guidance_is_bounded_and_contains_no_secret_markers(self):
        """Public hints remain concise and never contain credential material."""

        for code in ("AUTHENTICATION_FAILED", "JIRA_FAILURE", "WORD_COMPARE_INVALID"):
            hint = guidance_for(code, 400).recovery_hint
            self.assertLessEqual(len(hint), 160)
            self.assertNotIn("password", hint.casefold())
            self.assertNotIn("token", hint.casefold())

    def test_unexpected_exception_returns_sanitized_recovery_contract(self):
        """Unhandled failures never expose exception messages to the browser."""

        request = APIRequestFactory().get("/contract/")
        request.request_id = "unexpected-123"
        with self.assertLogs("awcenter.api_errors", level="ERROR") as captured:
            response = UnexpectedFailureView.as_view()(request)

        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(response.data["code"], "INTERNAL_ERROR")
        self.assertTrue(response.data["retryable"])
        self.assertEqual(response.data["request_id"], "unexpected-123")
        self.assertNotIn("credential-value", str(response.data))
        self.assertEqual(captured.records[0].request.request_id, "unexpected-123")
        self.assertNotIn("credential-value", captured.output[0])
