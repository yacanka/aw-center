"""Bounded, read-only JSON files outside the source checkout."""

from pathlib import Path

from django.conf import settings

from .private_json import PrivateConfigurationError as PrivateConfigurationError, read_private_json_file

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def read_private_json(setting_name):
    """Read an explicit external file; POSIX requires current owner and mode 0600.

    Windows operators must verify the file and parent NTFS ACLs separately.
    Duplicate keys and unsupported schema versions are rejected.
    """
    return read_private_json_file(getattr(settings, setting_name, ""), path_allowed=private_path_allowed)


def private_path_allowed(path):
    return not _is_source_path(path) and not path.is_relative_to(Path(settings.PRIVATE_MEDIA_ROOT).resolve())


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
