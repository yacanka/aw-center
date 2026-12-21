"""Fail-closed system checks for supported production topologies."""

import os
import sys
from pathlib import Path
from urllib.parse import urlparse, urlsplit

from integrations.credential_keys import decode_master_key
from django.conf import settings
from django.db import OperationalError, ProgrammingError
from projects import configuration as project_configuration
from django.core.checks import Error, Tags, Warning, register
from django.http.request import validate_host

from awcenter.cache_policy import production_cache_is_valid
from awcenter.integration_configuration import has_doors_target
from awcenter.outbound_urls import normalize_outbound_base_url
from integrations.ai.config import configuration_status


PLACEHOLDER_SECRETS = {
    "",
    "change-me",
    "changeme",
    "replace-me",
    "your-secret-key",
}


@register(Tags.security, deploy=True)
def production_runtime_checks(app_configs, **kwargs):
    if settings.DEBUG:
        if settings.AWCENTER_DEPLOYMENT_MODE in {"windows-native", "container"}:
            return [Error("Production deployment requires DEBUG=False.", id="awcenter.E040")]
        return []
    errors = []
    deployment_mode = settings.AWCENTER_DEPLOYMENT_MODE
    database_engine = settings.DATABASES["default"]["ENGINE"]
    if deployment_mode == "windows-native":
        errors.extend(_windows_native_runtime_checks(database_engine))
    elif deployment_mode == "container":
        errors.extend(_container_runtime_checks(database_engine))
    else:
        errors.append(
            Error(
                "Production requires an explicit windows-native or container deployment mode.",
                id="awcenter.E030",
            )
        )
    normalized_secret = settings.SECRET_KEY.strip().casefold()
    if (
        len(settings.SECRET_KEY) < 50
        or normalized_secret in PLACEHOLDER_SECRETS
        or normalized_secret.startswith(("replace-", "aw-center-local-development-"))
    ):
        errors.append(Error("SECRET_KEY is missing or a placeholder.", id="awcenter.E003"))
    if not settings.SESSION_COOKIE_SECURE or not settings.CSRF_COOKIE_SECURE:
        errors.append(
            Error(
                "Production session and CSRF cookies must be Secure.",
                id="awcenter.E004",
            )
        )
    if settings.SESSION_COOKIE_SAMESITE not in {"Lax", "Strict"}:
        errors.append(
            Error(
                "The same-origin browser session requires SameSite=Lax or Strict.",
                id="awcenter.E005",
            )
        )
    if "*" in settings.ALLOWED_HOSTS:
        errors.append(
            Error("Production ALLOWED_HOSTS cannot contain a wildcard.", id="awcenter.E006")
        )
    if settings.STATIC_ROOT.resolve() == settings.BASE_DIR.resolve():
        errors.append(
            Error("STATIC_ROOT cannot be the backend source root.", id="awcenter.E008")
        )
    if settings.PRIVATE_MEDIA_ROOT.resolve().is_relative_to(settings.STATIC_ROOT.resolve()):
        errors.append(
            Error("Private artifacts cannot be stored under STATIC_ROOT.", id="awcenter.E009")
        )
    errors.extend(_frontend_capability_url_checks())
    errors.extend(_integration_checks())
    errors.extend(_retired_limit_warnings())
    return errors


def _retired_limit_warnings():
    """Report a previously stricter quota without applying or logging its value."""
    for key in (
        "AWCENTER_ABSOLUTE_MAX_UPLOAD_BYTES", "AWCENTER_MAX_DOCUMENT_UPLOAD_BYTES",
        "AWCENTER_MAX_IMAGE_UPLOAD_BYTES", "AWCENTER_MAX_MEDIA_UPLOAD_BYTES",
        "AWCENTER_MAX_ATTACHMENT_UPLOAD_BYTES", "AWCENTER_MAX_ARCHIVE_EXPANDED_BYTES",
        "AWCENTER_MAX_ARCHIVE_ENTRIES", "AWCENTER_MAX_COMPDOC_IMPORT_ROWS",
        "AWCENTER_MAX_COMPDOC_EXPORT_ROWS", "AWCENTER_MAX_PANEL_IMPORT_ROWS",
        "OUTLOOK_MAX_ATTACHMENTS", "JOB_JSON_MAX_INPUT_BYTES", "JOB_MAX_OUTPUT_BYTES",
    ):
        if key not in os.environ:
            continue
        try:
            if int(os.environ[key]) >= getattr(settings, key):
                continue
        except ValueError:
            pass
        yield Warning(
            f"{key} is now fixed in code. Review the previous limit before removing the setting.",
            id="awcenter.W001",
        )


def _windows_native_runtime_checks(database_engine):
    """Validate the current single-process Windows and SQLite production mode."""

    checks = []
    # The standalone launcher clears this entire tree before collecting assets.
    directories = (
        settings.REPOSITORY_DIR,
        settings.PRIVATE_MEDIA_ROOT,
        settings.MEDIA_ROOT, settings.CUSTOM_TEMPLATE_DIR,
        settings.CACHES["default"].get("LOCATION"),
    )
    files = (settings.ENV_FILE, *settings.DEPLOYMENT_TLS_FILES, settings.DATABASES["default"].get("NAME"))
    static = settings.STATIC_ROOT
    if any(path and (_is_within(path, static) or _is_within(static, path)) for path in directories) or any(
        path and _is_within(path, static) for path in files
    ):
        checks.append(Error(
            "STATIC_ROOT must be isolated from application source, configuration and persistent state.",
            id="awcenter.E042",
        ))
    if database_engine != "django.db.backends.sqlite3":
        checks.append(
            Error(
                "Windows-native production requires its isolated SQLite database.",
                id="awcenter.E001",
            )
        )
    else:
        database_path = Path(settings.DATABASES["default"]["NAME"])
        if (
            not database_path.is_absolute()
            or _is_within(database_path, settings.REPOSITORY_DIR)
            or settings.DATABASES["default"].get("CONN_MAX_AGE") != 0
        ):
            checks.append(
                Error(
                    "Windows production SQLite must be absolute, outside the repository, "
                    "and use DATABASE_CONN_MAX_AGE=0.",
                    id="awcenter.E031",
                )
            )
    if _is_within(settings.PRIVATE_MEDIA_ROOT, settings.REPOSITORY_DIR):
        checks.append(
            Error(
                "Windows production private artifacts must be outside the repository.",
                id="awcenter.E032",
            )
        )
    if not production_cache_is_valid(
        "windows-native", settings.CACHES["default"], settings.REPOSITORY_DIR
    ):
        checks.append(
            Error(
                "Windows production requires a shared file cache outside the repository.",
                id="awcenter.E035",
            )
        )
    for path, label in (
        (settings.STATIC_ROOT, "collected static"),
        (settings.MEDIA_ROOT, "media"),
        (settings.CUSTOM_TEMPLATE_DIR, "document templates"),
    ):
        if not Path(path).is_absolute() or _is_within(path, settings.REPOSITORY_DIR):
            checks.append(
                Error(
                    f"Windows production {label} must be outside the repository.",
                    id="awcenter.E036",
                )
            )
    if settings.TRUST_PROXY_HEADERS or settings.TRUSTED_PROXY_COUNT:
        checks.append(
            Error(
                "Direct-TLS Windows production must not trust proxy headers.",
                id="awcenter.E007",
            )
        )
    if sys.platform != "win32":
        checks.append(
            Error(
                "Windows-native production can run only on Windows.",
                id="awcenter.E033",
            )
        )
    return checks


def _container_runtime_checks(database_engine):
    """Retain the future PostgreSQL, Redis, and reverse-proxy contract."""

    checks = []
    if database_engine != "django.db.backends.postgresql":
        checks.append(
            Error(
                "Container production requires PostgreSQL for transaction and lease semantics.",
                id="awcenter.E001",
            )
        )
    if not production_cache_is_valid(
        "container", settings.CACHES["default"], settings.REPOSITORY_DIR
    ):
        checks.append(
            Error(
                "Container production requires a process-shared Redis cache.",
                id="awcenter.E002",
            )
        )
    if not settings.TRUST_PROXY_HEADERS or settings.TRUSTED_PROXY_COUNT < 1:
        checks.append(
            Error(
                "Container production requires explicit Nginx proxy-header trust.",
                id="awcenter.E007",
            )
        )
    return checks


def _is_within(path, directory):
    """Return whether one resolved path is inside another."""

    try:
        Path(path).resolve().relative_to(Path(directory).resolve())
    except ValueError:
        return False
    return True


def _frontend_capability_url_checks():
    checks = []
    for setting_name, expected_path, error_id in (
        ("FRONTEND_RESET_URL", "/app/login", "awcenter.E025"),
        ("FRONTEND_INVITATION_URL", "/app/invite", "awcenter.E026"),
    ):
        value = getattr(settings, setting_name, "")
        if _valid_frontend_capability_url(value, expected_path):
            continue
        checks.append(
            Error(
                f"{setting_name} must be a credential-free HTTPS URL for "
                f"{expected_path} on an ALLOWED_HOSTS origin, without query or fragment.",
                id=error_id,
            )
        )
    return checks


def _valid_frontend_capability_url(value, expected_path):
    if not isinstance(value, str) or not value or value != value.strip():
        return False
    if "?" in value or "#" in value:
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except (TypeError, ValueError):
        return False
    if (
        parsed.scheme.casefold() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path != expected_path
        or parsed.query
        or parsed.fragment
        or (port is not None and port < 1)
        or parsed.netloc.rsplit("@", 1)[-1].endswith(":")
    ):
        return False
    hostname = parsed.hostname.rstrip(".").casefold()
    validation_host = f"[{hostname}]" if ":" in hostname else hostname
    return validate_host(validation_host, settings.ALLOWED_HOSTS)


def _integration_checks():
    checks = []
    for url_name, code in (
        ("JIRA_URL", "awcenter.E010"),
        ("DOCPROOF_URL", "awcenter.E011"),
        ("TEAMCENTER_BASE_URL", "awcenter.E012"),
        ("NUMARATOR_BASE_URL", "awcenter.E027"),
    ):
        value = getattr(settings, url_name)
        if not value:
            continue
        try:
            normalize_outbound_base_url(value, require_https=True)
        except ValueError:
            checks.append(Error(f"{url_name} must be an HTTPS URL.", id=code))
    if settings.DOCPROOF_URL:
        certificate = settings.DOCPROOF_CERTIFICATE_FILE
        if certificate is not None and (
            not certificate.is_absolute() or not certificate.is_file()
        ):
            checks.append(
                Error("The configured DocProof CA file must be an available absolute path.",
                      id="awcenter.E039")
            )
        if (
            not settings.DOCPROOF_VERIFY_SSL
            and not (settings.DOCPROOF_CERTIFICATE_FILE and settings.DOCPROOF_CERTIFICATE_FILE.is_file())
        ):
            checks.append(
                Error(
                    "DocProof TLS verification cannot be disabled in production.",
                    id="awcenter.E020",
                )
            )
    if (
        settings.JIRA_URL and not settings.JIRA_VERIFY_SSL
        and not settings.JIRA_CERTIFICATE_FILE.is_file()
    ):
        checks.append(
            Error("JIRA TLS verification cannot be disabled in production.", id="awcenter.E037")
        )
    if (
        settings.TEAMCENTER_BASE_URL and settings.TEAMCENTER_VERIFY_SSL is False
        and not settings.TEAMCENTER_CERTIFICATE_FILE.is_file()
    ):
        checks.append(
            Error(
                "Teamcenter TLS verification cannot be disabled in production.",
                id="awcenter.E021",
            )
        )
    if settings.NUMARATOR_BASE_URL:
        try:
            formats = project_configuration.numarator_project_formats()
        except (OperationalError, ProgrammingError):
            formats = {}
        if not formats:
            checks.append(
                Error(
                    "Numarator requires migrated project tables and a project format mapping.",
                    id="awcenter.E028",
                )
            )
        if (
            settings.NUMARATOR_VERIFY_SSL is False
            and not settings.NUMARATOR_CERTIFICATE_FILE.is_file()
        ):
            checks.append(
                Error(
                    "Numarator TLS verification cannot be disabled in production.",
                    id="awcenter.E029",
                )
            )
    if has_doors_target() and sys.platform != "win32":
        checks.append(Error("DOORS worker execution requires Windows.", id="awcenter.E034"))
    if settings.JIRA_URL or settings.DOCPROOF_URL or settings.NUMARATOR_BASE_URL or settings.AI_API_URL:
        try:
            decode_master_key(settings.INTEGRATION_CREDENTIAL_ENCRYPTION_KEY)
        except ValueError:
            checks.append(Error(
                "Personal integrations require a valid INTEGRATION_CREDENTIAL_ENCRYPTION_KEY.",
                id="awcenter.E041",
            ))
    if configuration_status() == "invalid":
        checks.append(
            Error(
                "Central AI API requires a complete safe provider configuration and bounded limits.",
                id="awcenter.E038",
            )
        )
    if (
        settings.AWCENTER_MAIL_TRANSPORT == "django"
        and not settings.EMAIL_USE_TLS
        and not settings.EMAIL_USE_SSL
    ):
        checks.append(
            Error(
                "Production SMTP transport requires TLS or SSL.",
                id="awcenter.E024",
            )
        )
    return checks
