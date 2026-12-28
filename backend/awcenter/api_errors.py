"""Shared API error contract utilities for AW Center."""

import logging

from django.http import Http404, JsonResponse
from django.views.csrf import csrf_failure as django_csrf_failure
from rest_framework import status
from rest_framework.exceptions import ParseError, UnsupportedMediaType, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler, set_rollback

from awcenter.api_failures import describe_failure
from awcenter.error_guidance import CSRF_DETAIL, guidance_for
from awcenter.logging import exception_log_context
from awcenter.request_context import get_request_id
from awcenter.validation_details import public_validation_errors, validation_detail

DEFAULT_ERROR_CODE = "ERROR"
VALIDATION_ERROR_CODE = "VALIDATION_ERROR"
logger = logging.getLogger(__name__)


class ErrorCodes:
    """Machine-readable API error codes used by new endpoints."""

    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    ERROR = DEFAULT_ERROR_CODE
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    PARSE_ERROR = "PARSE_ERROR"
    THROTTLED = "THROTTLED"
    VALIDATION_ERROR = VALIDATION_ERROR_CODE


class ApiErrorContractMiddleware:
    """Normalize manual DRF error responses to the shared API error contract."""

    def __init__(self, get_response):
        """Store the downstream Django response callable."""

        self.get_response = get_response

    def __call__(self, request):
        """Return downstream responses."""

        response = self.get_response(request)
        return response

    def process_template_response(self, request, response):
        """Normalize unrendered DRF error responses before rendering."""

        return normalize_error_response(response, getattr(request, "request_id", None))


_STATUS_CODE_MAP = {
    status.HTTP_400_BAD_REQUEST: VALIDATION_ERROR_CODE,
    status.HTTP_401_UNAUTHORIZED: ErrorCodes.AUTHENTICATION_FAILED,
    status.HTTP_403_FORBIDDEN: ErrorCodes.FORBIDDEN,
    status.HTTP_404_NOT_FOUND: ErrorCodes.NOT_FOUND,
    status.HTTP_429_TOO_MANY_REQUESTS: ErrorCodes.THROTTLED,
}

_STATUS_DETAILS = {
    400: "AW Center could not read the submitted fields in the expected format.",
    401: "Sign in to AW Center to continue.",
    403: "Your account does not have permission to perform this action.",
    404: "The selected item is unavailable or you no longer have access to it.",
    405: "This action is not available for the selected item.",
    408: "AW Center did not receive the complete request in time.",
    409: "The submitted change conflicts with the current record.",
    413: "The submitted data exceeds the server size limit.",
    415: "AW Center does not accept the submitted data format.",
    422: "AW Center could not validate the submitted values.",
    429: "Too many requests reached AW Center in a short time.",
    502: "AW Center could not obtain a usable response from a required service.",
    503: "AW Center is temporarily unable to accept requests.",
    504: "A required service did not respond within the time limit.",
}


def csrf_failure(request, reason=""):
    """Return an actionable API response for Django's pre-DRF form rejection."""

    if not request.path_info.startswith("/api/"):
        return django_csrf_failure(request, reason=reason)
    payload = build_error_payload(
        {"detail": CSRF_DETAIL}, 403, code=ErrorCodes.FORBIDDEN, request_id=getattr(request, "request_id", None),
    )
    return JsonResponse(payload, status=403)


def api_exception_handler(exception, context):
    """Convert DRF exceptions to the standard AW Center error contract."""

    response = exception_handler(exception, context)
    if response is None:
        return _unexpected_error_response(exception, context)

    if isinstance(exception, ValidationError):
        response.data = public_validation_errors(response.data)
    elif isinstance(exception, ParseError):
        is_json = str(exception.detail).startswith("JSON parse error")
        response.data = {"detail": "The submitted JSON is incomplete or incorrectly formatted." if is_json
                         else "AW Center could not read the submitted form or file data."}
    elif isinstance(exception, UnsupportedMediaType):
        response.data = {"detail": _STATUS_DETAILS[415]}
    elif isinstance(exception, Http404):
        response.data = {"detail": _STATUS_DETAILS[404]}

    request = context.get("request")
    request_id = getattr(request, "request_id", None)
    response.data = build_error_payload(
        response.data, response.status_code, exception, request_id=request_id
    )
    return response


def _unexpected_error_response(exception, context):
    set_rollback()
    request = context.get("request")
    request_id = getattr(request, "request_id", None)
    logger.error(
        "Unhandled API exception type=%s",
        exception.__class__.__name__,
        extra={
            "event": "api.unhandled_exception",
            "request": request,
            "request_id": request_id or get_request_id(),
            **exception_log_context(type(exception), exception.__traceback__),
        },
    )
    status_code, code, detail = describe_failure(exception, request)
    payload = build_error_payload({"detail": detail}, status_code, code=code, request_id=request_id)
    return Response(payload, status=status_code)


def error_response(detail, code=DEFAULT_ERROR_CODE, errors=None, response_status=400):
    """Return an error response that follows the shared API error contract."""

    payload = build_error_payload({"detail": detail}, response_status, code=code)
    if errors is not None:
        payload["errors"] = errors
    return Response(payload, status=response_status)


def build_error_payload(data, status_code, exception=None, code=None, request_id=None):
    """Build a serializable API error payload with detail, code, and optional errors."""

    errors = _extract_errors(data)
    error_code = code or _extract_code(data) or _exception_code(exception)
    normalized_code = _normalize_code(error_code, status_code)
    detail = _public_detail(data, errors, normalized_code, status_code)
    payload = {"detail": detail, "code": normalized_code}
    _add_guidance(payload, normalized_code, status_code)
    if errors is not None:
        payload["errors"] = errors
    active_request_id = request_id or get_request_id()
    if active_request_id != "-":
        payload["request_id"] = active_request_id
    return payload


def normalize_error_response(response, request_id=None):
    """Normalize manual DRF error responses when they use legacy payloads."""

    if not _is_error_response(response):
        return response
    if not _is_standard_error_payload(response.data):
        response.data = build_error_payload(
            response.data, response.status_code, request_id=request_id
        )
    else:
        response.data = _enrich_standard_payload(response.data, response.status_code, request_id)
    return response


def _enrich_standard_payload(data, status_code, request_id=None):
    payload = dict(data)
    code = _normalize_code(payload.get("code"), status_code)
    payload["detail"] = _public_detail(data, data.get("errors"), code, status_code)
    _add_guidance(payload, code, status_code)
    if request_id:
        payload.setdefault("request_id", request_id)
    return payload


def _add_guidance(payload, code, status_code):
    """Disambiguate shared codes without exposing form values or exception text."""
    detail = payload["detail"]
    payload.update(guidance_for(code, status_code, detail=detail).as_payload())
    if code in ("PERMISSION_DENIED", "FORBIDDEN") and detail == CSRF_DETAIL:
        payload["reason"] = "csrf"
    elif code == VALIDATION_ERROR_CODE and detail in ("Invalid link.", "Token is invalid or has expired."):
        payload["reason"] = "reset_link"


def _is_error_response(response):
    if not isinstance(response, Response):
        return False
    return response.status_code >= status.HTTP_400_BAD_REQUEST


def _is_standard_error_payload(data):
    if not isinstance(data, dict):
        return False
    return isinstance(data.get("detail"), str) and isinstance(data.get("code"), str)


def _public_detail(data, errors, code, status_code):
    detail = data
    if isinstance(data, dict):
        detail = data.get("detail") or data.get("message") or data.get("error")
    if isinstance(detail, str) and detail.strip():
        if code in ("PERMISSION_DENIED", "FORBIDDEN") and detail.startswith("CSRF Failed:"):
            return CSRF_DETAIL
        if code == "NOT_AUTHENTICATED" and detail == "Authentication credentials were not provided.":
            return _STATUS_DETAILS[401]
        if detail in ("Not found.",
                      "You do not have permission to perform this action."):
            return _STATUS_DETAILS.get(status_code, detail)
        return str(detail)
    if isinstance(detail, (dict, list)) or status_code in (400, 422):
        summary = validation_detail(detail or errors)
        if summary:
            return summary
    return _STATUS_DETAILS.get(status_code, f"AW Center returned status {status_code} without an explanation.")


def _extract_errors(data):
    if not isinstance(data, dict):
        return None
    if "errors" in data:
        return data["errors"]
    return _validation_errors(data)


def _validation_errors(data):
    non_error_keys = {"detail", "message", "error", "code", "retryable", "recovery_hint", "request_id"}
    if isinstance(data.get("code"), (dict, list)):
        non_error_keys.remove("code")
    errors = {key: value for key, value in data.items() if key not in non_error_keys}
    return errors or None


def _extract_code(data):
    if isinstance(data, dict) and isinstance(data.get("code"), str):
        return data["code"]
    return None


def _exception_code(exception):
    if exception is None or not hasattr(exception, "get_codes"):
        return None
    codes = exception.get_codes()
    # DRF wraps singular ValidationError messages in a list or a field map.
    # Preserve an explicit domain code without promoting "required" etc.
    if isinstance(codes, str):
        return codes
    if isinstance(codes, dict) and len(codes) == 1:
        codes = next(iter(codes.values()))
    if isinstance(codes, list) and len(codes) == 1:
        codes = codes[0]
    if isinstance(codes, str) and codes.isupper() and "_" in codes:
        return codes
    return None


def _normalize_code(code, status_code):
    if isinstance(code, str) and code:
        return code.upper()
    return _STATUS_CODE_MAP.get(status_code, DEFAULT_ERROR_CODE)
