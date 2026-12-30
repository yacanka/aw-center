"""Read a Data Center attachment only from the configured JIRA context."""

import json
import re
from urllib.parse import quote

import requests
from jira import JIRAError

from .issue_queries import bounded_limit, numeric_id

MAX_ATTACHMENT_BYTES = 16 * 1024 * 1024
MAX_METADATA_BYTES = 64 * 1024


def download_attachment(jira, attachment_id, max_bytes):
    """Ignore remote content URLs. The ID and one escaped filename form the only allowed path."""
    identifier = numeric_id(attachment_id)
    bounded_limit(max_bytes, MAX_ATTACHMENT_BYTES)
    metadata_url = jira._get_url(f"attachment/{identifier}")
    try:
        metadata = json.loads(_read_bytes(jira._session, metadata_url, MAX_METADATA_BYTES))
    except (ValueError, RecursionError) as error:
        raise JIRAError("Invalid JIRA attachment metadata.") from error
    if not isinstance(metadata, dict) or str(metadata.get("id")) != identifier:
        raise JIRAError("Invalid JIRA attachment metadata.")
    size = metadata.get("size")
    name = metadata.get("filename")
    if type(size) is not int or not 0 <= size <= max_bytes:
        raise JIRAError("Invalid JIRA attachment size.")
    if (not isinstance(name, str) or not 1 <= len(name) <= 255 or name in {".", ".."}
            or re.search(r"[/\\\x00-\x1f\x7f]|%[0-9a-fA-F]{2}", name)):
        raise JIRAError("Invalid JIRA attachment name.")
    server = jira._options["server"].rstrip("/")
    url = f"{server}/secure/attachment/{identifier}/{quote(name, safe='')}"
    content = _read_bytes(jira._session, url, size)
    if len(content) != size:
        raise JIRAError("Incomplete JIRA attachment.")
    return content


def _reject_redirect(response, **_kwargs):
    # Requests otherwise buffers a redirect body to prepare Response.next,
    # even when redirects are disabled.
    if response.is_redirect:
        response.close()
        raise JIRAError("Unexpected JIRA attachment redirect.", status_code=response.status_code)


def _read_bytes(session, url, limit):
    # jira 3.10.5 ResilientSession inspects response.content even with stream=True.
    # Use Requests on the same TLS/authenticated session without eager buffering.
    with requests.Session.request(
        session, "GET", url, timeout=session.timeout, verify=session.verify,
        headers={"Accept": "*/*", "Accept-Encoding": "identity"},
        allow_redirects=False, stream=True, hooks={"response": _reject_redirect},
    ) as response:
        if response.status_code != 200:
            raise JIRAError("JIRA attachment unavailable.", status_code=response.status_code)
        length = response.headers.get("Content-Length")
        if (length is not None and (not re.fullmatch(r"[0-9]{1,16}", length) or int(length) > limit)
                or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
            raise JIRAError("Unexpected JIRA attachment headers.")
        content = bytearray()
        for chunk in response.iter_content(64 * 1024):
            if len(content) + len(chunk) > limit:
                raise JIRAError("JIRA attachment exceeds its declared size.")
            content.extend(chunk)
        if length is not None and len(content) != int(length):
            raise JIRAError("Incomplete JIRA attachment.")
        return bytes(content)
