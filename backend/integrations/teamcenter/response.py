"""Bounded Teamcenter response parsing."""

import json
from typing import Any

from requests import RequestException

from .exceptions import (
    TeamcenterAuthenticationError, TeamcenterConnectionError, TeamcenterHTTPError,
    TeamcenterProtocolError, TeamcenterResponseTooLarge,
)
from .protocol import raise_for_partial_errors


def validate_response_status(response) -> None:
    """Reject HTTP failures and release the streamed connection."""
    if 200 <= response.status_code < 300:
        return
    response.close()
    # An expired Active Workspace session can redirect to interactive sign-in.
    if response.status_code in {301, 302, 303, 307, 308, 401, 403}:
        raise TeamcenterAuthenticationError("Teamcenter rejected the session.")
    raise TeamcenterHTTPError(response.status_code)


def declared_content_length(response) -> int:
    """Return a safe integer Content-Length value."""
    try:
        return int(response.headers.get("Content-Length", "0"))
    except ValueError:
        return 0


def read_bounded_content(response, limit: int) -> bytes:
    """Read streamed response content without exceeding a byte limit."""
    if declared_content_length(response) > limit:
        response.close()
        raise TeamcenterResponseTooLarge("Teamcenter response exceeded the configured size limit.")
    chunks = []
    total = 0
    try:
        for chunk in response.iter_content(chunk_size=64 * 1024):
            total += len(chunk)
            if total > limit:
                raise TeamcenterResponseTooLarge("Teamcenter response exceeded the configured size limit.")
            chunks.append(chunk)
        return b"".join(chunks)
    except RequestException as error:
        raise TeamcenterConnectionError("Teamcenter response was interrupted.") from error
    finally:
        response.close()


def parse_teamcenter_response(response, limit: int) -> dict[str, Any]:
    """Validate and parse a streamed Teamcenter JSON response."""
    validate_response_status(response)
    content = read_bounded_content(response, limit)
    try:
        parsed = json.loads(content.decode(response.encoding or "utf-8"))
    except (ValueError, LookupError, RecursionError) as error:
        raise TeamcenterProtocolError("Teamcenter returned invalid JSON.") from error
    if not isinstance(parsed, dict):
        raise TeamcenterProtocolError("Teamcenter returned a non-object JSON payload.")
    class_name = str(parsed.get("className", parsed.get(".QName", "")))
    if class_name.endswith(("InvalidUserException", "InvalidCredentialsException", "InvalidSessionException")):
        raise TeamcenterAuthenticationError("Teamcenter rejected the session.")
    if class_name.endswith("Exception") or parsed.get("exception") or parsed.get("error"):
        raise TeamcenterProtocolError("Teamcenter returned an exception.")
    raise_for_partial_errors(parsed)
    return parsed
