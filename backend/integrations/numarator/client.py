"""Bounded client for Numarator's private v1 API."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import requests
from django.conf import settings
from projects import configuration as project_configuration
from requests.exceptions import RequestException, SSLError

from integrations.tls import configure_session_tls
from integrations.transport_errors import http_failure, transport_failure

from awcenter.outbound_urls import normalize_outbound_base_url

FORMAT_CODE_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class NumaratorError(Exception):
    """Base safe integration failure."""


class NumaratorConfigurationError(NumaratorError):
    """The server-side integration configuration is incomplete or unsafe."""


class NumaratorTemporaryError(NumaratorError):
    """The request can be retried with the same idempotency contract."""


class NumaratorRejectedError(NumaratorError):
    """Numarator rejected a well-formed request."""


class NumaratorAuthenticationError(NumaratorRejectedError):
    """Numarator explicitly rejected the user's API key."""


class NumaratorConflictError(NumaratorError):
    """The remote state must be reconciled before continuing."""


@dataclass(frozen=True)
class GeneratedNumber:
    remote_id: int
    number: str
    format_code: str
    status: str
    request_id: str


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

    def describe_format(self, format_code: str) -> dict:
        """Read only the public input contract of an allowlisted format."""
        if not FORMAT_CODE_PATTERN.fullmatch(format_code):
            raise NumaratorRejectedError("Select a valid Numarator format.")
        data = _response_data(self._request(
            "GET", f"/api/private/v1/formats/{format_code}/", body=None,
        ))
        fields = data.get("required_context")
        if data.get("code") != format_code or not isinstance(fields, list):
            raise NumaratorConflictError("Numarator returned an invalid format contract.")
        normalized = []
        for field in fields:
            if not isinstance(field, dict):
                raise NumaratorConflictError("Numarator returned an invalid context field.")
            key, maximum = field.get("key"), field.get("max_length")
            default = field.get("default")
            if (
                not isinstance(key, str) or not key or len(key) > 200
                or type(maximum) is not int or not 1 <= maximum <= 8192
                or type(field.get("required")) is not bool
                or (default is not None and not isinstance(default, (str, int, float, bool)))
            ):
                raise NumaratorConflictError("Numarator returned an invalid context field.")
            normalized.append({
                "key": key, "required": field["required"],
                "default": default, "max_length": maximum,
            })
        return {"code": format_code, "fields": normalized}

    def generate_number(
        self,
        *,
        format_code: str,
        context_data: dict,
        metadata: dict,
        external_reference: str,
        idempotency_key: str,
    ) -> GeneratedNumber:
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
        data = _response_data(payload)
        try:
            remote_id = int(data["id"])
            number = str(data["document_number"])
            response_format = str(data["format_code"])
            remote_status = str(data["status"])
        except (KeyError, TypeError, ValueError) as error:
            raise NumaratorConflictError("Numarator returned an incomplete result.") from error
        if remote_id <= 0 or not number or remote_status not in {"active", "used"}:
            raise NumaratorConflictError("Numarator returned an unexpected result.")
        return GeneratedNumber(
            remote_id=remote_id,
            number=number,
            format_code=response_format,
            status=remote_status,
            request_id=str(payload.get("_request_id", ""))[:128],
        )

    def mark_used(self, remote_id: int) -> GeneratedNumber:
        payload = self._request(
            "PATCH",
            f"/api/private/v1/numbers/{int(remote_id)}/status/",
            body={"status": "used"},
        )
        data = _response_data(payload)
        try:
            return GeneratedNumber(
                remote_id=int(data["id"]),
                number=str(data["document_number"]),
                format_code=str(data["format_code"]),
                status=str(data["status"]),
                request_id=str(payload.get("_request_id", ""))[:128],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise NumaratorConflictError("Numarator returned an incomplete result.") from error

    def _request(self, method: str, path: str, *, body: dict | None, headers=None) -> dict:
        try:
            response = self.session.request(
                method,
                f"{self.base_url}{path}",
                json=body,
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
            raise NumaratorTemporaryError(
                "Numarator TLS verification failed. Check the CA bundle and certificate hostname."
            ) from error
        except RequestException as error:
            failure = transport_failure("Numarator", error)
            raise NumaratorTemporaryError(
                failure[0] if failure else "AW Center could not send the number request to Numarator."
            ) from error
        try:
            if response.status_code == 409:
                raise NumaratorConflictError("Numarator reported a state conflict.")
            if response.status_code == 429 or response.status_code >= 500:
                failure = http_failure("Numarator", response.status_code)
                raise NumaratorTemporaryError(failure[0] if failure else "Numarator could not process the number request.")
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
            payload["_request_id"] = response.headers.get("X-Request-ID", "")
            return payload
        except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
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
