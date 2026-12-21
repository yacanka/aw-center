"""Unit tests for the conservative Django + Vue launcher."""

from __future__ import annotations

import json
import os
import io
import ipaddress
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import nullcontext, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from scripts.launcher.cli import build_parser, external_path, prod_command, project_path
from scripts.launcher.dependencies import (
    check_virtual_environment_version, ensure_launcher_python,
    install, install_backend, prepare_offline,
)
from scripts.launcher.discovery import discover_project
from scripts.launcher.model import LauncherError, Project, Scope
from scripts.launcher.offline_manifest import (
    command_version,
    verify_offline_manifest,
    write_offline_manifest,
)
from scripts.launcher.packaging import package_changes, package_offline, write_zip
from scripts.launcher.runtime import (
    dev,
    frontend_env,
    print_urls,
    prod,
    production_env,
    production_url,
    require_external_file,
    require_production_host,
    runtime_env,
    test as run_repository_tests,
)

from scripts.launcher.tls import validate_tls_identity


from scripts.tests.launcher_test_support import create_project


def write_test_certificate(directory: Path, host: str) -> tuple[Path, Path]:
    """Write a short-lived test-only certificate and matching private key."""

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AW Center test")])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=2))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(host))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    certificate_file = directory / "tls.crt"
    private_key_file = directory / "tls.key"
    certificate_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    private_key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return certificate_file, private_key_file


def create_sensitive_runtime_files(project: Project) -> None:
    """Create files that an offline package must never contain."""
    (project.root / ".env").write_text("SECRET_KEY=secret", encoding="utf-8")
    runtime_file = project.root / ".runtime/state.txt"
    runtime_file.parent.mkdir()
    runtime_file.write_text("state", encoding="utf-8")
    backup_file = project.root / "backups/production.dump"
    backup_file.parent.mkdir()
    backup_file.write_text("database-secret", encoding="utf-8")


class DiscoveryTests(unittest.TestCase):
    """Validate generic repository discovery without AW Center constants."""

    def test_discovers_backend_and_vue_frontend(self) -> None:
        """Conventional backend/frontend directories should be selected."""
        with tempfile.TemporaryDirectory() as temporary:
            expected = create_project(Path(temporary))
            actual = discover_project(expected.root)
        self.assertEqual(actual.manage_py.name, "manage.py")
        self.assertEqual(actual.package_json.parent.name, "frontend")

class DependencyTests(unittest.TestCase):
    def test_launcher_requires_python_311_minor_and_accepts_patch_releases(self):
        for version in ((3, 11, 0), (3, 11, 3), (3, 11, 15)):
            with self.subTest(version=version), mock.patch("sys.version_info", version):
                ensure_launcher_python()
        for version in ((3, 10, 9), (3, 12, 0), (3, 14, 0)):
            with self.subTest(version=version), mock.patch("sys.version_info", version):
                with self.assertRaisesRegex(LauncherError, "3.11"):
                    ensure_launcher_python()

    def test_project_virtual_environment_requires_python_311_minor(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            for version in ("3.10.9", "3.12.0", "3.14.0"):
                with self.subTest(version=version), mock.patch(
                    "scripts.launcher.dependencies.run", return_value=mock.Mock(stdout=version),
                ):
                    with self.assertRaisesRegex(LauncherError, "3.11"):
                        check_virtual_environment_version(project)
            with mock.patch("scripts.launcher.dependencies.run", return_value=mock.Mock(stdout="3.11.3")):
                check_virtual_environment_version(project)

    def test_offline_wheels_reject_another_minor_before_creating_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            output = project.root / "offline"
            with mock.patch("sys.version_info", (3, 14, 0)), \
                 mock.patch("scripts.launcher.dependencies.run") as run:
                with self.assertRaisesRegex(LauncherError, "3.11"):
                    prepare_offline(project, Scope(frontend=False), output)
            run.assert_not_called()
            self.assertFalse(output.exists())

    def test_tls_probe_cannot_write_managed_runtime_bytecode(self):
        from scripts.launcher import runtime

        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            with mock.patch.object(runtime, 'run') as probe:
                runtime.validate_tls_identity(project, Path('cert.pem'), Path('key.pem'), '192.0.2.10')
            command = probe.call_args.args[0]
            with mock.patch.dict('os.environ', {'PYTHONDONTWRITEBYTECODE': ''}):
                result = subprocess.run(
                    [sys.executable, *command[1:command.index('-m')], '-c',
                     'import sys; print(sys.dont_write_bytecode)'],
                    capture_output=True, text=True, check=True,
                )
            self.assertEqual(result.stdout.strip(), 'True')

    """Validate explicit online and offline dependency behavior."""

    def test_cli_backend_install_uses_scoped_package_trust(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            trust = {"PIP_CERT": "scoped-trust.pem", "NODE_TLS_REJECT_UNAUTHORIZED": "1"}
            with mock.patch("scripts.launcher.dependencies.ensure_virtual_environment"), \
                 mock.patch("scripts.launcher.dependencies.package_trust_environment",
                            return_value=nullcontext(trust)) as trusted, \
                 mock.patch("scripts.launcher.dependencies.run") as run_mock:
                install_backend(project, "online", project.root / "offline")
            self.assertTrue(all(call.kwargs.get("extra_env") == trust for call in run_mock.call_args_list))
            self.assertEqual(trusted.call_args.kwargs["python"], project.python)

    def test_cli_frontend_install_uses_scoped_package_trust_without_python(self):
        from scripts.launcher.dependencies import install_frontend

        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            trust = {"NODE_EXTRA_CA_CERTS": "scoped-trust.pem", "NPM_CONFIG_STRICT_SSL": "true"}
            with mock.patch("scripts.launcher.dependencies.required_tool", side_effect=lambda name: name), \
                 mock.patch("scripts.launcher.dependencies.package_trust_environment",
                            return_value=nullcontext(trust)) as trusted, \
                 mock.patch("scripts.launcher.dependencies.run") as run_mock:
                install_frontend(project, "online", project.root / "offline")
            self.assertEqual(run_mock.call_args.kwargs.get("extra_env"), trust)
            self.assertIsNone(trusted.call_args.kwargs.get("python"))
            self.assertEqual(trusted.call_args.kwargs["node"], "node")

    def test_cli_offline_preparation_scopes_both_package_managers(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            trust = {"PIP_CERT": "scoped-trust.pem", "NODE_EXTRA_CA_CERTS": "scoped-trust.pem"}
            with mock.patch("scripts.launcher.dependencies.package_trust_environment",
                            side_effect=lambda *args, **kwargs: nullcontext(trust)), \
                 mock.patch("scripts.launcher.dependencies.required_tool", side_effect=lambda name: name), \
                 mock.patch("scripts.launcher.dependencies.run") as run_mock, \
                 mock.patch("scripts.launcher.dependencies.write_offline_manifest"):
                prepare_offline(project, Scope(), project.root / "offline")
            self.assertEqual(len(run_mock.call_args_list), 3)
            self.assertTrue(all(call.kwargs.get("extra_env") == trust for call in run_mock.call_args_list))

    def test_cli_help_does_not_require_installed_application_packages(self):
        root = Path(__file__).resolve().parents[3]
        for arguments in (("--help",), ("setup", "--help"), ("prod", "--help")):
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    [sys.executable, "-S", str(root / "launcher.py"), *arguments],
                    cwd=root, capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout)

    def test_cli_help_survives_a_windows_ansi_output_encoding(self):
        root = Path(__file__).resolve().parents[3]
        result = subprocess.run(
            [sys.executable, "-S", str(root / "launcher.py"), "--help"],
            cwd=root, capture_output=True, text=True, encoding="cp1252", timeout=10,
            env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage:", result.stdout)

    def test_tls_gate_uses_project_python_when_launcher_has_no_site_packages(self):
        root = Path(__file__).resolve().parents[3]
        script = (
            "import sys; from pathlib import Path; from types import SimpleNamespace; "
            "from scripts.launcher.runtime import validate_tls_identity; "
            "project = SimpleNamespace(python=Path(sys.argv[1]), root=Path.cwd()); "
            "validate_tls_identity(project, Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])"
        )
        with tempfile.TemporaryDirectory() as temporary:
            certificate, key = write_test_certificate(Path(temporary), "192.0.2.10")
            for host, succeeds in (("192.0.2.10", True), ("192.0.2.11", False)):
                with self.subTest(host=host):
                    result = subprocess.run(
                        [sys.executable, "-S", "-c", script, sys.executable, str(certificate), str(key), host],
                        cwd=root, capture_output=True, text=True, timeout=15,
                    )
                    self.assertEqual(result.returncode == 0, succeeds, result.stderr)
                    if not succeeds:
                        self.assertIn("SAN does not contain", result.stderr)

    @mock.patch("scripts.launcher.dependencies.write_offline_manifest")
    @mock.patch("scripts.launcher.dependencies.run")
    def test_offline_preparation_builds_missing_wheels(
        self, run_mock: mock.Mock, manifest_mock: mock.Mock
    ) -> None:
        """Source-only dependencies should be built into the wheel bundle."""
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            offline_dir = project.root / "offline"
            prepare_offline(project, Scope(frontend=False), offline_dir)

        command, working_directory = run_mock.call_args_list[0].args
        self.assertEqual(command[1:4], ["-m", "pip", "wheel"])
        self.assertIn("--wheel-dir", command)
        self.assertIn(offline_dir / "wheels", command)
        self.assertNotIn("--only-binary=:all:", command)
        self.assertEqual(working_directory, project.root)
        verification, verification_directory = run_mock.call_args_list[1].args
        self.assertEqual(verification[1:4], ["-m", "pip", "install"])
        self.assertIn("--dry-run", verification)
        self.assertIn("--ignore-installed", verification)
        self.assertIn("--no-index", verification)
        self.assertIn(offline_dir / "wheels", verification)
        self.assertEqual(verification[-2:], ["-r", project.requirements])
        self.assertEqual(verification_directory, project.root)
        manifest_mock.assert_called_once_with(project, Scope(frontend=False), offline_dir)

    @mock.patch("scripts.launcher.dependencies.install_frontend")
    @mock.patch("scripts.launcher.dependencies.install_backend")
    @mock.patch("scripts.launcher.dependencies.verify_offline_manifest")
    def test_offline_setup_verifies_target_before_installing(
        self,
        verify_mock: mock.Mock,
        backend_mock: mock.Mock,
        frontend_mock: mock.Mock,
    ) -> None:
        """A bundle from another platform must fail before installation starts."""
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            offline_dir = project.root / "offline"
            verify_mock.side_effect = LauncherError("target mismatch")

            with self.assertRaisesRegex(LauncherError, "target mismatch"):
                install(project, Scope(), "offline", offline_dir)

        verify_mock.assert_called_once_with(project, Scope(), offline_dir)
        backend_mock.assert_not_called()
        frontend_mock.assert_not_called()

    @mock.patch("scripts.launcher.dependencies.run")
    @mock.patch("scripts.launcher.dependencies.ensure_virtual_environment")
    def test_offline_backend_install_uses_only_prepared_wheels(
        self, ensure_mock: mock.Mock, run_mock: mock.Mock
    ) -> None:
        """Offline pip installation must disable all package indexes."""
        with tempfile.TemporaryDirectory() as temporary, mock.patch(
            "scripts.launcher.dependencies.package_trust_environment", return_value=nullcontext({})
        ):
            project = create_project(Path(temporary))
            wheels = project.root / "offline/wheels"
            wheels.mkdir(parents=True)
            (wheels / "Django.whl").write_bytes(b"wheel")
            install_backend(project, "offline", project.root / "offline")
        command = run_mock.call_args_list[0].args[0]
        self.assertIn("--no-index", command)
        self.assertIn(wheels, command)
        ensure_mock.assert_called_once_with(project, create=True)

    @mock.patch("scripts.launcher.dependencies.run")
    @mock.patch("scripts.launcher.dependencies.required_tool", return_value="npm")
    def test_offline_npm_cache_does_not_install_in_workspace(
        self, _: mock.Mock, run_mock: mock.Mock
    ) -> None:
        """Cache preparation should use an isolated tree and disable lifecycle scripts."""
        from scripts.launcher.dependencies import populate_npm_cache

        with tempfile.TemporaryDirectory() as temporary, mock.patch(
            "scripts.launcher.dependencies.package_trust_environment", return_value=nullcontext({})
        ):
            project = create_project(Path(temporary))
            (project.frontend / "package-lock.json").write_text("{}\n", encoding="utf-8")
            populate_npm_cache(project, project.root / "offline/npm-cache")
            command, working_directory = run_mock.call_args.args
            self.assertNotEqual(working_directory, project.frontend)
            self.assertEqual(command[1], "ci")
            self.assertIn("--ignore-scripts", command)

    @mock.patch("scripts.launcher.offline_manifest.controlled_run")
    @mock.patch(
        "scripts.launcher.offline_manifest.required_tool",
        return_value=r"C:\\Program Files\\nodejs\\npm.cmd",
    )
    def test_toolchain_version_uses_resolved_windows_command_shim(
        self, required_tool_mock: mock.Mock, run_mock: mock.Mock
    ) -> None:
        """Manifest creation should invoke the resolved Windows npm.cmd shim."""
        run_mock.return_value = mock.Mock(returncode=0, stdout="10.9.2\n")

        self.assertEqual(command_version("npm"), "10.9.2")

        required_tool_mock.assert_called_once_with("npm")
        run_mock.assert_called_once_with(
            [r"C:\\Program Files\\nodejs\\npm.cmd", "--version"],
            check=False,
            capture_output=True,
            text=True,
        )


class RuntimeTests(unittest.TestCase):
    """Protect non-persistent and explicit runtime behavior."""

    def test_runtime_configuration_is_process_only(self) -> None:
        """Runtime helpers should return overrides without profile or env-file state."""
        values = runtime_env("127.0.0.1", 8000, 5173)
        self.assertEqual(values["PORT"], "8000")
        self.assertNotIn("AWCENTER_ENV_FILE", values)
        self.assertEqual(frontend_env("http://127.0.0.1:8000"), {
            "VITE_API_URL": "http://127.0.0.1:8000", "INTEGRATION_CREDENTIAL_ENCRYPTION_KEY": ""
        })

    def test_dev_urls_warn_that_browser_hostname_must_match(self) -> None:
        """The launcher should make its same-host API constraint actionable."""
        output = io.StringIO()

        with redirect_stdout(output):
            print_urls(Scope(), "127.0.0.1", 8000, 5173)

        self.assertIn("Frontend: http://127.0.0.1:5173", output.getvalue())
        self.assertIn("Use the frontend URL exactly as printed", output.getvalue())

    @mock.patch("scripts.launcher.runtime.supervise")
    @mock.patch("scripts.launcher.runtime.start")
    @mock.patch("scripts.launcher.runtime.ensure_virtual_environment")
    @mock.patch("scripts.launcher.runtime.require_port")
    @mock.patch("scripts.launcher.runtime.django")
    def test_dev_does_not_migrate_without_explicit_flag(
        self,
        django_mock: mock.Mock,
        _: mock.Mock,
        __: mock.Mock,
        start_mock: mock.Mock,
        ___: mock.Mock,
    ) -> None:
        """Starting development must not mutate the database by default."""
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            dev(project, Scope(frontend=False), host="127.0.0.1", backend_port=8000,
                frontend_port=5173, no_backend_reload=False, migrate=False)
        django_mock.assert_not_called()

    @mock.patch("scripts.launcher.runtime.supervise")
    @mock.patch("scripts.launcher.runtime.start")
    @mock.patch("scripts.launcher.runtime.ensure_virtual_environment")
    @mock.patch("scripts.launcher.runtime.require_port")
    @mock.patch("scripts.launcher.runtime.django")
    def test_dev_migrates_with_explicit_flag(
        self,
        django_mock: mock.Mock,
        _: mock.Mock,
        __: mock.Mock,
        ___: mock.Mock,
        ____: mock.Mock,
    ) -> None:
        """The development migration option must run before child startup."""

        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            dev(
                project,
                Scope(frontend=False),
                host="127.0.0.1",
                backend_port=8000,
                frontend_port=5173,
                no_backend_reload=False,
                migrate=True,
            )

        django_mock.assert_called_once_with(
            project,
            ["migrate", "--noinput"],
            {**runtime_env("127.0.0.1", 8000, 5173), "AWCENTER_MAIL_TRANSPORT": "disabled",
             "EMAIL_HOST_USER": "", "EMAIL_HOST_PASSWORD": ""},
        )

    @mock.patch("scripts.launcher.runtime.supervise")
    @mock.patch("scripts.launcher.runtime.start_job_workers", return_value=[mock.sentinel.worker])
    @mock.patch(
        "scripts.launcher.runtime.start_production_backend",
        return_value=mock.sentinel.backend,
    )
    @mock.patch("scripts.launcher.runtime.validate_tls_identity")
    @mock.patch("scripts.launcher.runtime.require_external_file")
    @mock.patch("scripts.launcher.runtime.require_port")
    @mock.patch("scripts.launcher.runtime.require_production_host")
    @mock.patch("scripts.launcher.runtime.require_windows_production")
    @mock.patch("scripts.launcher.runtime.ensure_virtual_environment")
    @mock.patch("scripts.launcher.runtime.django")
    def test_production_runs_gates_without_implicit_migration(
        self,
        django_mock,
        _environment,
        _windows,
        _host,
        _port,
        _external,
        _tls,
        backend_start,
        worker_start,
        supervise,
    ) -> None:
        """Production verifies its environment and artifact before serving HTTPS."""

        for build_frontend, fails in ((False, False), (True, False), (True, True)):
            with self.subTest(build_frontend=build_frontend, fails=fails), tempfile.TemporaryDirectory() as temporary:
                django_mock.reset_mock()
                backend_start.reset_mock()
                worker_start.reset_mock()
                supervise.reset_mock()
                project = create_project(Path(temporary))
                project.package_json.write_text(json.dumps({"scripts": {"build": "vite build"}}))
                events = mock.Mock()
                events.attach_mock(django_mock, "django")
                with (
                    mock.patch("scripts.launcher.quality.required_tool", return_value="npm") as npm,
                    mock.patch("scripts.launcher.quality.run") as build,
                ):
                    events.attach_mock(build, "build")
                    if fails:
                        build.side_effect = LauncherError("build failed")
                    arguments = dict(
                        host="192.0.2.10",
                        port=443,
                        env_file=Path(temporary).parent / "production.env",
                        certificate_file=Path(temporary).parent / "tls.crt",
                        private_key_file=Path(temporary).parent / "tls.key",
                        exclude_doors=False,
                        migrate=False,
                        build_frontend=build_frontend,
                    )
                    if fails:
                        with self.assertRaisesRegex(LauncherError, "build failed"):
                            prod(project, **arguments)
                    else:
                        prod(project, **arguments)
                    if build_frontend:
                        npm.assert_called_once_with("npm")
                        build.assert_called_once_with(["npm", "run", "build"], project.frontend, timeout=1800)
                    else:
                        npm.assert_not_called()
                        build.assert_not_called()

                deployment_env = production_env(arguments["env_file"], "192.0.2.10", 443)
                env = {**deployment_env, "AWCENTER_MAIL_TRANSPORT": "disabled",
                       "EMAIL_HOST_USER": "", "EMAIL_HOST_PASSWORD": ""}
                expected = [
                    mock.call.django(project, ["check", "--deploy"], {
                        **deployment_env,
                        "AWCENTER_TLS_CERT_FILE": str(arguments["certificate_file"].resolve()),
                        "AWCENTER_TLS_KEY_FILE": str(arguments["private_key_file"].resolve()),
                    }, timeout=180),
                    mock.call.django(project, ["migrate", "--check"], env, timeout=180),
                ]
                if build_frontend:
                    expected.append(mock.call.build(["npm", "run", "build"], project.frontend, timeout=1800))
                if not fails:
                    expected.extend([
                        mock.call.django(project, ["collectstatic", "--clear", "--noinput"], env, timeout=180),
                        mock.call.django(project, ["verify_frontend_artifact"], env, timeout=180),
                    ])
                    backend_start.assert_called_once()
                    worker_start.assert_called_once()
                    self.assertEqual(backend_start.call_args.args[-1], env)
                    self.assertTrue(worker_start.call_args.kwargs["protect_credentials"])
                    self.assertEqual(worker_start.call_args.args[1], deployment_env)
                    self.assertTrue(worker_start.call_args.kwargs["include_doors_if_enabled"])
                    supervise.assert_called_once_with([mock.sentinel.backend, mock.sentinel.worker])
                else:
                    backend_start.assert_not_called()
                    worker_start.assert_not_called()
                    supervise.assert_not_called()
                self.assertEqual(events.mock_calls, expected)

    def test_production_can_exclude_doors_queue(self) -> None:
        """Production opt-out must leave the general worker on local queues."""

        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            external = Path(temporary).parent
            with (
                mock.patch("scripts.launcher.runtime.require_windows_production"),
                mock.patch("scripts.launcher.runtime.ensure_virtual_environment"),
                mock.patch("scripts.launcher.runtime.require_production_host"),
                mock.patch("scripts.launcher.runtime.require_port"),
                mock.patch("scripts.launcher.runtime.require_external_file"),
                mock.patch("scripts.launcher.runtime.validate_tls_identity"),
                mock.patch("scripts.launcher.runtime.django"),
                mock.patch("scripts.launcher.runtime.start_production_backend"),
                mock.patch(
                    "scripts.launcher.runtime.start_job_workers", return_value=[]
                ) as worker_start,
                mock.patch("scripts.launcher.runtime.supervise"),
            ):
                prod(
                    project,
                    host="192.0.2.10",
                    port=443,
                    env_file=external / "production.env",
                    certificate_file=external / "tls.crt",
                    private_key_file=external / "tls.key",
                    exclude_doors=True,
                    migrate=False,
                )

        worker_start.assert_called_once()
        self.assertFalse(worker_start.call_args.kwargs["include_doors_if_enabled"])

    def test_production_runtime_values_are_explicit(self) -> None:
        env_file = Path("C:/runtime/production.env")

        self.assertEqual(
            production_env(env_file, "192.0.2.10", 443),
            {
                "AWCENTER_ENV_FILE": str(env_file),
                "AWCENTER_DEPLOYMENT_MODE": "windows-native",
                "IPV4_ADDRESS": "192.0.2.10",
                "PORT": "443",
            },
        )
        self.assertEqual(production_url("192.0.2.10", 443), "https://192.0.2.10")
        with self.assertRaises(LauncherError):
            require_production_host("127.0.0.1")

    def test_production_tls_certificate_must_contain_selected_ip(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            certificate, private_key = write_test_certificate(
                Path(temporary), "192.0.2.10"
            )

            validate_tls_identity(certificate, private_key, "192.0.2.10")
            with self.assertRaises(LauncherError):
                validate_tls_identity(certificate, private_key, "192.0.2.11")

    def test_production_runtime_files_must_be_outside_the_repository(self) -> None:
        with (
            tempfile.TemporaryDirectory() as project_directory,
            tempfile.TemporaryDirectory() as external_directory,
        ):
            project = create_project(Path(project_directory))
            internal_file = project.root / "production.env"
            internal_file.write_text("DEBUG=False\n", encoding="utf-8")
            external_file = Path(external_directory) / "production.env"
            external_file.write_text("DEBUG=False\n", encoding="utf-8")

            require_external_file(project, external_file, "production environment")
            with self.assertRaises(LauncherError):
                require_external_file(project, internal_file, "production environment")

    def test_external_path_does_not_hide_a_symlink_from_validation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target.env"
            target.write_text("DEBUG=False\n", encoding="utf-8")
            link = root / "production.env"
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("This platform does not allow test symlink creation.")

            self.assertTrue(external_path(link).is_symlink())

    @mock.patch("scripts.launcher.runtime.run")
    @mock.patch("scripts.launcher.runtime.django")
    @mock.patch("scripts.launcher.runtime.ensure_virtual_environment")
    def test_backend_gate_includes_launcher_regressions(
        self, _environment: mock.Mock, django_mock: mock.Mock, run_mock: mock.Mock
    ) -> None:
        """The public test command must validate its own orchestration layer."""

        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            run_repository_tests(project, Scope(frontend=False))

        django_mock.assert_called_once_with(project, ["test"])
        command, cwd = run_mock.call_args.args
        self.assertEqual(command[:3], [project.python, "-m", "unittest"])
        self.assertEqual(command[3:], [
            "scripts.tests.launcher.test_launcher",
            "scripts.tests.launcher.test_launcher_jobs",
            "scripts.tests.release.test_release_metadata",
        ])
        self.assertEqual(cwd, project.root)


class PackagingTests(unittest.TestCase):
    """Validate deterministic source packaging and secret exclusions."""

    @mock.patch("scripts.launcher.packaging.git_paths")
    @mock.patch("scripts.launcher.offline_manifest.git_commit", return_value="abc123")
    def test_offline_package_includes_verifiable_manifest(
        self, _commit: mock.Mock, git_mock: mock.Mock
    ) -> None:
        """A transferred bundle must pass the same check used by offline setup."""
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            scope = Scope(frontend=False)
            wheels = project.root / "offline/wheels"
            wheels.mkdir(parents=True)
            (wheels / "demo-1-py3-none-any.whl").write_bytes(b"wheel")
            write_offline_manifest(project, scope, project.root / "offline")
            test_file = Path("backend/tests/users/test_profile.py")
            (project.root / test_file.parent).mkdir(parents=True)
            (project.root / test_file).touch()
            git_mock.return_value = [Path("requirements.txt"), Path("backend/manage.py"), test_file]

            output = project.root / "bundle.zip"
            package_offline(project, scope, project.root / "offline", output, include_packages=True)
            extracted = project.root / "extracted"
            with zipfile.ZipFile(output) as archive:
                self.assertIn("offline/manifest.json", archive.namelist())
                self.assertNotIn(test_file.as_posix(), archive.namelist())
                archive.extractall(extracted)

            verify_offline_manifest(project, scope, extracted / "offline")

    @mock.patch("scripts.launcher.packaging.git_paths")
    def test_offline_package_excludes_env_and_generated_state(self, git_mock: mock.Mock) -> None:
        """Tracked secrets and runtime state must still be excluded from a ZIP."""
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            create_sensitive_runtime_files(project)
            names_to_track = (
                "requirements.txt",
                "backend/manage.py",
                "frontend/package.json",
                ".env",
                ".runtime/state.txt",
                "backups/production.dump",
            )
            git_mock.return_value = [Path(name) for name in names_to_track]
            output = project.root / "bundle.zip"
            package_offline(project, Scope(), project.root / "offline", output, include_packages=False)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
        self.assertIn("backend/manage.py", names)
        self.assertNotIn(".env", names)
        self.assertNotIn(".runtime/state.txt", names)
        self.assertNotIn("backups/production.dump", names)

    def test_legacy_private_directories_are_excluded_but_python_packages_remain(self):
        from scripts.launcher.packaging import packageable

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ("_certificates", "_custom_templates", "_models", "_private_media", "_media"):
                asset = root / folder / "asset.txt"
                asset.parent.mkdir()
                asset.write_text("fixture")
                self.assertFalse(packageable(asset))
            for filename in ("__init__.py", "_helpers.py"):
                source = root / filename
                source.write_text("# source")
                self.assertTrue(packageable(source))

    @mock.patch("scripts.launcher.packaging.git_paths")
    def test_repository_parent_names_do_not_exclude_source(self, git_mock: mock.Mock) -> None:
        """A checkout under a user's backup folder still packages its own source."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "backup" / "checkout"
            root.mkdir(parents=True)
            project = create_project(root)
            git_mock.return_value = [Path("backend/manage.py"), Path("frontend/package.json")]
            output = root / "bundle.zip"

            package_offline(project, Scope(), root / "offline", output, include_packages=False)

            with zipfile.ZipFile(output) as archive:
                self.assertEqual(set(archive.namelist()), {"backend/manage.py", "frontend/package.json"})

    def test_zip_rejects_symlink_sources(self) -> None:
        """An untracked symlink cannot exfiltrate a file outside the repository."""

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            outside = root.parent / f"{root.name}-sensitive.txt"
            outside.write_text("sensitive", encoding="utf-8")
            link = root / "leak.txt"
            try:
                link.symlink_to(outside)
            except OSError as error:
                outside.unlink(missing_ok=True)
                if getattr(error, "winerror", None) == 1314:
                    self.skipTest("File symlink privilege unavailable; exercised by the POSIX launcher gate.")
                raise
            try:
                with self.assertRaises(LauncherError):
                    write_zip(
                        root / "bundle.zip",
                        [(link, Path("leak.txt"))],
                        allowed_roots=(root,),
                    )
            finally:
                outside.unlink(missing_ok=True)

    def test_zip_rejects_archive_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "safe.txt"
            source.write_text("safe", encoding="utf-8")
            with self.assertRaises(LauncherError):
                write_zip(
                    root / "bundle.zip",
                    [(source, Path("../escape.txt"))],
                    allowed_roots=(root,),
                )

    @mock.patch("scripts.launcher.offline_manifest.git_commit", return_value="abc123")
    def test_offline_manifest_detects_artifact_tampering(self, _commit: mock.Mock) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            (project.frontend / "package-lock.json").write_text("{}", encoding="utf-8")
            wheels = project.root / "offline/wheels"
            wheels.mkdir(parents=True)
            wheel = wheels / "demo-1-py3-none-any.whl"
            wheel.write_bytes(b"wheel")
            write_offline_manifest(project, Scope(), project.root / "offline")
            verify_offline_manifest(project, Scope(), project.root / "offline")
            wheel.write_bytes(b"tampered")
            with self.assertRaises(LauncherError):
                verify_offline_manifest(project, Scope(), project.root / "offline")


class GitPackagingTests(unittest.TestCase):
    """Exercise Git's actual filename serialization through the resulting ZIP."""

    def setUp(self) -> None:
        # A local fixture must not inherit runner-injected Git command-line config
        # or hooks; Windows environment restoration can drop empty config values.
        self.enterContext(mock.patch.dict(os.environ, {
            "GIT_CONFIG_COUNT": "0", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        }))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = create_project(Path(temporary.name))
        self._git("init", "--template=", "--quiet")
        self._git("config", "core.quotePath", "true")

    def _git(self, *arguments: str) -> None:
        subprocess.run(
            ["git", "-C", str(self.project.root), *arguments],
            check=True,
            capture_output=True,
        )

    def _assert_offline_preserves_filename(self, filename: str) -> None:
        source = self.project.backend / filename
        source.write_bytes(b"# tracked source\n")
        self._git("add", "--", "backend")
        output = self.project.root / "offline.zip"

        package_offline(
            self.project, Scope(), self.project.root / "offline", output, include_packages=False
        )

        with zipfile.ZipFile(output) as archive:
            self.assertIn(f"backend/{filename}", archive.namelist())
            self.assertEqual(archive.read(f"backend/{filename}"), b"# tracked source\n")

    def _assert_changes_preserve_filenames(self, filename: str) -> None:
        tracked = self.project.backend / filename
        tracked.write_bytes(b"# original source\n")
        self._git("add", "--", ".")
        self._git(
            "-c", "user.name=AW Center test", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Initial test source",
        )
        tracked.write_bytes(b"# changed source\n")
        untracked = self.project.frontend / filename
        untracked.write_bytes(b"# untracked source\n")
        output = self.project.root / "changes.zip"

        self.assertEqual(package_changes(self.project, output), output)

        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {f"backend/{filename}", f"frontend/{filename}"})
            self.assertEqual(archive.read(f"backend/{filename}"), b"# changed source\n")
            self.assertEqual(archive.read(f"frontend/{filename}"), b"# untracked source\n")

    def _write_files(self, names: tuple[str, ...]) -> None:
        for name in names:
            path = self.project.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"fixture: {name}\n".encode())

    def test_source_only_package_contains_all_tracked_repository_sections(self) -> None:
        names = (
            "launcher.py", "scripts/launcher/new_module.py", "AWCenter.cmd", "AWCenterManager.pyw",
            "AGENTS.md", ".github/workflows/ci.yml", ".gitignore", ".python-version",
            ".env.example", "backend/.env.example", "backend/core/migrations/0001_initial.py",
            "frontend/src/App.vue", "frontend/public/icon.svg", "frontend/package-lock.json",
            "package.json", "package-lock.json", "requirements.in", "docs/setup.md",
            "deploy/nginx/default.conf", "packaging/windows/manager.spec", "tools/build.sh",
            "new-source-directory/source.txt",
            "backend/tests/users/test_profile.py", "frontend/tests/e2e/login.spec.ts",
            "scripts/tests/manager/test_manager_sources.py",
        )
        self._write_files(names)
        self._git("add", "--", ".")
        # Include current working-tree edits, without requiring a commit first.
        (self.project.root / "docs/setup.md").write_bytes(b"updated documentation\n")
        output = self.project.root / "source.zip"

        package_offline(self.project, Scope(), self.project.root / "offline", output, include_packages=False)

        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), set(names) | {
                "backend/manage.py", "frontend/package.json", "requirements.txt",
            })
            self.assertEqual(archive.read("docs/setup.md"), b"updated documentation\n")

    def test_source_only_package_excludes_even_tracked_dependency_caches(self) -> None:
        excluded = (
            "offline/manifest.json", "offline/wheels/demo.whl", "offline/npm-cache/content",
            "wheels/demo.whl", "npm-cache/content", "node_modules/demo/index.js",
            ".venv/lib/python3.11/site-packages/demo.py", "vendor/demo.whl",
            "custom-dependencies/wheels/demo.whl", "custom-dependencies/npm-cache/content",
            "custom-dependencies/manifest.json",
        )
        self._write_files(excluded)
        self._git("add", "--", ".")
        output = self.project.root / "source.zip"

        package_offline(
            self.project, Scope(), self.project.root / "custom-dependencies", output,
            include_packages=False,
        )

        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {
                "backend/manage.py", "frontend/package.json", "requirements.txt",
            })

    def test_source_only_package_excludes_private_and_generated_tracked_files(self) -> None:
        excluded = (
            "backend/.env.production", "backend/.env.development", ".npmrc", ".pypirc",
            ".netrc", "server.crt", "server.cer", "server.der", "server.key",
            "backend/private_media/document.txt", "backend/static/built.js",
            "frontend/dist/built.js", "frontend/test-results/result.json",
            "frontend/playwright-report/index.html", ".playwright-cli/page.yml",
            "output/playwright/screenshot.png", ".aws/credentials", ".runtime/state.json",
            "frontend/.cache/mermaid/renderer.mjs", "backups/data.sqlite3",
        )
        self._write_files(excluded)
        self._git("add", "--", ".")
        output = self.project.root / "source.zip"

        package_offline(self.project, Scope(), self.project.root / "offline", output, include_packages=False)

        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {
                "backend/manage.py", "frontend/package.json", "requirements.txt",
            })

    def test_source_only_package_does_not_add_untracked_launcher_files(self) -> None:
        self._git("add", "--", ".")
        self._write_files(("scripts/launcher/local_credentials.json", "local-note.txt"))
        output = self.project.root / "source.zip"

        package_offline(self.project, Scope(), self.project.root / "offline", output, include_packages=False)

        with zipfile.ZipFile(output) as archive:
            self.assertNotIn("scripts/launcher/local_credentials.json", archive.namelist())
            self.assertNotIn("local-note.txt", archive.namelist())

    def test_source_only_package_keeps_explicit_scope_selection(self) -> None:
        self._git("add", "--", ".")
        output = self.project.root / "source.zip"

        package_offline(self.project, Scope(frontend=False), self.project.root / "offline", output, include_packages=False)

        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {"backend/manage.py", "requirements.txt"})

    def test_offline_package_preserves_unicode_filename(self) -> None:
        self._assert_offline_preserves_filename("Türkçe.py")

    @unittest.skipIf(sys.platform == "win32", "Windows filenames cannot contain newlines.")
    def test_offline_package_preserves_newline_filename(self) -> None:
        self._assert_offline_preserves_filename("line\nbreak.py")

    def test_changes_package_preserves_unicode_tracked_and_untracked_filenames(self) -> None:
        self._assert_changes_preserve_filenames("Türkçe.py")

    @unittest.skipIf(sys.platform == "win32", "Windows filenames cannot contain newlines.")
    def test_changes_package_preserves_newline_tracked_and_untracked_filenames(self) -> None:
        self._assert_changes_preserve_filenames("line\nbreak.py")


class CliTests(unittest.TestCase):
    """Validate the focused public command surface."""

    def test_required_commands_and_runtime_parameters_remain_available(self) -> None:
        """Local, packaging, and offline workflows keep their focused parameters."""
        parser = build_parser()
        development = parser.parse_args(["dev", "--backend-port", "8010", "--migrate"])
        package = parser.parse_args(["package-offline", "--ignore-packages"])
        prepare = parser.parse_args(["prepare-offline", "--skip-frontend"])
        self.assertEqual(development.backend_port, 8010)
        self.assertTrue(development.migrate)
        self.assertFalse(development.exclude_doors)
        self.assertTrue(parser.parse_args(["dev", "--exclude-doors"]).exclude_doors)
        self.assertTrue(package.ignore_packages)
        self.assertTrue(prepare.skip_frontend)

    def test_windows_production_exposes_doors_opt_out(self) -> None:
        """Production consumes enabled DOORS jobs unless explicitly excluded."""

        production = build_parser().parse_args(
            [
                "prod",
                "--env-file",
                "production.env",
                "--host",
                "192.0.2.10",
                "--tls-cert-file",
                "tls.crt",
                "--tls-key-file",
                "tls.key",
            ]
        )
        excluded = build_parser().parse_args(
            [
                "prod",
                "--env-file",
                "production.env",
                "--host",
                "192.0.2.10",
                "--tls-cert-file",
                "tls.crt",
                "--tls-key-file",
                "tls.key",
                "--exclude-doors",
            ]
        )

        self.assertFalse(production.build_frontend)
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            for enabled in (False, True):
                arguments = [
                    "prod", "--env-file", "production.env", "--host", "192.0.2.10",
                    "--tls-cert-file", "tls.crt", "--tls-key-file", "tls.key",
                ]
                if enabled:
                    arguments.append("--build-frontend")
                parsed = build_parser().parse_args(arguments)
                with mock.patch("scripts.launcher.cli.prod") as runtime:
                    prod_command(project, parsed)
                self.assertEqual(runtime.call_args.kwargs["build_frontend"], enabled)

        self.assertEqual(production.port, 443)
        self.assertFalse(production.exclude_doors)
        self.assertTrue(excluded.exclude_doors)

    def test_relative_paths_resolve_from_project_root(self) -> None:
        """Outputs should not depend on the shell's current working directory."""
        with tempfile.TemporaryDirectory() as temporary:
            project = create_project(Path(temporary))
            self.assertEqual(project_path(project, "offline"), (project.root / "offline").resolve())


if __name__ == "__main__":
    unittest.main()
