"""The reader locator is inert data, private per response and authorized at download."""

import struct
from hashlib import sha256
from uuid import uuid4
from base64 import b64encode
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase as UnitTestCase
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Project, ProjectCertificate, ProjectRoleAssignment
from projects.tc_certificates import has_project_certificate, read_project_certificate
from tests.fixtures.workflow import seed_projects
from compliance.executable_config import (
    certificate_trailer, database_path_trailer, embedded_configuration, embedded_viewer_configuration,
    mark_executable_template, validate_database_path,
)
from compliance.executable_download import ExecutableResponse


def write_test_template(path):
    # Only the PE header and archive cookie are used by the publisher and reader.
    header = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0"
    cookie = struct.pack("!8sIIII64s", b"MEI\014\013\012\013\016", 89, 0, 1, 311, b"python311.dll")
    path.write_bytes(header + b"x" + cookie)
    mark_executable_template(path)


class DashboardLocatorTests(UnitTestCase):
    def test_windows_path_validation(self):
        for raw in (r"Z:\Görev\dosya.db", r"\\server-2.example\shared files\db.SQLITE3"):
            self.assertEqual(validate_database_path(raw.replace("\\", "/")), raw)
        for invalid in (
            "", None, [], r"C:relative.db", r"..\db.sqlite", r"C:\..\db.sqlite", r"C:\.\db.sqlite",
            r"c:\folder.\a.db", r"C:\foo  \a.db", r"C:\COM2\a.db", r"C:\LPT².tmp\a.db",
            r"C:\secret:db.sqlite", r"\\.\C:\db.sqlite", r"\\?\UNC\host\share\db.sqlite",
            r"\\host\DavWWWRoot\db.sqlite", r"\\host@SSL\share\db.sqlite", r"\\host\pipe\a.db",
            r"C:\folder\report.exe", "C:\\folder\\bad\nname.sqlite", r"C:\NUL .sqlite",
            r"C:\folder\a?.sqlite3", r"\\host\a.sqlite", "C:\\" + "a" * 256 + ".db",
            "C:\\" + "\\unreasonably_long_directory" * 200 + "\\db.sqlite3",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_database_path(invalid)

    def test_template_cannot_be_used_as_configured_reader_or_restamped_after_configuration(self):
        with TemporaryDirectory() as directory:
            exe = Path(directory) / "test.exe"
            write_test_template(exe)
            template = exe.read_bytes()
            mark_executable_template(exe)
            self.assertEqual(exe.read_bytes(), template)
            with self.assertRaises(ValueError):
                embedded_configuration(exe)
            configured = template + database_path_trailer(r"C:\db.sqlite3")
            exe.write_bytes(configured)
            self.assertEqual(embedded_configuration(exe), (r"C:\db.sqlite3", False))
            with self.assertRaises(ValueError):
                mark_executable_template(exe)
            for corrupt in (configured[:-1], b"MZ", b"not-a-template" + configured[len(template):]):
                exe.write_bytes(corrupt)
                with self.assertRaises(ValueError):
                    embedded_configuration(exe)

    def test_asgi_stream_is_async_bounded_and_releases_template(self):
        async def collect(response):
            return [chunk async for chunk in response]
        with TemporaryDirectory() as directory:
            exe = Path(directory) / "reader.exe"
            exe.write_bytes(bytes(300 * 1024))
            stream = exe.open("rb")
            response = ExecutableResponse(stream, exe.stat().st_size, (b"path",), asynchronous=True)
            self.assertTrue(response.is_async)
            self.assertEqual(list(map(len, async_to_sync(collect)(response))), [262144, 45056, 4])
            response.close()
            self.assertTrue(stream.closed)

    def test_damaged_embedded_certificate_fails_validation(self):
        with TemporaryDirectory() as directory:
            exe = Path(directory) / "test.exe"
            write_test_template(exe)
            template = exe.read_bytes()
            pdf = b"%PDF-1.4\n%%EOF\n"
            payload, manifest = certificate_trailer([("hys", pdf)])
            suffix = manifest + database_path_trailer(r"C:\db.sqlite3")
            exe.write_bytes(template + payload + suffix)
            self.assertEqual(embedded_viewer_configuration(exe), (r"C:\db.sqlite3", False, {"hys": pdf}))
            modified = payload[:8] + (b"A" if payload[8:9] != b"A" else b"B") + payload[9:]
            exe.write_bytes(template + modified + suffix)
            with self.assertRaises(ValueError):
                embedded_viewer_configuration(exe)


class DashboardExecutableApiTests(TestCase):
    url = "/api/projects/hys/compliance-documents/dashboard/executable/"

    def setUp(self):
        seed_projects()
        self.user = get_user_model().objects.create_user("reader")
        self.client = APIClient()
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.template = Path(self.directory.name) / "template.exe"
        write_test_template(self.template)
        setting = self.settings(DASHBOARD_EXECUTABLE_TEMPLATE=self.template, PRIVATE_MEDIA_ROOT=self.template.parent)
        setting.enable()
        self.addCleanup(setting.disable)

    def grant_role(self):
        ProjectRoleAssignment.objects.create(
            project=Project.objects.get(slug="hys"), user=self.user, domain="compliance", role="viewer"
        )

    def post(self, path):
        return self.client.post(self.url, {"database_path": path}, format="json")

    def test_session_project_capability_and_csrf(self):
        body = {"database_path": r"C:\db.sqlite3"}
        self.assertEqual(self.post(body["database_path"]).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.post(body["database_path"]).data["code"], "PROJECT_ROLE_REQUIRED")
        self.grant_role()
        enforcing = APIClient(enforce_csrf_checks=True)
        enforcing.force_login(self.user)
        self.assertEqual(enforcing.post(self.url, body, format="json").status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.client.post(self.url.replace("hys", "missing"), body, format="json").status_code, 404)

    def test_request_local_attachment_has_no_database_bytes_and_unc_requires_consent_unless_listed(self):
        self.grant_role()
        self.client.force_login(self.user)
        template = self.template.read_bytes()
        cases = (
            (r"C:\Grup\işler.sqlite3", False),
            (r"\\files\approved\db.sqlite3", True),
            (r"\\files\approved2\db.sqlite3", False),
            (r"\\other\approved\db.sqlite3", False),
        )
        with patch("compliance.executable_download.dashboard_shares", return_value=(r"\\FILES\Approved",)):
            responses = [self.post(path) for path, _ in cases]
        for response, (path, expected_trust) in zip(responses, cases):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Disposition"], 'attachment; filename="CertificationDashboard.exe"')
            self.assertEqual(response["Cache-Control"], "private, no-store")
            content = b"".join(response.streaming_content)
            self.assertEqual(int(response["Content-Length"]), len(content))
            self.assertTrue(content.startswith(template))
            self.assertLessEqual(len(content) - len(template), 4096)
            downloaded = self.template.with_name("downloaded.exe")
            downloaded.write_bytes(content)
            self.assertEqual(embedded_configuration(downloaded), (path, expected_trust))
        self.assertEqual(self.template.read_bytes(), template)

    def test_errors_are_bounded_and_do_not_disclose_paths(self):
        self.grant_role()
        self.client.force_login(self.user)
        invalid = r"C:\private\..\db.sqlite3"
        bad = self.post(invalid)
        self.assertEqual(bad.data["code"], "INVALID_DATABASE_PATH")
        self.assertNotIn("private", bad.data["detail"])
        self.template.write_bytes(b"incorrect or outdated executable")
        for path in (self.template, self.template.with_name("missing")):
            with self.settings(DASHBOARD_EXECUTABLE_TEMPLATE=path):
                unavailable = self.post(r"C:\private\db.sqlite3")
            self.assertEqual(unavailable.status_code, 503)
            self.assertEqual(unavailable.data["code"], "DASHBOARD_EXECUTABLE_UNAVAILABLE")
            self.assertNotIn(str(path), str(unavailable.data))

    def add_certificate(self, slug):
        project = Project.objects.get(slug=slug)
        key = f"project-certificates/{project.pk}/{uuid4().hex}.pdf"
        path = self.template.parent / key
        path.parent.mkdir(parents=True, exist_ok=True)
        contents = f"%PDF-1.4\n{slug}\n%%EOF\n".encode()
        path.write_bytes(contents)
        ProjectCertificate.objects.create(
            project=project, storage_key=key, size=len(contents), sha256=sha256(contents).hexdigest(), version=1,
        )
        return path

    def test_download_verifies_private_path_size_signature_and_digest(self):
        path = self.add_certificate("hys")
        other = self.add_certificate("hrj")
        project = Project.objects.select_related("certificate").get(slug="hys")
        certificate = project.certificate
        with patch.object(Path, "open", side_effect=AssertionError("List must not read PDF bodies")):
            self.assertTrue(has_project_certificate(project))
        pdf = path.read_bytes()
        self.assertEqual(read_project_certificate(project), pdf)
        original_key = certificate.storage_key
        for invalid in (str(path), other.relative_to(self.template.parent).as_posix(), "../private.pdf"):
            certificate.storage_key = invalid
            self.assertFalse(has_project_certificate(project))
            self.assertIsNone(read_project_certificate(project))
        certificate.storage_key = original_key
        with patch("projects.tc_certificates.MAX_CERTIFICATE_BYTES", len(pdf) - 1):
            self.assertFalse(has_project_certificate(project))
            self.assertIsNone(read_project_certificate(project))
        path.write_bytes(pdf + b"extra")
        self.assertFalse(has_project_certificate(project))
        self.assertIsNone(read_project_certificate(project))
        path.write_bytes(pdf.replace(b"hys", b"xyz"))
        self.assertIsNone(read_project_certificate(project))
        invalid = b"X" + pdf[1:]
        path.write_bytes(invalid)
        certificate.sha256 = sha256(invalid).hexdigest()
        self.assertIsNone(read_project_certificate(project))
        certificate.storage_key = f"project-certificates/{project.pk}/{uuid4().hex}.pdf"
        self.assertFalse(has_project_certificate(project))
        self.assertIsNone(read_project_certificate(project))

    def test_download_carries_only_authorized_certificates_without_server_paths(self):
        self.grant_role()
        ProjectRoleAssignment.objects.create(
            project=Project.objects.get(slug="hrj"), user=self.user, domain="compliance", role="viewer"
        )
        self.client.force_login(self.user)
        configured = {slug: self.add_certificate(slug) for slug in ("hys", "hrj", "aesa")}
        response = self.post(r"C:\db.sqlite3")
        self.assertEqual(response.status_code, 200)
        downloaded = b"".join(response.streaming_content)
        self.assertEqual(int(response["Content-Length"]), len(downloaded))
        self.assertIn(b64encode(Path(configured["hys"]).read_bytes()), downloaded)
        self.assertNotIn(b64encode(Path(configured["aesa"]).read_bytes()), downloaded)
        self.assertNotIn(configured["hys"].name.encode(), downloaded)
        exe = self.template.with_name("personalized.exe")
        exe.write_bytes(downloaded)
        self.assertEqual(
            embedded_viewer_configuration(exe),
            (r"C:\db.sqlite3", False, {
                slug: Path(configured[slug]).read_bytes() for slug in ("hys", "hrj")
            }),
        )

    def test_download_carries_only_authorized_artwork_and_keeps_pdf_keys_distinct(self):
        self.grant_role()
        self.client.force_login(self.user)
        from projects.artwork import _key
        folder = self.template.parent / "project-artwork"
        folder.mkdir()
        for slug in ("hys", "aesa"):
            project = Project.objects.get(slug=slug)
            project.artwork = _key(slug)
            project.save(update_fields=["artwork"])
            (folder / f"{slug}.webp").write_bytes(b"RIFF0000WEBP" + slug.encode())
        pdf = self.add_certificate("hys")
        response = self.post(r"C:\db.sqlite3")
        self.assertEqual(response.status_code, 200)
        exe = self.template.with_name("artwork.exe")
        exe.write_bytes(b"".join(response.streaming_content))
        self.assertEqual(embedded_viewer_configuration(exe)[2], {
            "hys": pdf.read_bytes(), f"artwork:hys:{_key('hys')}": b"RIFF0000WEBPhys",
        })
        with self.assertRaises(ValueError):
            certificate_trailer([("hys", b"RIFF0000WEBPhys")])
        with self.assertRaises(ValueError):
            certificate_trailer([(f"artwork:hys:{_key('hys')}", pdf.read_bytes())])

    def test_certificate_bundle_limit_returns_a_safe_error(self):
        self.grant_role()
        self.client.force_login(self.user)
        file = self.add_certificate("hys")
        with patch("compliance.executable_config.MAX_BUNDLE_BYTES", 8):
            response = self.post(r"C:\db.sqlite3")
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.data["code"], "DASHBOARD_CERTIFICATES_TOO_LARGE")
        self.assertNotIn(file.name, str(response.data))
