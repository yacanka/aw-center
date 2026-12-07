"""Bounded DocProof adapter and response parsing."""

import json
import re
from http.cookiejar import eff_request_host
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request

import requests
from django.conf import settings
from requests import Session
from requests.exceptions import RequestException

from awcenter.outbound_urls import normalize_outbound_base_url
from integrations.tls import NoTargetAuth, configure_session_tls

REQUEST_TIMEOUT_SECONDS = 10
VALIDATION_TIMEOUT_SECONDS = 4
SEARCH_PATH = "/realtime-queries/dprf_search_proof_readin"
SESSION_PROBE_NUMBER = "AWCENTER-SESSION-CHECK-NO-DOCUMENT"
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9._~+%:=/-]{1,512}", re.ASCII)


class DocProofSessionRejected(RequestException):
    """DocProof rejected or redirected the JSESSIONID."""

class DocProofAccessDenied(RequestException):
    """DocProof refused access to the requested resource."""


def configure_client(client: Session, credential: str | None) -> None:
    """Bind a validated cookie only to the server-selected DocProof origin."""
    origin_url = base_url()
    origin = urlsplit(origin_url)
    client.auth = NoTargetAuth()
    client.verify = tls_verification()
    configure_session_tls(client, client.verify)
    if credential is not None:
        if not isinstance(credential, str) or not SESSION_ID_PATTERN.fullmatch(credential):
            raise DocProofSessionRejected("DocProof session format is invalid.")
        client.cookies.set(
            "JSESSIONID", credential, domain=eff_request_host(Request(origin_url))[1],
            path=origin.path or "/", secure=origin.scheme == "https",
        )


def validate_connection(credential: str) -> None:
    """Verify the cookie against a protected read without a real document number."""
    from integrations.connections.service import ConnectionsError

    try:
        with requests.Session() as client:
            configure_client(client, credential)
            _search_payload(client, SESSION_PROBE_NUMBER, timeout=VALIDATION_TIMEOUT_SECONDS)
    except (DocProofSessionRejected, DocProofAccessDenied):
        raise ConnectionsError(
            "DocProof rejected the session.", "INTEGRATION_CREDENTIAL_INVALID", 400,
        ) from None
    except RequestException:
        raise ConnectionsError("DocProof could not be reached.", "DOCPROOF_UNAVAILABLE", 503) from None

    try:
        # A successful read only proves authentication if an anonymous read is refused.
        with requests.Session() as client:
            configure_client(client, None)
            _search_payload(client, SESSION_PROBE_NUMBER, timeout=VALIDATION_TIMEOUT_SECONDS)
    except (DocProofSessionRejected, DocProofAccessDenied):
        return
    except RequestException:
        raise ConnectionsError("DocProof could not be reached.", "DOCPROOF_UNAVAILABLE", 503) from None
    raise ConnectionsError(
        "DocProof did not require authentication for the connection check.", "DOCPROOF_UNAVAILABLE", 503,
    )


def get_json(client: Session, path: str, params: dict[str, Any], *, timeout=REQUEST_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Fetch one bounded JSON object with TLS verification enabled by policy."""

    response = client.get(
        f"{base_url()}{path}",
        params=params,
        timeout=timeout,
        verify=client.verify,
        stream=True,
        allow_redirects=False,
    )
    try:
        if response.status_code == 401 or 300 <= response.status_code < 400:
            raise DocProofSessionRejected("DocProof rejected the session.")
        if response.status_code == 403:
            raise DocProofAccessDenied("DocProof refused access to the request.")
        if response.status_code != 200:
            raise RequestException("DocProof rejected the request.")
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type == "text/html":
            raise DocProofSessionRejected("DocProof did not return protected data.")
        payload = json.loads(read_bounded_response(response).decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise RequestException("DocProof returned an invalid response.") from error
    finally:
        response.close()
    if not isinstance(payload, dict):
        raise RequestException("DocProof returned an invalid response.")
    return payload


def search_document_issue(document_number: str, *, owner) -> tuple[int | None, str | None]:
    """Authenticate and search inside one isolated HTTP session."""
    from integrations.connections.service import (
        ConnectionsError, invalidate_credential, require_credential,
    )

    credential, version = require_credential(owner, "docproof", with_version=True)
    try:
        with requests.Session() as client:
            configure_client(client, credential)
            return search_issue_number(document_number, client)
    except DocProofSessionRejected:
        invalidate_credential(owner, "docproof", credential, version=version)
        raise ConnectionsError("Reconnect DocProof to continue.", "INTEGRATION_CONNECTION_REQUIRED", 409) from None


def read_bounded_response(response) -> bytes:
    """Read a streamed response without trusting Content-Length."""

    maximum = max(1, int(settings.DOCPROOF_MAX_RESPONSE_BYTES))
    declared = response.headers.get("Content-Length")
    if declared:
        try:
            if int(declared) > maximum:
                raise RequestException("DocProof response exceeded the safety limit.")
        except ValueError as error:
            raise RequestException("DocProof returned an invalid response.") from error
    content = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        content.extend(chunk)
        if len(content) > maximum:
            raise RequestException("DocProof response exceeded the safety limit.")
    return bytes(content)


def base_url() -> str:
    try:
        return normalize_outbound_base_url(
            settings.DOCPROOF_URL,
            require_https=not settings.DEBUG,
        )
    except ValueError as error:
        raise RequestException("DocProof URL configuration is invalid.") from error


def tls_verification() -> bool | str:
    certificate = settings.DOCPROOF_CERTIFICATE_FILE
    if certificate is None:
        return settings.DOCPROOF_VERIFY_SSL
    if not certificate.is_absolute() or not certificate.is_file():
        raise RequestException("DocProof CA configuration is unavailable or invalid.")
    return str(certificate)


def normalize_document_number(raw_document_number: str) -> str:
    """Normalize the document number using the existing first-segment rule."""

    return raw_document_number.split("/")[0].strip()


def find_latest_edms_object_id(entries: list[dict[str, Any]]) -> str | None:
    """Return the newest EDMS proof-reading object id from search entries."""

    published = (_properties(entry) for entry in entries)
    published = [item for item in published if item.get("pr_status") == "EDMS"]
    latest = max(published, key=lambda item: _safe_number(item.get("pr_no")), default=None)
    return str(latest.get("id")) if latest and latest.get("id") is not None else None


def find_document_issue(entries: list[dict[str, Any]]) -> int:
    """Return the first supported technical document issue number."""

    supported_types = {"dprf_technical_document", "dprf_cdcp_document"}
    for entry in entries:
        content = entry.get("content", {})
        if isinstance(content, dict) and content.get("type") in supported_types:
            return _safe_number(_properties(entry).get("issue"))
    return 0


def search_issue_number(
    document_number: str,
    client: Session,
) -> tuple[int | None, str | None]:
    """Return the published DocProof issue number and optional failure reason."""

    total, entries = _search_payload(client, document_number)
    if total <= 0:
        return None, "missing"
    object_id = find_latest_edms_object_id(entries)
    if not object_id:
        return None, "unpublished"
    result = get_json(client, f"/folders/dprf_proof_reading/{object_id}/objects", {"inline": "true"})
    objects = result.get("entries", [])
    return find_document_issue(objects if isinstance(objects, list) else []), None


def _search_payload(client, document_number, *, timeout=REQUEST_TIMEOUT_SECONDS):
    result = get_json(client, SEARCH_PATH, search_params(document_number), timeout=timeout)
    entries = result.get("entries")
    total = result.get("total")
    if not isinstance(entries, list) or not re.fullmatch(r"[0-9]{1,20}", str(total)):
        raise RequestException("DocProof returned an invalid search response.")
    return int(total), entries


def search_params(document_number: str) -> dict[str, str]:
    """Return encoded DocProof search query parameters."""

    return {"inline": "true", "input_document_number": document_number}


def _properties(entry):
    content = entry.get("content", {}) if isinstance(entry, dict) else {}
    properties = content.get("properties", {}) if isinstance(content, dict) else {}
    return properties if isinstance(properties, dict) else {}


def _safe_number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
