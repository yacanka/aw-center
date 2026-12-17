import json
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import environ
from cryptography.fernet import Fernet
from django.core.cache.backends.filebased import FileBasedCache
from django.test import SimpleTestCase

from awcenter.settings import load_environment_files


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def read_env_values(path):
    """Read the simple KEY=VALUE shape used by committed env templates."""
    values = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator:
            raise AssertionError(f"invalid env template line: {raw_line}")
        if key in values:
            raise AssertionError(f"duplicate env template key: {key}")
        values[key] = value
    return values


class EnvironmentFilePrecedenceTests(SimpleTestCase):
    """Protect OS environment values from dotenv profile replacement."""

    def test_selected_profile_overrides_base_file_but_not_process_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            base_dir = Path(directory)
            (base_dir / ".env").write_text(
                "AWCENTER_ENV_FILE=.env.production\n"
                "FROM_PROFILE=base\n"
                "PROCESS_VALUE=base\n",
                encoding="utf-8",
            )
            (base_dir / ".env.production").write_text(
                "FROM_PROFILE=production\n"
                "PROCESS_VALUE=profile\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"PROCESS_VALUE": "process"}, clear=True):
                selected = load_environment_files(environ.Env(), base_dir)

                self.assertEqual(selected, base_dir / ".env.production")
                self.assertEqual(os.environ["FROM_PROFILE"], "production")
                self.assertEqual(os.environ["PROCESS_VALUE"], "process")

    def test_os_selected_profile_keeps_process_environment_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            base_dir = Path(directory)
            (base_dir / "custom.env").write_text(
                "PROCESS_VALUE=profile\nPROFILE_ONLY=value\n",
                encoding="utf-8",
            )
            process_environment = {
                "AWCENTER_ENV_FILE": "custom.env",
                "PROCESS_VALUE": "process",
            }
            with patch.dict(os.environ, process_environment, clear=True):
                selected = load_environment_files(environ.Env(), base_dir)

                self.assertEqual(selected, base_dir / "custom.env")
                self.assertEqual(os.environ["PROCESS_VALUE"], "process")
                self.assertEqual(os.environ["PROFILE_ONLY"], "value")

    def test_external_profile_selected_by_pointer_preserves_process_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            base_dir = Path(directory) / "backend"
            base_dir.mkdir()
            external = Path(directory) / "private profile.env"
            external.write_text("FROM_PRIVATE=private\nPROCESS_VALUE=file\n", encoding="utf-8")
            (base_dir / ".env").write_text(
                f'AWCENTER_ENV_FILE="{external.as_posix()}"\n', encoding="utf-8"
            )
            with patch.dict(os.environ, {"PROCESS_VALUE": "process"}, clear=True):
                selected = load_environment_files(environ.Env(), base_dir)

                self.assertEqual(selected, external)
                self.assertEqual(os.environ["FROM_PRIVATE"], "private")
                self.assertEqual(os.environ["PROCESS_VALUE"], "process")


class ExplicitKeyStartupTests(SimpleTestCase):
    """Exercise fresh settings imports without inheriting this machine's credentials."""

    def load_settings(self, values, *, overrides=None):
        script = """
import hashlib
import json
from django.core.exceptions import ImproperlyConfigured
try:
    from awcenter import settings
except ImproperlyConfigured as error:
    print(str(error))
    raise SystemExit(1)
print(json.dumps({
    'secret_digest': hashlib.sha256(settings.SECRET_KEY.encode()).hexdigest(),
    'integration_key_digest': hashlib.sha256(settings.INTEGRATION_CREDENTIAL_ENCRYPTION_KEY.encode()).hexdigest(),
    'docproof_ca': str(settings.DOCPROOF_CERTIFICATE_FILE) if settings.DOCPROOF_CERTIFICATE_FILE else None,
    'dcc_policy': settings.GOKBEY_DCC_POLICY_FILE,
    'project_configuration': settings.PROJECT_CONFIGURATION_FILE,
    'ddf_policy': settings.DDF_ASSESSMENT_POLICY_FILE,
    'database': settings.DATABASES['default']['NAME'],
    'artifacts': str(settings.PRIVATE_MEDIA_ROOT),
}))
"""
        with tempfile.TemporaryDirectory() as directory:
            external = Path(directory) / "private.env"
            external.write_text(values, encoding="utf-8")
            environment = {
                name: value for name, value in os.environ.items()
                if name in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME"}
            }
            environment["AWCENTER_ENV_FILE"] = str(external)
            environment.update(overrides or {})
            return subprocess.run(
                [sys.executable, "-c", script], cwd=REPOSITORY_ROOT / "backend",
                env=environment, capture_output=True, text=True, check=False,
            )

    def test_ca_and_policy_paths_are_explicit_and_process_values_take_precedence(self):
        initial = self.load_settings("DEBUG=True\nSECRET_KEY=synthetic-startup-secret\n")
        self.assertEqual(initial.returncode, 0, initial.stderr)
        self.assertIsNone(json.loads(initial.stdout)["docproof_ca"])
        self.assertEqual(json.loads(initial.stdout)["dcc_policy"], "")
        result = self.load_settings(
            "SECRET_KEY=synthetic-startup-secret\nDOCPROOF_CERTIFICATE_FILE=/private/file-ca.pem\n"
            "GOKBEY_DCC_POLICY_FILE=/private/file-policy.json\n",
            overrides={"DOCPROOF_CERTIFICATE_FILE": "/private/process-ca.pem",
                       "GOKBEY_DCC_POLICY_FILE": "/private/process-policy.json"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["docproof_ca"], str(Path("/private/process-ca.pem")))
        self.assertEqual(json.loads(result.stdout)["dcc_policy"], "/private/process-policy.json")

    def test_workflow_paths_preserve_process_precedence_and_restart_stability(self):
        values = ("SECRET_KEY=synthetic-startup-secret\n"
                  "PROJECT_CONFIGURATION_FILE=/private/env-projects.json\n"
                  "DDF_ASSESSMENT_POLICY_FILE=/private/env-ddf.json\n")
        overrides = {"PROJECT_CONFIGURATION_FILE": "/private/process-projects.json",
                     "DDF_ASSESSMENT_POLICY_FILE": "/private/process-ddf.json"}
        first = self.load_settings(values, overrides=overrides)
        second = self.load_settings(values, overrides=overrides)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(first.stdout), json.loads(second.stdout))
        self.assertEqual(json.loads(first.stdout)["project_configuration"], overrides["PROJECT_CONFIGURATION_FILE"])
        self.assertEqual(json.loads(first.stdout)["ddf_policy"], overrides["DDF_ASSESSMENT_POLICY_FILE"])

    def test_missing_or_blank_secret_stops_startup_even_in_debug(self):
        for entry in ("", "SECRET_KEY=\n", "SECRET_KEY='   '\n"):
            with self.subTest(entry=entry):
                result = self.load_settings("DEBUG=True\n" + entry)
                self.assertEqual(result.returncode, 1)
                self.assertIn("SECRET_KEY", result.stdout)
                self.assertEqual(result.stderr, "")

    def test_jira_requires_an_explicit_valid_key_before_startup(self):
        for debug in ("True", "False"):
            for key in ("", "not-a-fernet-key", "non-ascii-ş"):
                with self.subTest(debug=debug, key=key):
                    result = self.load_settings(
                        f"DEBUG={debug}\nSECRET_KEY=synthetic-startup-secret\n"
                        f"JIRA_URL=https://jira.example.test\nINTEGRATION_CREDENTIAL_ENCRYPTION_KEY={key}\n"
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("INTEGRATION_CREDENTIAL_ENCRYPTION_KEY", result.stdout)
                    if key:
                        self.assertNotIn(key, result.stdout + result.stderr)
                    self.assertEqual(result.stderr, "")

    def test_jira_without_url_does_not_require_an_encryption_key(self):
        result = self.load_settings(
            "DEBUG=True\nSECRET_KEY=synthetic-startup-secret\nJIRA_URL=\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_retired_jira_key_does_not_enable_jira(self):
        key = Fernet.generate_key().decode("ascii")
        result = self.load_settings(
            "DEBUG=True\nSECRET_KEY=synthetic-startup-secret\nJIRA_URL=https://jira.example.test\n"
            f"JIRA_SESSION_ENCRYPTION_KEY={key}\n"
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("INTEGRATION_CREDENTIAL_ENCRYPTION_KEY", result.stdout)
        self.assertNotIn(key, result.stdout + result.stderr)

    def test_private_configuration_is_stable_and_keeps_data_paths(self):
        key = Fernet.generate_key().decode("ascii")
        values = (
            "DEBUG=True\nSECRET_KEY=synthetic-startup-secret\nJIRA_URL=https://jira.example.test\n"
            f"INTEGRATION_CREDENTIAL_ENCRYPTION_KEY={key}\n"
            "DATABASE_URL=sqlite:///unchanged.sqlite3\nPRIVATE_MEDIA_ROOT=unchanged-private\n"
        )
        first = self.load_settings(values)
        second = self.load_settings(values)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(first.stdout), json.loads(second.stdout))
        resolved = json.loads(first.stdout)
        self.assertEqual(resolved["database"], "unchanged.sqlite3")
        self.assertEqual(Path(resolved["artifacts"]), REPOSITORY_ROOT / "backend/unchanged-private")
        overridden = self.load_settings(values, overrides={"SECRET_KEY": "synthetic-process-secret"})
        self.assertEqual(overridden.returncode, 0, overridden.stderr)
        self.assertNotEqual(json.loads(overridden.stdout)["secret_digest"], resolved["secret_digest"])


def template_settings(name, **overrides):
    """Resolve the real template without importing local credentials or cached settings."""
    environment = {
        "AWCENTER_ENV_FILE": str(REPOSITORY_ROOT / "backend" / name),
        "SECRET_KEY": "synthetic-template-test-key",
        "AWCENTER_DEPLOYMENT_MODE": "windows-native" if name == ".env.production" else "development",
        **overrides,
    }
    with patch.dict(os.environ, environment, clear=True):
        return runpy.run_path(str(Path(__file__).with_name("settings.py")))


class DevelopmentEnvironmentTemplateTests(SimpleTestCase):
    """Keep the committed local profile safe and explicit."""

    def test_example_is_self_contained_for_local_and_offline_setup(self):
        example = read_env_values(REPOSITORY_ROOT / "backend/.env.example")

        self.assertNotIn("DEBUG", example)
        self.assertNotIn("AWCENTER_DEPLOYMENT_MODE", example)
        self.assertTrue(example["DATABASE_URL"].startswith("sqlite:///"))
        self.assertNotIn("AWCENTER_ENV_FILE", example)
        self.assertNotIn("SECRET_KEY", example)

    def test_development_templates_are_local_only_and_secret_free(self):
        templates = (
            REPOSITORY_ROOT / "backend/.env.example",
            REPOSITORY_ROOT / "backend/.env.development",
        )
        for template in templates:
            with self.subTest(template=template.name):
                self.assert_local_template_is_safe(read_env_values(template))
                resolved = template_settings(template.name)
                self.assertEqual(resolved["DATABASES"]["default"]["CONN_MAX_AGE"], 0)
                self.assertEqual(resolved["CACHE_DIRECTORY_VALUE"], "")
                self.assertFalse(resolved["TRUST_PROXY_HEADERS"])
                self.assertFalse(resolved["SESSION_COOKIE_SECURE"])
                self.assertFalse(resolved["CSRF_COOKIE_SECURE"])
                self.assertTrue(resolved["DOCPROOF_VERIFY_SSL"])
                self.assertTrue(resolved["NUMARATOR_VERIFY_SSL"])
                self.assertCountEqual(resolved["ALLOWED_HOSTS"], ["localhost", "127.0.0.1"])
                self.assertEqual(resolved["AWCENTER_MAIL_TRANSPORT"], "disabled")
                self.assertIsNone(resolved["AI_API_URL"])

    def test_local_ports_drive_browser_origins_and_links(self):
        resolved = template_settings(".env.example", DEV_FRONTEND_PORT="5180", PORT="8001")
        origins = [
            f"http://{host}:{port}"
            for host in ("localhost", "127.0.0.1")
            for port in (5180, 8001)
        ]
        self.assertCountEqual(resolved["CSRF_TRUSTED_ORIGINS"], origins)
        self.assertCountEqual(resolved["CORS_ALLOWED_ORIGINS"], origins)
        self.assertEqual(resolved["FRONTEND_RESET_URL"], "http://localhost:5180/app/login")
        self.assertEqual(resolved["FRONTEND_INVITATION_URL"], "http://localhost:5180/app/invite")

    def test_postgres_keeps_its_own_connection_lifetime(self):
        resolved = template_settings(".env.example", DATABASE_URL="postgres://localhost/awcenter")
        self.assertEqual(resolved["DATABASES"]["default"]["CONN_MAX_AGE"], 60)

    def assert_local_template_is_safe(self, values):
        self.assertNotIn("DEBUG", values)
        self.assertNotIn("AWCENTER_DEPLOYMENT_MODE", values)
        self.assertTrue(values["DATABASE_URL"].startswith("sqlite:///"))
        for feature in (
            "DOCPROOF_URL",
            "DOORS_EXECUTABLE",
            "DOORS_DATABASE",
            "JIRA_URL",
            "NUMARATOR_BASE_URL",
            "TEAMCENTER_BASE_URL",
        ):
            self.assertEqual(values[feature], "")
        for credential in (
            "DOCPROOF_USERNAME",
            "DOCPROOF_PASSWORD",
            "INTEGRATION_CREDENTIAL_ENCRYPTION_KEY",
            "NUMARATOR_API_KEY",
            "TEAMCENTER_USERNAME",
            "TEAMCENTER_PASSWORD",
            "TEAMCENTER_JSESSIONID",
            "TEAMCENTER_XSRF_TOKEN",
            "TEAMCENTER_CSRF_TOKEN",
        ):
            self.assertEqual(values.get(credential, ""), "")
        self.assertNotIn("SECRET_KEY", values)
        self.assertNotIn("USE_X_FORWARDED_HOST", values)


class WindowsProductionEnvironmentTemplateTests(SimpleTestCase):
    """Keep the tracked production example aligned with the native runtime."""

    def test_template_uses_isolated_sqlite_shared_file_cache_and_doors_worker(self):
        values = read_env_values(REPOSITORY_ROOT / "backend/.env.production")

        for key in ("DEBUG", "AWCENTER_DEPLOYMENT_MODE", "CACHE_DIRECTORY", "MEDIA_ROOT", "STATIC_ROOT"):
            self.assertNotIn(key, values)
        self.assertTrue(values["DATABASE_URL"].startswith("sqlite:///C:/Users/"))
        self.assertIn("/assets/sets/", values["MODEL_RUNTIME_DIR"])
        self.assertIn("/assets/sets/", values["CUSTOM_TEMPLATE_DIR"])
        resolved = template_settings(".env.production")
        database = resolved["DATABASES"]["default"]
        self.assertEqual(database["CONN_MAX_AGE"], 0)
        self.assertEqual(database["OPTIONS"]["timeout"], 30)
        self.assertEqual(resolved["CACHE_URL"], "")
        self.assertEqual(
            resolved["DEFAULT_CACHE"]["BACKEND"], "django.core.cache.backends.filebased.FileBasedCache"
        )
        self.assertFalse(resolved["TRUST_PROXY_HEADERS"])
        self.assertEqual(resolved["TRUSTED_PROXY_COUNT"], 0)
        self.assertTrue(resolved["SESSION_COOKIE_SECURE"])
        self.assertTrue(resolved["CSRF_COOKIE_SECURE"])
        self.assertTrue(resolved["SECURE_SSL_REDIRECT"])
        self.assertEqual(resolved["JOB_JSON_MAX_INPUT_BYTES"], 1048576)
        self.assertEqual(resolved["DOORS_RESULT_MODE"], "application_result")
        state = Path(database["NAME"]).parent
        self.assertEqual(Path(resolved["CACHE_DIRECTORY_VALUE"]), state / "cache")
        self.assertEqual(resolved["STATIC_ROOT"], state / "staticfiles")
        self.assertEqual(resolved["MEDIA_ROOT"], state / "media")

    def test_native_links_and_hosts_follow_the_launcher_address(self):
        for port, suffix in (("443", ""), ("8443", ":8443")):
            with self.subTest(port=port):
                resolved = template_settings(".env.production", IPV4_ADDRESS="192.0.2.21", PORT=port)
                origin = "https://192.0.2.21" + suffix
                self.assertEqual(resolved["ALLOWED_HOSTS"], ["192.0.2.21"])
                self.assertEqual(resolved["CSRF_TRUSTED_ORIGINS"], [origin])
                self.assertEqual(resolved["FRONTEND_RESET_URL"], origin + "/app/login")
                self.assertEqual(resolved["FRONTEND_INVITATION_URL"], origin + "/app/invite")

    def test_profile_and_constants_ignore_legacy_overrides(self):
        resolved = template_settings(
            ".env.production", ALLOWED_HOSTS="*", DEBUG="True", JIRA_VERIFY_SSL="False",
            CSRF_TRUSTED_ORIGINS="https://office.example.test", SESSION_COOKIE_SECURE="False",
            FRONTEND_RESET_URL="https://office.example.test/app/login",
            DATABASE_CONN_MAX_AGE="15", JOB_JSON_MAX_INPUT_BYTES="4096",
            JOB_LEASE_SECONDS="1", JOB_ARTIFACT_RETENTION_DAYS="12", DOORS_RESULT_MODE="file",
        )
        self.assertFalse(resolved["DEBUG"])
        self.assertTrue(resolved["JIRA_VERIFY_SSL"])
        self.assertTrue(resolved["SESSION_COOKIE_SECURE"])
        self.assertEqual(resolved["ALLOWED_HOSTS"], ["192.0.2.10"])
        self.assertEqual(resolved["CSRF_TRUSTED_ORIGINS"], ["https://192.0.2.10"])
        self.assertEqual(resolved["FRONTEND_RESET_URL"], "https://192.0.2.10/app/login")
        self.assertEqual(resolved["DATABASES"]["default"]["CONN_MAX_AGE"], 0)
        self.assertEqual(resolved["JOB_JSON_MAX_INPUT_BYTES"], 1048576)
        self.assertEqual(resolved["JOB_LEASE_SECONDS"], 60)
        self.assertEqual(resolved["JOB_ARTIFACT_RETENTION_DAYS"], 12)
        self.assertEqual(resolved["DOORS_RESULT_MODE"], "file")

    def test_container_uses_external_origin_and_proxy(self):
        resolved = template_settings(".env.example", AWCENTER_DEPLOYMENT_MODE="container",
                                     AWCENTER_HOST="office.example.test", CACHE_URL="redis://redis/1")
        self.assertFalse(resolved["DEBUG"])
        self.assertEqual(resolved["FRONTEND_RESET_URL"], "https://office.example.test/app/login")
        self.assertEqual(resolved["TRUSTED_PROXY_COUNT"], 1)
        self.assertTrue(resolved["TRUST_PROXY_HEADERS"])
        self.assertEqual(resolved["DEFAULT_CACHE"]["LOCATION"], "redis://redis/1")

    def test_conflicting_legacy_static_path_stops_before_cleanup(self):
        from django.core.exceptions import ImproperlyConfigured

        with self.assertRaisesRegex(ImproperlyConfigured, "STATIC_ROOT"):
            template_settings(".env.production", STATIC_ROOT="unrelated")

    def test_asset_paths_follow_the_selected_directories(self):
        resolved = template_settings(
            ".env.production", MODEL_RUNTIME_DIR="models", CUSTOM_TEMPLATE_DIR="templates"
        )
        models = resolved["MODEL_RUNTIME_DIR"]
        self.assertEqual(resolved["WORD_TRANSLATION_TR_EN_MODEL"], models / "opus-mt-tr-en")
        self.assertEqual(resolved["WORD_TRANSLATION_EN_TR_MODEL"], models / "opus-mt-en-tr")
        self.assertEqual(resolved["WORD_ANALYZER_BI_MODEL"], models / "paraphrase-multilingual")
        self.assertEqual(resolved["WORD_ANALYZER_CROSS_MODEL"], models / "ms-marco-cross-encoder")
        self.assertEqual(
            resolved["COVER_PAGE_TEMPLATE_PATH"], resolved["CUSTOM_TEMPLATE_DIR"] / "cover_page_template.docx"
        )
        self.assertEqual(resolved["FRONTEND_DIST_DIR"], REPOSITORY_ROOT / "frontend/dist")

    def test_file_cache_state_is_visible_to_separate_cache_instances(self):
        with tempfile.TemporaryDirectory() as directory:
            web_cache = FileBasedCache(directory, {})
            worker_cache = FileBasedCache(directory, {})

            web_cache.set("ephemeral-session", "encrypted-value", timeout=60)

            self.assertEqual(worker_cache.get("ephemeral-session"), "encrypted-value")


class ProfileBoundaryTests(SimpleTestCase):
    def test_file_cannot_select_development_or_supply_process_only_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "external.env"
            profile.write_text(
                "DEBUG=True\nAWCENTER_DEPLOYMENT_MODE=development\n"
                "AWCENTER_NOTIFICATION_READY_FILE=unexpected\nCACHE_URL=redis://unexpected\n"
                "DB_OLD_URL=sqlite:///legacy.sqlite3\n", encoding="utf-8"
            )
            with patch.dict(os.environ, {"SECRET_KEY": "test", "AWCENTER_ENV_FILE": str(profile)}, clear=True):
                result = runpy.run_path(str(Path(__file__).with_name("settings.py")))
                self.assertFalse(result["DEBUG"])
                self.assertEqual(result["AWCENTER_DEPLOYMENT_MODE"], "windows-native")
                self.assertFalse(result["_PROCESS_ONLY"].intersection(os.environ))
                self.assertNotIn("db_old", result["DATABASES"])

    def test_old_database_is_only_available_to_the_import_command(self):
        source = {"DB_OLD_URL": "sqlite:///legacy.sqlite3"}
        self.assertNotIn("db_old", template_settings(".env.example", **source)["DATABASES"])
        with patch.object(sys, "argv", ["manage.py", "copy_users"]):
            result = template_settings(".env.example", **source)
        self.assertEqual(result["DATABASES"]["db_old"]["NAME"], "legacy.sqlite3")

    def test_local_origins_use_actual_host_and_only_the_selected_ports(self):
        result = template_settings(".env.example", IPV4_ADDRESS="192.0.2.22", PORT="8021",
                                   DEV_BACKEND_PORT="9000", DEV_FRONTEND_PORT="5199",
                                   ALLOW_ALL_DEBUG_HOSTS="True", CORS_ALLOWED_ORIGIN_REGEXES=".*")
        self.assertEqual(result["CORS_ALLOWED_ORIGIN_REGEXES"], [])
        self.assertNotIn("*", result["ALLOWED_HOSTS"])
        self.assertIn("http://192.0.2.22:8021", result["CORS_ALLOWED_ORIGINS"])
        self.assertNotIn("http://192.0.2.22:9000", result["CSRF_TRUSTED_ORIGINS"])
        self.assertEqual(result["FRONTEND_INVITATION_URL"], "http://192.0.2.22:5199/app/invite")

    def test_private_project_fields_are_validated_and_not_exposed(self):
        from projects.configuration import dashboard_shares, load_project_configuration, numarator_project_formats

        data = {
            "schema_version": 1,
            "cover_pages": {"match_text": "A", "match_label": "B", "default_label": "C"},
            "projects": {
                "hys": {"jira_component": "Sample", "numarator_formats": ["CP", "CP", "CP_2"]},
                "ozgur": {"numarator_formats": "COVER_PAGE"},
                "bad": {"numarator_formats": ["OK", "invalid code"]},
            },
            "dashboard_shares": [r"\\server\approved"],
        }
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "private.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            path.chmod(0o600)
            with self.settings(PROJECT_CONFIGURATION_FILE=str(path)):
                self.assertEqual(numarator_project_formats(), {"hys": ["CP", "CP_2"], "ozgur": ["COVER_PAGE"]})
                self.assertEqual(dashboard_shares(), (r"\\server\approved",))
                catalog = load_project_configuration({"hys", "ozgur"})
                self.assertNotIn("dashboard_shares", catalog)
                self.assertEqual(catalog["projects"], {"hys": {"jira_component": "Sample"}})
                data["dashboard_shares"] = ["invalid"]
                path.write_text(json.dumps(data), encoding="utf-8")
                self.assertEqual(dashboard_shares(), ())
                path.write_text("{}", encoding="utf-8")
                self.assertEqual(numarator_project_formats(), {})
