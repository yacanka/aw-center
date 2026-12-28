"""Loopback-only delivery of the bundled UI and the selected Certification data."""

from datetime import date
from http import HTTPStatus
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import secrets
import sqlite3
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs, parse_qsl, urlsplit
from uuid import UUID

from compliance.dashboard_analytics import parse_risk_page_query

from . import preferences
from .source import SourceError


class ViewerServer(ThreadingHTTPServer):
    def __init__(self, source, assets, *, embedded_certificates=None,
                 settings_directory=None):
        super().__init__(('127.0.0.1', 0), ViewerHandler)
        self.source = source
        self.assets = assets
        self.settings_directory = settings_directory
        self.embedded_certificates = dict(embedded_certificates or {})
        self.origin = f'http://127.0.0.1:{self.server_port}'
        self.ui_path = f'/ui/{secrets.token_hex(8)}/'
        self.cookie = secrets.token_urlsafe(32)
        self.session = secrets.token_urlsafe(32)
        self._ticket = ''
        self._expiry = 0
        self._lock = Lock()

    def new_ticket(self):
        with self._lock:
            self._ticket = secrets.token_urlsafe(32)
            self._expiry = monotonic() + 60
            return self._ticket

    def redeem(self, candidate):
        with self._lock:
            if not self._ticket or monotonic() > self._expiry or not _matches(candidate, self._ticket):
                return False
            self._ticket = ''
            return True

    def source_payload(self, status):
        if 'projects' in status:
            status['projects'] = [
                {**project, 'has_tc_certificate': True}
                if project['slug'] in self.embedded_certificates else project
                for project in status['projects']
            ]
        return status

    def project_artwork(self, slug):
        for project in self.source.status().get('projects', []):
            if project['slug'] == slug:
                key = project.get('selection', {}).get('artwork')
                return self.embedded_certificates.get(f'artwork:{slug}:{key}')
        return None

    def tc_certificate(self, slug):
        if not any(project['slug'] == slug for project in self.source.status().get('projects', [])):
            return None
        return self.embedded_certificates.get(slug)


def _matches(received, expected):
    return secrets.compare_digest(received.encode('utf-8'), expected.encode('ascii'))


def _json_default(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    raise TypeError('Unsupported JSON data')


class ViewerHandler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = 'CertificationDashboard'

    def log_message(self, *args):
        # Requests may contain local identifiers. The native window reports user-facing errors.
        pass

    def reply(self, status, body=b'', mime='text/plain; charset=utf-8', headers=()):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def data(self, value, status=200):
        self.reply(status, json.dumps(value, default=_json_default, ensure_ascii=False).encode(), 'application/json')

    def allowed_host(self):
        return self.headers.get('Host') == self.server.origin.removeprefix('http://')

    def authorized(self):
        origin = self.headers.get('Origin')
        return (self.allowed_host() and origin in (None, self.server.origin)
                and _matches(self.headers.get('X-Dashboard-Session', ''), self.server.session))

    def _reject_unread(self, status):
        self.reply(status)
        if self.command != 'POST':
            return
        # Windows can reset the connection if the body arrives as we close.
        # Discard at most one bounded read after sending the rejection.
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return
        if length <= 0:
            return
        self.close_connection = True
        try:
            self.connection.settimeout(0.25)
            self.rfile.read1(min(length, preferences.MAX_BYTES + 1))
        except (ConnectionError, TimeoutError):
            # A client may stop sending after seeing the rejection.
            return

    def dashboard_settings(self, slug=None):
        directory = self.server.settings_directory
        if directory is None:
            return self._reject_unread(404)
        if slug is None:
            path = directory / 'theme.json'
        else:
            projects = self.server.source.status().get('projects', [])
            if not any(project['slug'] == slug for project in projects):
                return self._reject_unread(404)
            path = preferences.settings_path(directory, slug)
        try:
            if self.command == 'GET':
                value = preferences.read_settings(path, theme=slug is None)
            else:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= preferences.MAX_BYTES or self.headers.get_content_type() != 'application/json':
                    return self._reject_unread(400)
                value = preferences.parse_settings(self.rfile.read(length), theme=slug is None)
                preferences.write_settings(path, value)
        except ValueError:
            return self.reply(400)
        except OSError:
            return self.data({'detail': 'Dashboard ayarlarına erişilemedi.'}, 500)
        self.data(value)

    def do_POST(self):
        if not self.allowed_host():
            return self._reject_unread(403)
        if self.path == '/open':
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 256:
                    return self._reject_unread(400)
                ticket = parse_qs(self.rfile.read(length).decode('ascii')).get('ticket', [''])[0]
            except (ValueError, UnicodeError):
                return self.reply(400)
            if not self.server.redeem(ticket):
                return self.reply(403)
            cookie = f'viewer={self.server.cookie}; Path={self.server.ui_path}; HttpOnly; SameSite=Lax'
            return self.reply(303, headers=[('Set-Cookie', cookie), ('Location', self.server.ui_path)])
        if not self.authorized():
            return self._reject_unread(403)
        if self.path == '/viewer/theme':
            return self.dashboard_settings()
        match = re.fullmatch(r'/viewer/projects/([-\w]+)/settings', self.path)
        if match:
            return self.dashboard_settings(match[1])
        if self.path != '/viewer/refresh':
            return self._reject_unread(404)
        try:
            self.data(self.server.source_payload(self.server.source.refresh()))
        except SourceError as exc:
            self.data({'detail': str(exc)}, 409)

    def do_GET(self):
        if not self.allowed_host():
            return self.reply(403)
        url = urlsplit(self.path)
        path = url.path
        if path == self.server.ui_path:
            cookies = SimpleCookie()
            try:
                cookies.load(self.headers.get('Cookie', ''))
            except CookieError:
                return self.reply(403)
            cookie = cookies.get('viewer')
            if cookie is None or not _matches(cookie.value, self.server.cookie):
                return self.reply(403)
            page = (self.server.assets / 'index.html').read_bytes()
            return self.reply(200, page.replace(b'__DASHBOARD_SESSION__', self.server.session.encode()), 'text/html; charset=utf-8')
        if re.fullmatch(r'/assets/[A-Za-z0-9_.$-]+', path):
            asset = self.server.assets / path.lstrip('/')
            if asset.is_file():
                mime = {
                    '.js': 'text/javascript', '.css': 'text/css', '.webp': 'image/webp',
                    '.ico': 'image/vnd.microsoft.icon',
                }.get(asset.suffix, 'application/octet-stream')
                return self.reply(200, asset.read_bytes(), mime)
        if not path.startswith('/viewer/'):
            return self.reply(404)
        if not self.authorized():
            return self.reply(403)
        if path == '/viewer/theme':
            return self.dashboard_settings()
        if path == '/viewer/projects':
            return self.data(self.server.source_payload(self.server.source.status()))
        match = re.fullmatch(r'/viewer/projects/([-\w]+)/(dashboard|documents|risks|presentation|tc-certificate|artwork|settings)', path)
        if not match:
            return self.reply(404)
        if match[2] == 'settings':
            return self.dashboard_settings(match[1])
        if match[2] == 'artwork':
            contents = self.server.project_artwork(match[1])
            if contents is None:
                return self.reply(HTTPStatus.NOT_FOUND)
            return self.reply(200, contents, 'image/webp')
        if match[2] == 'tc-certificate':
            contents = self.server.tc_certificate(match[1])
            if contents is None:
                return self.reply(HTTPStatus.NOT_FOUND)
            return self.reply(200, contents, 'application/pdf', headers=[
                ('Content-Disposition', f'attachment; filename="{match[1]}-tc-certificate.pdf"'),
            ])
        options = {}
        if match[2] == 'risks':
            try:
                options['query'] = parse_risk_page_query(dict(parse_qsl(url.query, keep_blank_values=True)))
            except ValueError as error:
                return self.data({'detail': str(error), 'code': 'INVALID_RISK_PAGE_QUERY'}, 400)
        try:
            self.data(self.server.source.read(match[2], match[1], **options))
        except LookupError:
            self.reply(HTTPStatus.NOT_FOUND)
        except (OSError, ValueError, sqlite3.Error):
            self.data({'detail': 'Veri okunamadı. Kaynağı yenileyin veya farklı bir dosya seçin.'}, 409)
