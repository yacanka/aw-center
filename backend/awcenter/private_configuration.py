"""Bounded, read-only JSON files outside the source checkout."""

import json
import os
from pathlib import Path
import stat

from django.conf import settings

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
MAX_CONFIGURATION_BYTES = 64 * 1024


class PrivateConfigurationError(ValueError):
    """Never expose the configured path, data or parser exception."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__("Private workflow configuration is unavailable or invalid.")


def read_private_json(setting_name):
    """Read an explicit external file; POSIX requires current owner and mode 0600.

    Windows operators must verify the file and parent NTFS ACLs separately.
    Duplicate keys and unsupported schema versions are rejected.
    """
    try:
        raw = _read_bytes(getattr(settings, setting_name, ""))
        if raw.startswith(b"\xef\xbb\xbf"):
            raise PrivateConfigurationError("invalid_encoding")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except PrivateConfigurationError:
        raise
    except FileNotFoundError:
        raise PrivateConfigurationError("file_not_found") from None
    except PermissionError:
        raise PrivateConfigurationError("access_denied") from None
    except UnicodeError:
        raise PrivateConfigurationError("invalid_encoding") from None
    except json.JSONDecodeError:
        raise PrivateConfigurationError("invalid_json") from None
    except (OSError, ValueError, TypeError, RuntimeError):
        raise PrivateConfigurationError("read_failed") from None
    if (
        not isinstance(value, dict)
        or type(value.get("schema_version")) is not int
        or value["schema_version"] != 1
    ):
        raise PrivateConfigurationError("invalid_schema_version")
    return value


def _read_bytes(configured):
    if not configured:
        raise PrivateConfigurationError("not_configured")
    path = Path(configured).expanduser()
    if not path.is_absolute():
        raise PrivateConfigurationError("relative_path")
    path = path.resolve(strict=True)
    if (
        _is_source_path(path)
        or path.is_relative_to(Path(settings.PRIVATE_MEDIA_ROOT).resolve())
    ):
        raise PrivateConfigurationError("blocked_location")
    if not stat.S_ISREG(path.stat().st_mode):
        raise PrivateConfigurationError("not_regular_file")
    with path.open("rb") as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode):
            raise PrivateConfigurationError("not_regular_file")
        if metadata.st_size > MAX_CONFIGURATION_BYTES:
            raise PrivateConfigurationError("file_too_large")
        if os.name == "posix" and (
            metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) & 0o077
        ):
            raise PrivateConfigurationError("unsafe_permissions")
        raw = stream.read(MAX_CONFIGURATION_BYTES + 1)
    if len(raw) > MAX_CONFIGURATION_BYTES:
        raise PrivateConfigurationError("file_too_large")
    return raw


def _is_source_path(path):
    if settings.AWCENTER_DEPLOYMENT_MODE != "container":
        return path.is_relative_to(REPOSITORY_ROOT)
    # Images flatten backend/ into BASE_DIR. Only the documented read-only asset
    # mount may sit beneath that source root; arbitrary template overrides cannot.
    source_root = Path(settings.BASE_DIR).resolve()
    asset_root = source_root / "document-templates"
    if Path(settings.CUSTOM_TEMPLATE_DIR).resolve() == asset_root and path.is_relative_to(asset_root):
        return False
    return path.is_relative_to(source_root)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PrivateConfigurationError("duplicate_json_keys")
        result[key] = value
    return result
