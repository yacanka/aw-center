"""Read only server-managed, project-bound certificate uploads."""

from hashlib import sha256
import os
from pathlib import Path
import re
from stat import S_ISREG

MAX_CERTIFICATE_BYTES = 20 * 1024 * 1024
PDF_SIGNATURE = b"%PDF-"


def _certificate_path(project):
    # The offline reader shares the size limit and signature without importing Django.
    from django.conf import settings

    certificate = getattr(project, "certificate", None)
    if certificate is None or not len(PDF_SIGNATURE) <= certificate.size <= MAX_CERTIFICATE_BYTES:
        return None
    if not re.fullmatch(rf"project-certificates/{project.pk}/[0-9a-f]{{32}}\.pdf", certificate.storage_key):
        return None
    root = Path(settings.PRIVATE_MEDIA_ROOT).resolve(strict=True)
    path = root / certificate.storage_key
    # Reject symlinks and junctions even when they lead to a different project under the same root.
    if path.resolve(strict=True) != path:
        return None
    return path


def _matches_file(metadata, certificate):
    return S_ISREG(metadata.st_mode) and metadata.st_size == certificate.size


def has_project_certificate(project):
    """Check availability without reading PDF bodies on the project list."""
    try:
        path = _certificate_path(project)
        return path is not None and _matches_file(path.stat(), project.certificate)
    except (OSError, ValueError, RuntimeError):
        return False


def read_project_certificate(project):
    """Verify size, signature and digest before download or offline embedding."""
    try:
        path = _certificate_path(project)
        if path is None:
            return None
        certificate = project.certificate
        with path.open("rb") as stream:
            if not _matches_file(os.fstat(stream.fileno()), certificate):
                return None
            contents = stream.read(certificate.size + 1)
        if (len(contents) == certificate.size and contents.startswith(PDF_SIGNATURE)
                and sha256(contents).hexdigest() == certificate.sha256):
            return contents
    except (OSError, ValueError, RuntimeError):
        return None
    return None
