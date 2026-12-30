"""Strict parsers for bounded, line-oriented DOORS read operations."""

from datetime import UTC, datetime

from . import baselines
from .builder_metadata import validate_database_path
from .builder_objects import MAX_ABSOLUTE_NUMBER
from .escape import decode_field
from .exceptions import DoorsDxlError
from .models import DoorsObjectPage


def fields(line, marker, count):
    parts = line.split("\t")
    if len(parts) != count + 1 or parts[0] != marker:
        raise DoorsDxlError("DOORS returned a malformed result row.")
    return [decode_field(value) for value in parts[1:]]


def integer(value, minimum=0):
    if (
        not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 10
        or not minimum <= int(value) <= MAX_ABSOLUTE_NUMBER
    ):
        raise DoorsDxlError("DOORS returned an invalid number.")
    return int(value)


def timestamp(value):
    # DOORS intOf(Date) returns -1 outside its representable interval.
    if value == "-1":
        return None
    return datetime.fromtimestamp(integer(value), UTC).isoformat().replace("+00:00", "Z")


def baseline_list(lines):
    seen = set()
    rows = []
    for line in lines:
        version, major, minor, suffix, user, created, annotation = fields(line, "BASELINE", 7)
        major, minor = integer(major), integer(minor)
        expected = f"{major}.{minor}" + (f"({suffix})" if suffix else "")
        if (
            version != expected or version in seen or len(seen) >= baselines.MAX_BASELINES
            or len(version) > 256 or not baselines.VERSION.fullmatch(version)
        ):
            raise DoorsDxlError("DOORS returned an invalid baseline designation.")
        seen.add(version)
        rows.append({
            "version": version, "major": major, "minor": minor, "suffix": suffix,
            "user": user, "created_at": timestamp(created), "annotation": annotation,
        })
    return rows


def object_page(lines, limit, offset, parse_object):
    has_more = lines[-1:] == ("TRUNCATED",)
    if has_more:
        lines = lines[:-1]
    if len(lines) > limit or (has_more and len(lines) != limit):
        raise DoorsDxlError("DOORS returned an inconsistent object page.")
    if not all(line.startswith("OBJECT\t") for line in lines):
        raise DoorsDxlError("DOORS returned an unexpected object page row.")
    items = [parse_object(line) for line in lines]
    if len({item.absolute_number for item in items}) != len(items):
        raise DoorsDxlError("DOORS returned duplicate object identities.")
    return DoorsObjectPage(items, limit=limit, offset=offset, has_more=has_more)


def _path(value):
    try:
        validate_database_path(value)
    except ValueError:
        raise DoorsDxlError("DOORS returned an invalid database path.") from None
    return value


def catalog_item(line, project_path=None):
    if project_path is None:
        path, = fields(line, "PROJECT", 1)
        metadata = {}
    else:
        path, kind = fields(line, "MODULE", 2)
        if kind not in {"Formal", "Link", "Descriptive"} or not _path(path).startswith(project_path + "/"):
            raise DoorsDxlError("DOORS returned an unexpected module.")
        metadata = {"type": kind}
    return {"path": _path(path), "name": path.rsplit("/", 1)[1], **metadata}


def history_entry(line):
    kind, date, author, name, before, after = fields(line, "HISTORY", 6)
    if not kind:
        raise DoorsDxlError("DOORS returned an invalid object history record.")
    return {
        "type": kind, "date": timestamp(date), "author": author, "attribute": name,
        "old_value": before, "new_value": after,
    }


def object_link(line, module_path, absolute_number, *, incoming):
    via, source, source_number, target, target_number = fields(line, "LINK", 5)
    source_number = integer(source_number, 1)
    target_number = integer(target_number, 1)
    focus = (target, target_number) if incoming else (source, source_number)
    if focus != (module_path, absolute_number):
        raise DoorsDxlError("DOORS returned a link for a different object.")
    return {
        "link_module_path": _path(via),
        "source_module_path": _path(source), "source_absolute_number": source_number,
        "target_module_path": _path(target), "target_absolute_number": target_number,
    }
