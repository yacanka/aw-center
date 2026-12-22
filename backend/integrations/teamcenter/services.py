"""Teamcenter operations scoped to a verified personal connection."""

import json
from collections.abc import Callable
from typing import TypeVar

from integrations.connections import service as connections

from .client import TeamcenterClient
from .config import TeamcenterClientConfig, server_settings
from .exceptions import TeamcenterAuthenticationError, TeamcenterError

Result = TypeVar("Result")


def build_client_config(credential: str) -> TeamcenterClientConfig:
    cookies = json.loads(credential)
    return TeamcenterClientConfig(
        **server_settings(), jsessionid=cookies["jsessionid"],
        csrf_token=cookies["xsrf_token"], csrf_cookie=cookies.get("_csrf", ""),
    )


def validate_connection(credential: str) -> None:
    """Check a new session before its connection version becomes usable."""
    try:
        with TeamcenterClient(build_client_config(credential)) as client:
            client.server_version()
    except TeamcenterAuthenticationError:
        raise connections.ConnectionsError("Teamcenter rejected this session.", "TEAMCENTER_AUTH_FAILED", 400) from None
    except TeamcenterError:
        raise connections.ConnectionsError(
            "Could not verify the Teamcenter session.", "TEAMCENTER_OPERATION_FAILED", 502,
        ) from None


def execute_with_client(operation: Callable[[TeamcenterClient], Result], *, owner, expected_version=None) -> Result:
    """Resolve the caller's session at execution time and reject stale queued writes."""
    credential, version = connections.require_credential(owner, "teamcenter", with_version=True)
    if expected_version is not None and version != expected_version:
        raise connections.connection_changed()
    try:
        with TeamcenterClient(build_client_config(credential)) as client:
            return operation(client)
    except TeamcenterAuthenticationError:
        connections.invalidate_credential(owner, "teamcenter", credential, version=version)
        raise
