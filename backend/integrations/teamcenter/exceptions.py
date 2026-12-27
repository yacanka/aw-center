"""Sanitized Teamcenter adapter exceptions."""

from dataclasses import dataclass
from typing import Any

from integrations.transport_errors import http_failure, transport_failure


class TeamcenterError(RuntimeError):
    """Base Teamcenter integration error."""


class TeamcenterConfigurationError(TeamcenterError):
    """Raised when Teamcenter configuration is invalid."""


class TeamcenterConnectionError(TeamcenterError):
    """Raised when the Teamcenter web tier cannot be reached."""


class TeamcenterAuthenticationError(TeamcenterError):
    """Raised when Teamcenter authentication fails."""


class TeamcenterProtocolError(TeamcenterError):
    """Raised when Teamcenter returns an invalid response."""


class TeamcenterHTTPError(TeamcenterProtocolError):
    """Keep the HTTP status without retaining response headers or body."""

    def __init__(self, status: int):
        self.status = status
        super().__init__("Teamcenter returned an HTTP error.")


class TeamcenterResponseTooLarge(TeamcenterProtocolError):
    """Raised before an oversized response is buffered or decoded."""


@dataclass(frozen=True, slots=True)
class PartialErrorDetail:
    """Represent one Teamcenter SOA partial error."""

    code: int | str | None
    messages: tuple[str, ...]
    raw: dict[str, Any]


class TeamcenterServiceError(TeamcenterError):
    """Raised when Teamcenter reports SOA partial errors."""

    def __init__(self, errors: list[PartialErrorDetail]) -> None:
        self.errors = errors
        super().__init__("Teamcenter reported one or more service errors.")


def public_failure(error: TeamcenterError) -> tuple[str, str]:
    """Map provider failures without disclosing raw exception or SOA error data."""
    if isinstance(error, TeamcenterConfigurationError):
        return "Teamcenter is not configured.", "TEAMCENTER_NOT_CONFIGURED"
    if isinstance(error, TeamcenterConnectionError):
        if error.__cause__:
            failure = transport_failure("Teamcenter", error.__cause__)
            if failure:
                return failure
        return "AW Center could not connect to Teamcenter.", "TEAMCENTER_CONNECTION_FAILED"
    if isinstance(error, TeamcenterResponseTooLarge):
        return "The Teamcenter response exceeded the size limit.", "TEAMCENTER_RESPONSE_TOO_LARGE"
    if isinstance(error, TeamcenterHTTPError):
        if error.status == 404:
            return "The configured Teamcenter service endpoint was not found.", "TEAMCENTER_ENDPOINT_NOT_FOUND"
        return http_failure("Teamcenter", error.status) or (
            "Teamcenter rejected the service request.", "TEAMCENTER_REQUEST_REJECTED",
        )
    if isinstance(error, TeamcenterServiceError):
        return "Teamcenter could not complete part of the request.", "TEAMCENTER_SERVICE_REJECTED"
    return "The Teamcenter response was incomplete or unreadable.", "TEAMCENTER_INVALID_RESPONSE"
