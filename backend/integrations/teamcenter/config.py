"""Validated Teamcenter adapter configuration."""

import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings

from awcenter.outbound_urls import normalize_outbound_base_url

from .exceptions import TeamcenterConfigurationError


@dataclass(frozen=True, slots=True)
class EndpointCatalog:
    """Define the supported Teamcenter SOA contracts."""

    session_info: str = "Core-2007-01-Session/getTCSessionInfo"
    search: str = "Internal-AWS2-2025-06-Finder/performSearchViewModel6"
    find_saved_queries: str = "Query-2006-03-SavedQuery/getSavedQueries"
    execute_saved_queries: str = "Query-2008-06-SavedQuery/executeSavedQueries"
    load_objects: str = "Core-2007-09-DataManagement/loadObjects"
    get_item: str = "Core-2007-01-DataManagement/getItemFromId"
    where_used: str = "Core-2007-01-DataManagement/whereUsed"
    get_properties: str = "Core-2006-03-DataManagement/getProperties"
    file_read_tickets: str = "Core-2006-03-FileManagement/getFileReadTickets"
    set_properties: str = "Core-2010-09-DataManagement/setProperties"

    def contains(self, service: str) -> bool:
        return any(getattr(self, entry.name) == service for entry in fields(self))


@dataclass(slots=True)
class TeamcenterServerConfig:
    """Hold validated Teamcenter connection configuration."""

    base_url: str
    service_root: str = "RestServices"
    verify_ssl: bool | str = True
    connect_timeout_seconds: float = 10.0
    read_timeout_seconds: float = 60.0
    max_read_retries: int = 2
    max_response_bytes: int = 10 * 1024 * 1024
    retry_backoff_seconds: float = 0.5
    csrf_cookie_name: str = "XSRF-TOKEN"
    csrf_header_name: str = "X-XSRF-TOKEN"
    endpoints: EndpointCatalog = field(default_factory=EndpointCatalog)

    def __post_init__(self) -> None:
        try:
            self.base_url = normalize_outbound_base_url(self.base_url)
        except ValueError as error:
            raise TeamcenterConfigurationError(
                "TEAMCENTER_BASE_URL must be a valid HTTP(S) origin without credentials or query data."
            ) from error
        self.service_root = self.service_root.strip("/")
        self.validate()

    @property
    def timeout(self) -> tuple[float, float]:
        """Return requests-compatible connect and read timeouts."""
        return self.connect_timeout_seconds, self.read_timeout_seconds

    def validate(self) -> None:
        """Validate required configuration without exposing secrets."""
        if not all(re.fullmatch(r"[\w-][\w.-]*", part) for part in self.service_root.split("/")):
            raise TeamcenterConfigurationError("Invalid TEAMCENTER_SERVICE_ROOT.")
        if isinstance(self.verify_ssl, str) and not Path(self.verify_ssl).is_file():
            raise TeamcenterConfigurationError("The Teamcenter CA bundle does not exist.")
        if not 0 < self.connect_timeout_seconds <= 60 or not 0 < self.read_timeout_seconds <= 300:
            raise TeamcenterConfigurationError("Teamcenter timeouts are outside allowed bounds.")
        if not 0 <= self.max_read_retries <= 5:
            raise TeamcenterConfigurationError("Teamcenter read retries must be between 0 and 5.")
        if not 1024 <= self.max_response_bytes <= 100 * 1024 * 1024:
            raise TeamcenterConfigurationError("Teamcenter response limit is outside allowed bounds.")


@dataclass(slots=True)
class TeamcenterClientConfig(TeamcenterServerConfig):
    """An isolated, caller-owned cookie session."""

    jsessionid: str = field(default="", repr=False)
    csrf_token: str = field(default="", repr=False)
    csrf_cookie: str = field(default="", repr=False)

    def validate(self) -> None:
        TeamcenterServerConfig.validate(self)
        if not self.jsessionid or not self.csrf_token:
            raise TeamcenterConfigurationError("A personal Teamcenter session is required.")


def parse_tls_verification(raw_value: bool | str) -> bool | str:
    """Parse a boolean or CA-bundle Teamcenter TLS setting."""
    if isinstance(raw_value, bool):
        return raw_value
    normalized = str(raw_value).strip()
    if normalized.lower() in {"true", "1", "yes", "on"}:
        return True
    if normalized.lower() in {"false", "0", "no", "off"}:
        return False
    return str(Path(normalized))


def tls_verification() -> bool | str:
    """Use the configured CA bundle consistently for clients and health probes."""
    certificate = settings.TEAMCENTER_CERTIFICATE_FILE
    return str(certificate) if certificate.is_file() else parse_tls_verification(settings.TEAMCENTER_VERIFY_SSL)


def validate_transport_security(base_url: str, verify_ssl: bool | str) -> None:
    """Reject insecure Teamcenter transport outside development."""
    if settings.DEBUG:
        return
    if urlsplit(base_url).scheme != "https":
        raise TeamcenterConfigurationError("Production Teamcenter URLs must use HTTPS.")
    if verify_ssl is False:
        raise TeamcenterConfigurationError("TLS verification cannot be disabled in production.")


def server_settings() -> dict[str, Any]:
    """Read only non-secret transport settings, independent of personal credentials."""
    verify_ssl = tls_verification()
    validate_transport_security(settings.TEAMCENTER_BASE_URL, verify_ssl)
    return {
        "base_url": settings.TEAMCENTER_BASE_URL,
        "service_root": settings.TEAMCENTER_SERVICE_ROOT,
        "verify_ssl": verify_ssl,
        "connect_timeout_seconds": settings.TEAMCENTER_CONNECT_TIMEOUT_SECONDS,
        "read_timeout_seconds": settings.TEAMCENTER_READ_TIMEOUT_SECONDS,
        "max_read_retries": settings.TEAMCENTER_MAX_READ_RETRIES,
        "max_response_bytes": settings.TEAMCENTER_MAX_RESPONSE_BYTES,
    }


def integration_status() -> dict[str, Any]:
    """Return non-secret transport status without borrowing a user session."""
    from .dataset import files_root

    try:
        TeamcenterServerConfig(**server_settings())
        configured = True
    except TeamcenterConfigurationError:
        configured = False
    try:
        downloads_enabled = configured and tls_verification() is not False and bool(files_root())
    except TeamcenterConfigurationError:
        downloads_enabled = False
    return {
        "configured": configured,
        "dataset_downloads": downloads_enabled,
        "auth_mode": "cookie",
        "service_root": settings.TEAMCENTER_SERVICE_ROOT,
        "tls_verification_enabled": tls_verification() is not False,
    }
