"""Bounded client for Numarator's private v1 API."""

import json
import re
from collections.abc import Callable
from pathlib import Path

import requests
from django.conf import settings
from projects import configuration as project_configuration
from requests.exceptions import RequestException, SSLError

from integrations.tls import configure_session_tls
from integrations.transport_errors import http_failure, transport_failure

from awcenter.outbound_urls import normalize_outbound_base_url

from .contracts import (
    AllocationIdentity, GeneratedNumber, NumberRecord, NumaratorConflictError, NumaratorError,
    format_contract, number_record, response_page, valid_format_code, valid_id, valid_number,
)


class NumaratorConfigurationError(NumaratorError):
    """The server-side integration configuration is incomplete or unsafe."""


class NumaratorTemporaryError(NumaratorError):
    """The request can be retried with the same idempotency contract."""


class NumaratorRejectedError(NumaratorError):
    """Numarator rejected a well-formed request."""


class NumaratorAuthenticationError(NumaratorRejectedError):
    """Numarator explicitly rejected the user's API key."""


class NumaratorNotSentError(NumaratorTemporaryError):
    """The provider could not have consumed an allocation in this attempt."""


def project_format_code(project_slug: str) -> str:
    """Return the legacy default only when a project has one allowed format."""

    codes = project_format_codes(project_slug)
    return codes[0] if len(codes) == 1 else ""


def project_format_codes(project_slug: str) -> list[str]:
    """Read the server-owned allowlist for this project."""
    return project_configuration.numarator_project_formats().get(project_slug, [])


def is_configured(project_slug: str) -> bool:
    """Report project configuration independently of a user's connection."""

    return bool(settings.NUMARATOR_BASE_URL and project_format_codes(project_slug))


def tls_verification() -> bool | str:
    """Prefer a custom CA bundle, falling back to the configured verification policy."""
    certificate = Path(settings.NUMARATOR_CERTIFICATE_FILE)
    return str(certificate) if certificate.is_file() else settings.NUMARATOR_VERIFY_SSL


class _ApiKeyAuth(requests.auth.AuthBase):
    """Set the user credential without falling back to ambient netrc authentication."""

    def __init__(self, token):
        self._token = token

    def __call__(self, request):
        request.headers["X-API-Key"] = self._token
        return request


class NumaratorClient:
    """Call the allowlisted Numarator endpoints with bounded JSON responses."""

    def __init__(self, *, token, session=None):
        if not settings.NUMARATOR_BASE_URL:
            raise NumaratorConfigurationError("Numarator is not configured.")
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,4096}", token):
            raise NumaratorConfigurationError("A valid Numarator API key is required.")
        try:
            self.base_url = normalize_outbound_base_url(
                settings.NUMARATOR_BASE_URL,
                require_https=not settings.DEBUG,
            )
        except ValueError as error:
            raise NumaratorConfigurationError("Numarator URL is invalid.") from error
        self.session = session or requests.Session()
        self.session.verify = tls_verification()
        self.session.auth = _ApiKeyAuth(token)
        configure_session_tls(self.session, self.session.verify)
        self.session.headers.update(
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        )

    def close(self):
        """Release the request-local HTTP session."""

        self.session.close()

    def list_formats(self) -> list[dict]:
        """Read active API-key contracts. Project permissions still come from the local catalog."""
        formats = {}
        total = None
        for page in range(1, 11):
            payload = self._request(
                "GET", "/api/private/v1/formats/", body=None, params={"page": page, "page_size": 100},
            )
            rows, count = response_page(payload, page, 100)
            if total is not None and count != total:
                raise NumaratorConflictError("The Numarator format list changed during lookup.")
            total = count
            for row in rows:
                contract = format_contract(row)
                if contract["code"] in formats:
                    raise NumaratorConflictError("Numarator returned a duplicate format.")
                formats[contract["code"]] = contract
            if len(formats) == total:
                return list(formats.values())
        raise NumaratorConflictError("Numarator format discovery exceeded the page limit.")

    def describe_format(self, format_code: str) -> dict:
        """Read only the public input contract of an allowlisted format."""
        if not valid_format_code(format_code):
            raise NumaratorRejectedError("Select a valid Numarator format.")
        data = _response_data(self._request(
            "GET", f"/api/private/v1/formats/{format_code}/", body=None,
        ))
        if data.get("code") != format_code:
            raise NumaratorConflictError("Numarator returned an invalid format contract.")
        return format_contract(data)

    def preview_number(self, *, format_code: str, context_data: dict) -> str:
        """Render a sample using only the non-persistent formats:read action."""
        if not valid_format_code(format_code) or not isinstance(context_data, dict):
            raise NumaratorRejectedError("Select a valid Numarator format and context.")
        data = _response_data(self._request(
            "POST", f"/api/private/v1/formats/{format_code}/preview/", body={"context_data": context_data},
        ))
        if not valid_number(data.get("preview")):
            raise NumaratorConflictError("Numarator returned an invalid preview.")
        return data["preview"]

    def generate_number(
        self,
        *,
        format_code: str,
        context_data: dict,
        metadata: dict,
        external_reference: str,
        idempotency_key: str,
    ) -> GeneratedNumber:
        expected = AllocationIdentity(
            format_code=format_code, context_data=context_data,
            metadata=metadata, external_reference=external_reference,
        )
        payload = self._request(
            "POST",
            "/api/private/v1/numbers/",
            body={
                "format_code": format_code,
                "context_data": context_data,
                "metadata": metadata,
                "external_reference": external_reference,
            },
            headers={"Idempotency-Key": idempotency_key},
        )
        generated = number_record(_response_data(payload), payload["_request_id"])
        generated.verify(expected)
        if generated.status not in {"active", "used"}:
            raise NumaratorConflictError("Numarator returned an unexpected result.")
        return generated

    def get_number(self, remote_id: int) -> NumberRecord:
        """Read one exact revision by its provider ID."""
        if not valid_id(remote_id):
            raise NumaratorRejectedError("A valid Numarator record ID is required.")
        payload = self._request("GET", f"/api/private/v1/numbers/{remote_id}/", body=None)
        record = number_record(_response_data(payload), payload["_request_id"])
        if record.remote_id != remote_id:
            raise NumaratorConflictError("Numarator returned a different record.")
        return record

    def find_by_reference(self, *, format_code: str, external_reference: str) -> NumberRecord | None:
        """Find a unique exact match. The provider does not enforce reference uniqueness."""
        if (
            not valid_format_code(format_code) or not valid_number(external_reference)
            or external_reference != external_reference.strip()
        ):
            raise NumaratorRejectedError("A valid Numarator format and reference are required.")
        payload = self._request(
            "GET", "/api/private/v1/numbers/", body=None,
            params={"format_code": format_code, "external_reference": external_reference, "page_size": 2},
        )
        rows, count = response_page(payload, 1, 2)
        if count > 1:
            raise NumaratorConflictError("Numarator returned multiple matching allocations.")
        if not rows:
            return None
        record = number_record(rows[0], payload["_request_id"])
        if record.format_code != format_code or record.external_reference != external_reference:
            raise NumaratorConflictError("Numarator returned a different reference.")
        return record

    def reconcile_allocation(self, expected: AllocationIdentity) -> NumberRecord:
        """Verify the frozen request against one unambiguous remote record without writing."""
        match = self.find_by_reference(
            format_code=expected.format_code, external_reference=expected.external_reference,
        )
        if match is None:
            raise NumaratorConflictError("No matching Numarator allocation was found.")
        match.verify(expected)
        current = self.get_number(match.remote_id)
        current.verify(expected)
        if current.number != match.number or current.status != match.status:
            raise NumaratorConflictError("The Numarator allocation changed during verification.")
        return current

    def cancel_number(
        self,
        expected: AllocationIdentity,
        *,
        confirm_unused: Callable[[], bool],
        reason: str = "",
    ) -> NumberRecord:
        """Require a worker-side authorization and local non-use check immediately before PATCH."""
        if (
            not expected.is_owned_allocation()
            or not isinstance(reason, str) or len(reason) > 500
            or not callable(confirm_unused)
        ):
            raise NumaratorRejectedError("Cancellation requires a known Numarator allocation.")
        current = self.reconcile_allocation(expected)
        if current.status != "active" or confirm_unused() is not True:
            raise NumaratorConflictError("Only an active, unused allocation can be cancelled.")
        cancelled = self._set_status(current.remote_id, "cancelled", reason)
        cancelled.verify(expected)
        return cancelled

    def mark_used(self, remote_id: int, *, expected: AllocationIdentity | None = None) -> GeneratedNumber:
        """Confirm the exact bound number when the caller supplies a saved allocation."""
        if expected is not None and (not expected.is_owned_allocation() or expected.remote_id != remote_id):
            raise NumaratorRejectedError("Usage confirmation requires a known Numarator allocation.")
        used = self._set_status(remote_id, "used")
        if expected is not None:
            used.verify(expected)
        return used

    def _set_status(self, remote_id: int, status: str, reason: str = "") -> NumberRecord:
        if not valid_id(remote_id):
            raise NumaratorRejectedError("A valid Numarator record ID is required.")
        payload = self._request(
            "PATCH", f"/api/private/v1/numbers/{remote_id}/status/",
            body={"status": status, **({"reason": reason} if reason else {})},
        )
        confirmed = number_record(_response_data(payload), payload["_request_id"])
        if confirmed.remote_id != remote_id or confirmed.status != status:
            raise NumaratorConflictError("Numarator did not confirm the expected status.")
        return confirmed

    def _request(self, method: str, path: str, *, body: dict | None, headers=None, params=None) -> dict:
        try:
            response = self.session.request(
                method,
                f"{self.base_url}{path}",
                json=body,
                params=params,
                headers=headers or {},
                timeout=(
                    settings.NUMARATOR_CONNECT_TIMEOUT_SECONDS,
                    settings.NUMARATOR_READ_TIMEOUT_SECONDS,
                ),
                stream=True,
                allow_redirects=False,
                # Keep the integration CA authoritative, as in the live probe.
                # A session-only value can be replaced by REQUESTS_CA_BUNDLE.
                verify=self.session.verify,
            )
        except SSLError as error:
            raise NumaratorNotSentError(
                "Numarator TLS verification failed. Check the CA bundle and certificate hostname."
            ) from error
        except RequestException as error:
            failure = transport_failure("Numarator", error)
            error_type = NumaratorNotSentError if isinstance(error, requests.ConnectTimeout) else NumaratorTemporaryError
            raise error_type(
                failure[0] if failure else "AW Center could not send the number request to Numarator."
            ) from error
        try:
            if response.status_code == 409:
                raise NumaratorConflictError("Numarator reported a state conflict.")
            if response.status_code in {408, 429} or response.status_code >= 500:
                failure = http_failure("Numarator", response.status_code)
                error_type = NumaratorNotSentError if response.status_code == 429 else NumaratorTemporaryError
                raise error_type(failure[0] if failure else "Numarator could not process the number request.")
            if response.status_code == 401:
                raise NumaratorAuthenticationError("Numarator rejected your API key. Connect again.")
            if response.status_code < 200 or response.status_code >= 300:
                message = {
                    400: "Numarator rejected the supplied number format or field values.",
                    403: "Numarator denied permission (HTTP 403). Check API key scopes and format access.",
                    404: "Numarator format or endpoint was not found (HTTP 404). Check the base URL, format code and API key access.",
                    422: "Numarator could not validate the fields required by this number format.",
                }.get(response.status_code, f"Numarator rejected the number request (HTTP {response.status_code}).")
                raise NumaratorRejectedError(message)
            payload = json.loads(_read_bounded(response).decode("utf-8"))
            if not isinstance(payload, dict) or payload.get("success") is not True:
                raise NumaratorConflictError("Numarator returned an invalid result.")
            request_id = response.headers.get("X-Request-ID", "")
            payload["_request_id"] = request_id if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", request_id) else ""
            return payload
        except (ValueError, RecursionError) as error:
            raise NumaratorConflictError("The Numarator response could not be decoded.") from error
        except RequestException as error:
            # A partial response cannot tell us whether a number was already issued.
            raise NumaratorConflictError("The Numarator response was interrupted before the result could be verified.") from error
        finally:
            response.close()


def _response_data(payload: dict) -> dict:
    data = payload.get("data")
    if not isinstance(data, dict):
        raise NumaratorConflictError("Numarator returned an invalid result.")
    return data


def _read_bounded(response) -> bytes:
    maximum = max(1, int(settings.NUMARATOR_MAX_RESPONSE_BYTES))
    declared = response.headers.get("Content-Length")
    if declared:
        try:
            if int(declared) > maximum:
                raise NumaratorConflictError("Numarator response exceeded the safety limit.")
        except ValueError as error:
            raise NumaratorConflictError("Numarator returned an invalid result.") from error
    content = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        content.extend(chunk)
        if len(content) > maximum:
            raise NumaratorConflictError("Numarator response exceeded the safety limit.")
    return bytes(content)
