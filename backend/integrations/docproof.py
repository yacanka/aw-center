"""Bounded DocProof adapter and response parsing."""

import json
import re
from dataclasses import dataclass
from http.cookiejar import eff_request_host
from time import monotonic
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlsplit
from urllib.request import Request

import requests
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.conf import settings
from requests import Session
from requests.exceptions import RequestException

from awcenter.outbound_urls import normalize_outbound_base_url
from integrations.connections.identity import DocProofUser
from integrations.tls import NoTargetAuth, configure_session_tls

REQUEST_TIMEOUT_SECONDS = 10
VALIDATION_TIMEOUT_SECONDS = 4
SEARCH_PATH = "/realtime-queries/dprf_search_proof_readin"
CURRENT_USER_PATH = "/currentuser"
MAX_PAGES = 20
MAX_ENTRIES = 5000
LOOKUP_SECONDS = 30
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9._~+%:=/-]{1,512}", re.ASCII)


class DocProofSessionRejected(RequestException):
    """DocProof rejected or redirected the JSESSIONID."""


class DocProofAccessDenied(RequestException):
    """DocProof refused access to the requested resource."""


class DocProofIncompleteResults(RequestException):
    """No authoritative answer is possible from this collection."""


class DocProofPublishedRevisionUnavailable(DocProofIncompleteResults):
    """EDMS proves publication even if the latest issue cannot be verified."""


@dataclass(frozen=True)
class PublishedRevision:
    proof_id: str
    proof_number: int
    issue: int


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


def validate_connection(credential: str) -> DocProofUser:
    """Return the member only if the same endpoint refuses anonymous access."""
    from integrations.connections.service import ConnectionsError

    try:
        user = _current_user(credential)
    except (DocProofSessionRejected, DocProofAccessDenied):
        raise ConnectionsError(
            "DocProof rejected the session.", "INTEGRATION_CREDENTIAL_INVALID", 400,
        ) from None
    except RequestException:
        raise ConnectionsError("DocProof could not be reached.", "DOCPROOF_UNAVAILABLE", 503) from None

    try:
        _current_user(None)
    except (DocProofSessionRejected, DocProofAccessDenied):
        return user
    except RequestException:
        raise ConnectionsError("DocProof could not be reached.", "DOCPROOF_UNAVAILABLE", 503) from None
    raise ConnectionsError(
        "DocProof did not require authentication for the connection check.", "DOCPROOF_UNAVAILABLE", 503,
    )


def _current_user(credential: str | None) -> DocProofUser:
    with requests.Session() as client:
        configure_client(client, credential)
        client.headers["Accept"] = "application/json"
        body = _get_body(client, CURRENT_USER_PATH, {}, timeout=VALIDATION_TIMEOUT_SECONDS)
    properties = _member_properties(body)
    email = properties.get("member_email")
    try:
        user = DocProofUser(
            login_name=properties.get("login_name"),
            name=properties.get("name"),
            member_email="" if email is None else email,
        )
    except ValueError:
        raise RequestException("Invalid DocProof member.") from None
    # The display name is the only member field sent back to the browser.
    if credential and credential in user.name:
        raise RequestException("Invalid DocProof member.")
    return user


def _member_properties(body: bytes) -> dict[str, Any]:
    if body.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
        return _xml_member_properties(body)
    payload = _json_object(body)
    member = payload.get("content", payload)
    properties = member.get("properties", member) if isinstance(member, dict) else None
    if not isinstance(properties, dict):
        raise RequestException("Invalid DocProof member.")
    return properties


def _xml_member_properties(body: bytes) -> dict:
    """Read xCP member values, never field labels from the member-type definition."""
    try:
        member = ElementTree.fromstring(body, forbid_dtd=True)
    except (ElementTree.ParseError, DefusedXmlException, ValueError, LookupError):
        raise RequestException("Invalid DocProof member XML.") from None
    if member.tag.rsplit("}", 1)[-1] not in {"member", "user", "currentuser", "xcp_member"}:
        raise RequestException("Invalid DocProof member XML.")
    properties = member.find("{*}properties")
    fields = properties if properties is not None else member
    values = {}
    for field in fields:
        tag = field.tag.rsplit("}", 1)[-1]
        key = field.get("name") if tag == "property" else tag
        if key in {"login_name", "name", "member_email"}:
            values[key] = field.get("value", field.findtext("{*}value", field.text))
    return values


def _get_body(client: Session, path: str, params: dict[str, Any], *, timeout) -> bytes:
    """Fetch a bounded response without following login redirects."""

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
        return read_bounded_response(response)
    finally:
        response.close()


def _json_object(body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(body.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise RequestException("DocProof returned an invalid response.") from None
    if not isinstance(payload, dict):
        raise RequestException("DocProof returned an invalid response.")
    return payload


def get_json(client: Session, path: str, params: dict[str, Any], *, timeout=REQUEST_TIMEOUT_SECONDS) -> dict[str, Any]:
    return _json_object(_get_body(client, path, params, timeout=timeout))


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


def _continuation(result, path, params, page):
    """Only replay a next page number against our original endpoint and filters."""
    links = result.get("links", [])
    if not isinstance(links, list) or any(not isinstance(link, dict) for link in links):
        raise DocProofIncompleteResults()
    next_links = [link.get("href") for link in links if link.get("rel") == "next"]
    if not next_links:
        return None
    if len(next_links) != 1 or not isinstance(next_links[0], str):
        raise DocProofIncompleteResults()
    original = urlsplit(base_url() + path)
    try:
        target = urlsplit(urljoin(original.geturl(), next_links[0]))
        pairs = parse_qsl(target.query, strict_parsing=True, keep_blank_values=True, max_num_fields=8)
    except ValueError:
        raise DocProofIncompleteResults() from None
    if target._replace(query="") != original or len(dict(pairs)) != len(pairs):
        raise DocProofIncompleteResults()
    query = dict(pairs)
    for key, value in params.items():
        if query.pop(key, value) != value:
            raise DocProofIncompleteResults()
    # Documentum may include the effective page size. Changing it can skip rows.
    page_size = query.pop("items-per-page", None)
    if page_size is not None and page_size != str(len(result["entries"])):
        raise DocProofIncompleteResults()
    if len(query) != 1 or not set(query) <= {"page", "page-number"} or str(page + 1) not in query.values():
        raise DocProofIncompleteResults()
    if page_size is not None:
        query["items-per-page"] = page_size
    return {**params, **query}


def _pages(client, path, params, *, deadline, require_total):
    count = 0
    total = None
    page_size = None
    query = params
    for page in range(1, MAX_PAGES + 1):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise DocProofIncompleteResults()
        result = get_json(client, path, query, timeout=min(REQUEST_TIMEOUT_SECONDS, remaining))
        batch = result.get("entries")
        if not isinstance(batch, list):
            raise DocProofIncompleteResults()
        yield batch
        count += len(batch)
        if count > MAX_ENTRIES:
            raise DocProofIncompleteResults()
        if require_total or "total" in result:
            value = str(result.get("total"))
            if not re.fullmatch(r"[0-9]{1,20}", value) or (total is not None and int(value) != total):
                raise DocProofIncompleteResults()
            total = int(value)
        query = _continuation(result, path, params, page)
        if query is None:
            if total is not None and total != count:
                raise DocProofIncompleteResults()
            return
        if not batch or (total is not None and count >= total):
            raise DocProofIncompleteResults()
        if page_size is not None and len(batch) != page_size:
            raise DocProofIncompleteResults()
        page_size = len(batch)
    raise DocProofIncompleteResults()


def search_documents(document_number: str, client: Session, *, deadline=None) -> list[dict]:
    """Search the configured xCP proof-reading query by exact input number."""
    number = normalize_document_number(document_number)
    if not number:
        raise ValueError("Document number required.")
    entries = []
    try:
        for page in _pages(
            client, SEARCH_PATH, search_params(number), require_total=True,
            deadline=monotonic() + LOOKUP_SECONDS if deadline is None else deadline,
        ):
            entries.extend(page)
        _validate_proofs(entries)
    except (DocProofSessionRejected, DocProofAccessDenied):
        raise
    except RequestException:
        if any(_properties(entry).get("pr_status") == "EDMS" for entry in entries):
            raise DocProofPublishedRevisionUnavailable() from None
        raise
    return entries


def _validate_proofs(entries):
    seen = set()
    for entry in entries:
        item = _properties(entry)
        if not isinstance(item.get("pr_status"), str) or not item["pr_status"].strip():
            raise DocProofIncompleteResults()
        if item.get("id") is not None:
            object_id = _proof_id(item)
            if object_id in seen:
                raise DocProofIncompleteResults()
            seen.add(object_id)


def _proof_id(item):
    value = str(item.get("id", ""))
    if item.get("id") is None or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        raise DocProofIncompleteResults()
    return value


def _ordered_proofs(entries, *, published_only):
    proofs = {}
    for entry in entries:
        item = _properties(entry)
        if published_only and item.get("pr_status") != "EDMS":
            continue
        value = str(item.get("pr_no", ""))
        if not re.fullmatch(r"[0-9]{1,20}", value) or int(value) in proofs:
            raise DocProofIncompleteResults()
        proofs[int(value)] = item
    return sorted(proofs.items(), reverse=True)


def find_latest_edms_object_id(entries: list[dict[str, Any]]) -> str | None:
    """Return the newest uniquely identified EDMS proof-reading folder."""
    published = _ordered_proofs(entries, published_only=True)
    return _proof_id(published[0][1]) if published else None


def get_workflow_status(document_number: str, client: Session) -> str | None:
    """Return the most recent proof's pr_status, without inferring approvers."""
    proofs = _ordered_proofs(search_documents(document_number, client), published_only=False)
    return proofs[0][1]["pr_status"] if proofs else None


def get_document_details(object_id: str, client: Session, *, deadline=None) -> list[dict]:
    """Read the inline object metadata exposed by one proof-reading folder."""
    folder = _proof_id({"id": object_id})
    pages = _pages(
        client, f"/folders/dprf_proof_reading/{folder}/objects", {"inline": "true"}, require_total=False,
        deadline=monotonic() + LOOKUP_SECONDS if deadline is None else deadline,
    )
    return [entry for page in pages for entry in page]


def find_document_issue(entries: list[dict[str, Any]]) -> int | None:
    """Accept only a single distinct issue across supported documents."""
    supported_types = ("dprf_technical_document", "dprf_cdcp_document")
    issues = set()
    for entry in entries:
        content = entry.get("content") if isinstance(entry, dict) else None
        if not isinstance(content, dict) or content.get("type") not in supported_types:
            continue
        issue = str(_properties(entry).get("issue")).strip()
        issues.add(int(issue) if re.fullmatch(r"[0-9]{1,255}", issue) else None)
    if len(issues) > 1:
        raise DocProofIncompleteResults()
    return next(iter(issues), None)


def get_revision_history(document_number: str, client: Session) -> list[PublishedRevision]:
    """List EDMS publications in proof order. Never return a truncated history."""
    deadline = monotonic() + LOOKUP_SECONDS
    entries = search_documents(document_number, client, deadline=deadline)
    published = _ordered_proofs(entries, published_only=True)
    if len(published) > MAX_PAGES:
        raise DocProofIncompleteResults()
    history = []
    for number, proof in published:
        object_id = _proof_id(proof)
        issue = find_document_issue(get_document_details(object_id, client, deadline=deadline))
        if issue is None:
            raise DocProofIncompleteResults()
        history.append(PublishedRevision(object_id, number, issue))
    return history


def search_issue_number(document_number: str, client: Session) -> tuple[int | None, str | None]:
    """Read only the newest published folder for routine checks."""
    deadline = monotonic() + LOOKUP_SECONDS
    entries = search_documents(document_number, client, deadline=deadline)
    if not entries:
        return None, "missing"
    try:
        object_id = find_latest_edms_object_id(entries)
        if not object_id:
            return None, "unpublished"
        issue = find_document_issue(get_document_details(object_id, client, deadline=deadline))
    except (DocProofSessionRejected, DocProofAccessDenied):
        raise
    except RequestException:
        raise DocProofPublishedRevisionUnavailable() from None
    if issue is None:
        raise DocProofPublishedRevisionUnavailable()
    return issue, None


def search_params(document_number: str) -> dict[str, str]:
    """Return encoded DocProof search query parameters."""

    return {"inline": "true", "input_document_number": document_number}


def _properties(entry):
    content = entry.get("content", {}) if isinstance(entry, dict) else {}
    properties = content.get("properties", {}) if isinstance(content, dict) else {}
    return properties if isinstance(properties, dict) else {}
