"""Validated Teamcenter adapter configuration."""

import re
from dataclasses import dataclass, field, fields
from enum import StrEnum
from pathlib import Path

from awcenter.outbound_urls import normalize_outbound_base_url

from .exceptions import TeamcenterConfigurationError


class AuthMode(StrEnum):
    """Supported Teamcenter authentication modes."""

    PASSWORD = "password"
    COOKIE = "cookie"


@dataclass(frozen=True, slots=True)
class EndpointCatalog:
    """Define the supported Teamcenter SOA contracts."""

    login: str = "Core-2011-06-Session/login"
    logout: str = "Core-2006-03-Session/logout"
    session_info: str = "Core-2007-01-Session/getTCSessionInfo"
    search: str = "Internal-AWS2-2025-06-Finder/performSearchViewModel6"
    find_saved_queries: str = "Query-2006-03-SavedQuery/getSavedQueries"
    execute_saved_queries: str = "Query-2008-06-SavedQuery/executeSavedQueries"
    load_objects: str = "Core-2007-09-DataManagement/loadObjects"
    get_item: str = "Core-2007-01-DataManagement/getItemFromId"
    where_used: str = "Core-2007-01-DataManagement/whereUsed"
    get_properties: str = "Core-2006-03-DataManagement/getProperties"
    set_properties: str = "Core-2010-09-DataManagement/setProperties"

    def contains(self, service: str) -> bool:
        return any(getattr(self, entry.name) == service for entry in fields(self))


@dataclass(slots=True)
class TeamcenterClientConfig:
    """Hold validated Teamcenter connection configuration."""

    base_url: str
    auth_mode: AuthMode = AuthMode.PASSWORD
    username: str = field(default="", repr=False)
    password: str = field(default="", repr=False)
    group: str = ""
    role: str = ""
    service_root: str = "RestServices"
    verify_ssl: bool | str = True
    jsessionid: str = field(default="", repr=False)
    csrf_token: str = field(default="", repr=False)
    connect_timeout_seconds: float = 10.0
    read_timeout_seconds: float = 60.0
    max_read_retries: int = 2
    max_response_bytes: int = 10 * 1024 * 1024
    retry_backoff_seconds: float = 0.5
    csrf_cookie_name: str = "XSRF-TOKEN"
    csrf_header_name: str = "X-XSRF-TOKEN"
    endpoints: EndpointCatalog = field(default_factory=EndpointCatalog)
    csrf_cookie: str = field(default="", repr=False)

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
        if self.auth_mode is AuthMode.PASSWORD and (not self.username or not self.password):
            raise TeamcenterConfigurationError("Teamcenter username and password are required.")
        if self.auth_mode is AuthMode.COOKIE and not self.jsessionid:
            raise TeamcenterConfigurationError("TEAMCENTER_JSESSIONID is required in cookie mode.")
        if isinstance(self.verify_ssl, str) and not Path(self.verify_ssl).is_file():
            raise TeamcenterConfigurationError("The Teamcenter CA bundle does not exist.")
        if not 0 < self.connect_timeout_seconds <= 60 or not 0 < self.read_timeout_seconds <= 300:
            raise TeamcenterConfigurationError("Teamcenter timeouts are outside allowed bounds.")
        if not 0 <= self.max_read_retries <= 5:
            raise TeamcenterConfigurationError("Teamcenter read retries must be between 0 and 5.")
        if not 1024 <= self.max_response_bytes <= 100 * 1024 * 1024:
            raise TeamcenterConfigurationError("Teamcenter response limit is outside allowed bounds.")
