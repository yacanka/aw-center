"""Install personal Teamcenter cookies only on the configured host."""

from typing import Any
from urllib.parse import urlsplit

from .config import TeamcenterClientConfig
from .transport import TeamcenterTransport


class CookieAuthenticator:
    """Reuse a user-provided JSESSIONID/XSRF pair."""

    def __init__(self, config: TeamcenterClientConfig, transport: TeamcenterTransport) -> None:
        self.config = config
        self.transport = transport

    def login(self) -> dict[str, Any]:
        """Install configured cookies and synchronize the CSRF header."""
        domain = urlsplit(self.config.base_url).hostname
        self.transport.session.cookies.set("JSESSIONID", self.config.jsessionid, domain=domain, path="/")
        if self.config.csrf_cookie:
            self.transport.session.cookies.set("_csrf", self.config.csrf_cookie, domain=domain, path="/")
        self.transport.session.cookies.set(
            self.config.csrf_cookie_name, self.config.csrf_token, domain=domain, path="/"
        )
        self.transport.set_csrf_token(self.config.csrf_token)
        return {"cookieAuthentication": True, "csrfReady": bool(self.transport.csrf_token)}

    def logout(self) -> None:
        """Clear locally configured cookie credentials."""
        clear_session(self.config, self.transport)


def clear_session(config: TeamcenterClientConfig, transport: TeamcenterTransport) -> None:
    """Remove all session cookies and the CSRF header."""
    transport.session.cookies.clear()
    transport.session.headers.pop(config.csrf_header_name, None)
