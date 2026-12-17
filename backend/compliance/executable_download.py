"""Project-authorized distribution of the configured dashboard executable."""

from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import StreamingHttpResponse

from awcenter.api_errors import error_response
from awcenter.private_configuration import private_path_allowed
from orgs.models import ProjectRoleAssignment
from projects.configuration import dashboard_shares, load_tc_certificate_configuration
from projects.tc_certificates import read_tc_certificate

from .dashboard_access import dashboard_projects
from .executable_config import (
    CertificateBundleLimit, certificate_trailer, database_path_trailer,
    permitted_share, template_size, validate_database_path,
)


class ExecutableResponse(StreamingHttpResponse):
    """Stream the same open template and a request-local trailer under WSGI or ASGI."""

    def __init__(self, template, size, trailer, *, asynchronous):
        self.template = template
        self.trailer = trailer
        super().__init__(
            self._async_chunks() if asynchronous else self._chunks(),
            content_type="application/octet-stream",
            headers={
                "Content-Disposition": 'attachment; filename="CertificationDashboard.exe"',
                "Content-Length": str(size + sum(map(len, trailer))),
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    def _chunks(self):
        yield from iter(lambda: self.template.read(256 * 1024), b"")
        yield from self._trailer_chunks()

    async def _async_chunks(self):
        read = sync_to_async(self.template.read, thread_sensitive=False)
        while chunk := await read(256 * 1024):
            yield chunk
        for chunk in self._trailer_chunks():
            yield chunk

    def _trailer_chunks(self):
        for part in self.trailer:
            for offset in range(0, len(part), 256 * 1024):
                yield part[offset:offset + 256 * 1024]

    def close(self):
        try:
            self.template.close()
        finally:
            super().close()


def _authorized_certificates(user):
    configured = load_tc_certificate_configuration()
    if not configured:
        return
    slugs = dashboard_projects(user, ProjectRoleAssignment.Role.VIEWER).filter(slug__in=configured)
    for slug in slugs.order_by("slug").values_list("slug", flat=True):
        pdf = read_tc_certificate(configured[slug], path_allowed=private_path_allowed)
        if pdf is not None:
            yield slug, pdf


def download_executable(request):
    value = request.data.get("database_path") if isinstance(request.data, dict) else None
    try:
        path = validate_database_path(value)
    except ValueError as exc:
        return error_response(str(exc), "INVALID_DATABASE_PATH")
    trusted = path.startswith("\\\\") and permitted_share(path, dashboard_shares())
    try:
        template = settings.DASHBOARD_EXECUTABLE_TEMPLATE.open("rb")
        try:
            size = template_size(template)
            trailer = (*certificate_trailer(_authorized_certificates(request.user)),
                       database_path_trailer(path, auto_open_network=trusted))
            return ExecutableResponse(template, size, trailer, asynchronous=hasattr(request, "scope"))
        except BaseException:
            template.close()
            raise
    except CertificateBundleLimit:
        return error_response(
            "Tip sertifikalarının toplam boyutu EXE sınırını aşıyor.",
            "DASHBOARD_CERTIFICATES_TOO_LARGE", response_status=413,
        )
    except (OSError, ValueError):
        return error_response(
            "Windows okuyucu paketi henüz kullanıma hazır değil. Yöneticinize başvurun.",
            "DASHBOARD_EXECUTABLE_UNAVAILABLE", response_status=503,
        )
