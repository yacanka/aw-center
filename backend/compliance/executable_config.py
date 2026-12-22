"""Data-only configuration shared by the Windows dashboard packager, API and reader."""

import re
import struct
import unicodedata
from base64 import b64decode, b64encode
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
from typing import BinaryIO


_TEMPLATE = b"\0AWCENTER:CertificationDashboard:template:v2\0"
_CONFIG = b"\0AWCENTER:CertificationDashboard:config:v1\0"
_CERTIFICATES = b"\0AWCENTER:CertificationDashboard:certificates:v1\0"
MAX_BUNDLE_BYTES = 64 * 1024 * 1024
_MAX_MANIFEST_BYTES = 16 * 1024
_PROJECT_SLUG = re.compile(r"[a-z0-9_-]{1,50}")
_COOKIE_MAGIC = b"MEI\014\013\012\013\016"
_COOKIE = struct.Struct("!8sIIII64s")
_MAX_PATH_BYTES = 4096 - len(_TEMPLATE) - len(_CONFIG) - 3
_INVALID_PATH = "Yerel bir sürücüde veya ağ paylaşımında .sqlite3, .sqlite veya .db dosyasının tam yolunu girin."
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])", re.I)
_HOST = re.compile(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*")


def _valid_segment(segment: str) -> bool:
    return (
        bool(segment) and not segment.endswith((".", " "))
        and not _RESERVED.fullmatch(segment.split(".", 1)[0].rstrip(" "))
        and not any(ch in '<>:"/|?*' or unicodedata.category(ch).startswith("C") for ch in segment)
        and len(segment.encode("utf-16-le")) <= 510
    )


def validate_database_path(value: str) -> str:
    """Validate Windows path syntax only. Never resolve, stat or open the supplied path."""
    if not isinstance(value, str) or not value or len(value) > _MAX_PATH_BYTES:
        raise ValueError(_INVALID_PATH)
    path = value.replace("/", "\\")
    if path.startswith("\\\\"):
        parts = path[2:].split("\\")
        if (len(parts) < 3 or not _HOST.fullmatch(parts[0])
                or parts[1].lower() in {"davwwwroot", "pipe", "mailslot", "ipc$"}):
            raise ValueError(_INVALID_PATH)
    elif re.match(r"^[A-Za-z]:\\", path):
        parts = path[3:].split("\\")
    else:
        raise ValueError(_INVALID_PATH)
    if not all(_valid_segment(part) for part in parts) or len(path.encode("utf-8")) > _MAX_PATH_BYTES:
        raise ValueError(_INVALID_PATH)
    if PureWindowsPath(path).suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
        raise ValueError(_INVALID_PATH)
    return path


def permitted_share(path: str, roots: tuple[str, ...]) -> bool:
    """Compare a validated UNC path to complete configured server/share components."""
    # DNS host is ASCII. Preserve the administrator's literal Unicode share name
    # instead of conflating distinct names through Unicode casefold expansion.
    server, share, *_ = path[2:].split("\\")
    requested = f"\\\\{server.lower()}\\{share.lower()}"
    return any(root.rstrip("\\").lower() == requested for root in roots)


def _check_template(stream: BinaryIO, marker_offset: int) -> None:
    """Check the PE header and the adjacent CPython 3.11 PyInstaller archive cookie."""
    if marker_offset < _COOKIE.size + 64:
        raise ValueError("Invalid dashboard template.")
    stream.seek(0)
    if stream.read(2) != b"MZ":
        raise ValueError("Invalid dashboard template.")
    stream.seek(60)
    pe_offset = int.from_bytes(stream.read(4), "little")
    if not 64 <= pe_offset < marker_offset - _COOKIE.size:
        raise ValueError("Invalid dashboard template.")
    stream.seek(pe_offset)
    if stream.read(4) != b"PE\0\0":
        raise ValueError("Invalid dashboard template.")
    stream.seek(marker_offset - _COOKIE.size)
    magic, size, toc, toc_size, version, _ = _COOKIE.unpack(stream.read(_COOKIE.size))
    if (magic != _COOKIE_MAGIC or version != 311 or size > marker_offset - pe_offset
            or not 0 < toc_size <= size - _COOKIE.size - toc):
        raise ValueError("Invalid dashboard template.")


def _has_marker(stream: BinaryIO, end: int) -> bool:
    if end < len(_TEMPLATE):
        return False
    stream.seek(end - len(_TEMPLATE))
    return stream.read(len(_TEMPLATE)) == _TEMPLATE


def mark_executable_template(executable: Path) -> None:
    """Stamp the trusted, unsigned onefile build once, before making it available to Django."""
    with executable.open("rb+") as stream:
        end = stream.seek(0, 2)
        marked = _has_marker(stream, end)
        _check_template(stream, end - len(_TEMPLATE) if marked else end)
        if not marked:
            stream.seek(end)
            stream.write(_TEMPLATE)


def template_size(stream: BinaryIO) -> int:
    """Verify the fixed build marker and return the length, rewinding for streaming."""
    end = stream.seek(0, 2)
    if not _has_marker(stream, end):
        raise ValueError("Invalid dashboard template.")
    _check_template(stream, end - len(_TEMPLATE))
    stream.seek(0)
    return end


def database_path_trailer(path: str, *, auto_open_network: bool = False) -> bytes:
    """Encode the validated path and the publisher's trusted-share decision."""
    payload = validate_database_path(path).encode("utf-8")
    return payload + len(payload).to_bytes(2, "big") + bytes([auto_open_network]) + _CONFIG


class CertificateBundleLimit(ValueError):
    pass


_IMAGE_ENTRY = re.compile(r"artwork:[a-z0-9_-]{1,50}:img-[a-f0-9]{28}")


def _valid_attachment(name, data):
    from orgs.project_catalog import is_project_image
    from projects.tc_certificates import MAX_CERTIFICATE_BYTES, PDF_SIGNATURE

    if _IMAGE_ENTRY.fullmatch(name):
        return is_project_image(data)
    return _PROJECT_SLUG.fullmatch(name) and len(data) <= MAX_CERTIFICATE_BYTES and data.startswith(PDF_SIGNATURE)


def certificate_trailer(certificates):
    """Encode PDF and namespaced WebP entries as ASCII to avoid PyInstaller cookie collisions."""
    encoded = []
    entries = {}
    total = 0
    for slug, data in certificates:
        if slug in entries or not _valid_attachment(slug, data):
            raise ValueError("Invalid dashboard certificate.")
        total += len(data)
        if total > MAX_BUNDLE_BYTES:
            raise CertificateBundleLimit
        encoded.append(b64encode(data))
        entries[slug] = [len(data), sha256(data).hexdigest()]
    if not entries:
        return ()
    manifest = json.dumps(entries, separators=(",", ":")).encode("ascii")
    if len(manifest) > _MAX_MANIFEST_BYTES:
        raise CertificateBundleLimit
    return (*encoded, manifest + f"{len(manifest):08x}".encode("ascii") + _CERTIFICATES)


def _read_certificates(stream, path_offset):
    from orgs.project_catalog import MAX_ARTWORK_BYTES
    from projects.tc_certificates import MAX_CERTIFICATE_BYTES, PDF_SIGNATURE

    invalid = "Invalid dashboard certificate bundle."
    footer_offset = path_offset - len(_CERTIFICATES) - 8
    if footer_offset < 0:
        raise ValueError(invalid)
    stream.seek(footer_offset)
    length = stream.read(8)
    if not re.fullmatch(b"[0-9a-f]{8}", length) or stream.read(len(_CERTIFICATES)) != _CERTIFICATES:
        raise ValueError(invalid)
    manifest_size = int(length, 16)
    if not 0 < manifest_size <= min(footer_offset, _MAX_MANIFEST_BYTES):
        raise ValueError(invalid)
    stream.seek(footer_offset - manifest_size)
    try:
        entries = json.loads(stream.read(manifest_size).decode("ascii"))
    except RecursionError as exc:
        raise ValueError(invalid) from exc
    if not isinstance(entries, dict) or not entries:
        raise ValueError(invalid)
    total = 0
    encoded_sizes = {}
    for slug, entry in entries.items():
        image = _IMAGE_ENTRY.fullmatch(slug)
        if not isinstance(entry, list) or len(entry) != 2 or not (image or _PROJECT_SLUG.fullmatch(slug)):
            raise ValueError(invalid)
        size, digest = entry
        limit = MAX_ARTWORK_BYTES if image else MAX_CERTIFICATE_BYTES
        if (type(size) is not int or not len(PDF_SIGNATURE) <= size <= limit
                or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)):
            raise ValueError(invalid)
        total += size
        encoded_sizes[slug] = 4 * ((size + 2) // 3)
    template_end = footer_offset - manifest_size - sum(encoded_sizes.values())
    if total > MAX_BUNDLE_BYTES or not _has_marker(stream, template_end):
        raise ValueError(invalid)
    _check_template(stream, template_end - len(_TEMPLATE))
    stream.seek(template_end)
    certificates = {}
    for slug, encoded_size in encoded_sizes.items():
        data = b64decode(stream.read(encoded_size), validate=True)
        if (len(data) != entries[slug][0] or not _valid_attachment(slug, data)
                or sha256(data).hexdigest() != entries[slug][1]):
            raise ValueError(invalid)
        certificates[slug] = data
    return certificates


def embedded_viewer_configuration(executable: Path) -> tuple[str, bool, dict[str, bytes]]:
    """Read the source locator and verified attachments without opening the database."""
    with executable.open("rb") as stream:
        end = stream.seek(0, 2)
        if end < len(_CONFIG) + 3:
            raise ValueError("Missing dashboard configuration.")
        stream.seek(end - len(_CONFIG) - 3)
        length = int.from_bytes(stream.read(2), "big")
        flag = stream.read(1)
        path_offset = end - len(_CONFIG) - 3 - length
        if (stream.read(len(_CONFIG)) != _CONFIG or not 0 < length <= _MAX_PATH_BYTES
                or flag not in (bytes([0]), bytes([1]))):
            raise ValueError("Missing dashboard configuration.")
        if path_offset < 0:
            raise ValueError("Invalid dashboard configuration.")
        stream.seek(path_offset)
        path = validate_database_path(stream.read(length).decode("utf-8"))
        if _has_marker(stream, path_offset):
            _check_template(stream, path_offset - len(_TEMPLATE))
            certificates = {}
        else:
            certificates = _read_certificates(stream, path_offset)
        return path, bool(flag[0]), certificates


def embedded_configuration(executable: Path) -> tuple[str, bool]:
    path, trusted, _ = embedded_viewer_configuration(executable)
    return path, trusted


def embedded_database_path(executable: Path) -> str:
    return embedded_configuration(executable)[0]
