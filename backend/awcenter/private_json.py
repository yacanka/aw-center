"""Bounded private JSON reader shared by Django and the standalone viewer."""

import json
import os
from pathlib import Path
import stat


MAX_CONFIGURATION_BYTES = 64 * 1024


class PrivateConfigurationError(ValueError):
    """Never expose the configured path, data or parser exception."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__("Private workflow configuration is unavailable or invalid.")


def read_private_json_file(configured, *, path_allowed=None):
    """Read an absolute file with schema version 1 and private POSIX permissions."""
    try:
        raw = _read_bytes(configured, path_allowed)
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


def _read_bytes(configured, path_allowed):
    if not configured:
        raise PrivateConfigurationError("not_configured")
    path = Path(configured).expanduser()
    if not path.is_absolute():
        raise PrivateConfigurationError("relative_path")
    path = path.resolve(strict=True)
    if path_allowed is not None and not path_allowed(path):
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


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PrivateConfigurationError("duplicate_json_keys")
        result[key] = value
    return result
