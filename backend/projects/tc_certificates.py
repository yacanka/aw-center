"""Optional TC certificate files selected by trusted project configuration."""

import os
from pathlib import Path
from stat import S_ISREG

from awcenter.private_json import PrivateConfigurationError, read_private_json_file


MAX_CERTIFICATE_BYTES = 20 * 1024 * 1024
PDF_SIGNATURE = b"%PDF-"


def configured_tc_certificates(configured, *, path_allowed=None):
    try:
        projects = read_private_json_file(configured, path_allowed=path_allowed).get("projects")
    except PrivateConfigurationError:
        return {}
    if not isinstance(projects, dict):
        return {}
    return {
        slug: path for slug, record in projects.items()
        if isinstance(record, dict) and isinstance(path := record.get("tc_certificate"), str)
    }


def has_tc_certificate(value, *, path_allowed=None):
    try:
        with _open_tc_certificate(value, path_allowed):
            return True
    except (OSError, ValueError, RuntimeError):
        return False


def read_tc_certificate(value, *, path_allowed=None):
    try:
        with _open_tc_certificate(value, path_allowed) as stream:
            contents = stream.read(MAX_CERTIFICATE_BYTES + 1)
            if len(contents) <= MAX_CERTIFICATE_BYTES and contents.startswith(PDF_SIGNATURE):
                return contents
    except (OSError, ValueError, RuntimeError):
        return None


def _open_tc_certificate(value, path_allowed):
    if not value or not value.isprintable():
        raise ValueError
    path = Path(value)
    if not path.is_absolute() or path.suffix.lower() != ".pdf":
        raise ValueError
    path = path.resolve(strict=True)
    if (path_allowed is not None and not path_allowed(path)) or not path.is_file():
        raise ValueError

    stream = path.open("rb")
    try:
        metadata = os.fstat(stream.fileno())
        if (not S_ISREG(metadata.st_mode) or metadata.st_size > MAX_CERTIFICATE_BYTES
                or stream.read(len(PDF_SIGNATURE)) != PDF_SIGNATURE):
            raise ValueError
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
