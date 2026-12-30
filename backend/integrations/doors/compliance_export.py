"""Bounded DOORS adapter for a reviewed Compliance Documents export."""

from dataclasses import dataclass, field, replace
from datetime import date
import re

from . import compliance_export_dxl as dxl
from .escape import decode_field
from .exceptions import DoorsDxlError, DoorsOperationError
from .services import execute_with_client


MAX_ROWS = 10_000
MAX_SCRIPT_BYTES = 4 * 1024 * 1024
MAX_ABSOLUTE_NUMBER = 2_147_483_647
FIELD_KINDS = frozenset({"text", "string", "integer", "date"})
FIELD_KEY = re.compile(r"[a-z][a-z0-9_]*")
FIELD_WIRE = re.compile(r"(?:[^\\]|\\[nrt\\])*")
UNSUPPORTED_VALUE_CHAR = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

ERROR_MESSAGES = {
    "EXPORT_TARGET_STALE": "The DOORS target changed. Generate a new preview.",
    "EXPORT_TARGET_UNAVAILABLE": "The DOORS target or its parent could not be accessed.",
    "EXPORT_TARGET_INCOMPATIBLE": "The DOORS target is not a compatible formal module.",
    "EXPORT_TARGET_OPEN": "Close the target module in the DOORS desktop before applying the export.",
    "EXPORT_TARGET_LIMIT": "The DOORS target exceeds the Compliance export row limit.",
    "EXPORT_DELETE_BLOCKED": "A DOORS object has links, children, or insufficient delete access.",
    "EXPORT_INPUT_LIMIT": "The Compliance export exceeds the DOORS execution size limit.",
    "EXPORT_WRITE_DENIED": "The DOORS worker account cannot write to the target module or fields.",
    "EXPORT_MODULE_CREATE_FAILED": "DOORS did not confirm creating the target module.",
    "EXPORT_SCHEMA_WRITE_FAILED": "DOORS did not confirm creating the required attributes.",
    "EXPORT_OBJECT_WRITE_FAILED": "DOORS did not confirm writing the reviewed object changes.",
    "EXPORT_SAVE_FAILED": "DOORS did not confirm saving the target module.",
    "EXPORT_VERIFY_FAILED": "DOORS did not confirm the reviewed changes after saving.",
    "EXPORT_CLOSE_FAILED": "DOORS did not confirm closing the target module.",
}


@dataclass(frozen=True, slots=True)
class ExportField:
    key: str
    name: str
    kind: str


@dataclass(frozen=True, slots=True)
class TargetRow:
    absolute_number: int
    values: dict[str, str]
    can_delete: bool


@dataclass(frozen=True, slots=True)
class TargetSnapshot:
    exists: bool
    module_id: str = ""
    attributes: dict[str, str] = field(default_factory=dict)
    rows: tuple[TargetRow, ...] = ()
    database_id: str = ""
    parent_id: str = ""
    module_path: str = ""


@dataclass(frozen=True, slots=True)
class TargetUpdate:
    absolute_number: int
    values: dict[str, str]


@dataclass(frozen=True, slots=True)
class ApplyResult:
    module_id: str
    created: tuple[int, ...]
    updated: tuple[int, ...]
    deleted: tuple[int, ...]


def read_target(path, fields, *, row_limit, allowed_database_ids=()):
    """Read the schema and every ordinary live object independently of view filters."""
    _validate_contract(path, fields, row_limit)
    result = _execute(dxl.build_read(path, fields, row_limit, allowed_database_ids))
    snapshot = _parse_snapshot(result, fields, row_limit)
    if snapshot.module_path != path or (allowed_database_ids and snapshot.database_id not in allowed_database_ids):
        raise _operation_error("EXPORT_TARGET_UNAVAILABLE")
    return snapshot


def apply_target(path, fields, expected, *, creates, updates, deletes, row_limit):
    """Check the approved snapshot inside the edit session before mutating DOORS."""
    body = _prepare_apply(path, fields, expected, creates, updates, deletes, row_limit)
    result = _execute(body)
    return _parse_apply_result(result, expected, len(creates), updates, deletes)


def validate_apply_target(path, fields, expected, *, creates, updates, deletes, row_limit):
    """Fail a preview whose proposed write would exceed the adapter contract."""
    body = _prepare_apply(path, fields, expected, creates, updates, deletes, row_limit)
    _validate_size(body)


def _prepare_apply(path, fields, expected, creates, updates, deletes, row_limit):
    _validate_contract(path, fields, row_limit)
    if expected.module_path and expected.module_path != path:
        raise _operation_error("EXPORT_TARGET_STALE")
    _validate_apply(fields, expected, creates, updates, deletes, row_limit)
    return dxl.build_apply(path, fields, expected, creates, updates, deletes, row_limit)


def _validate_contract(path, fields, row_limit):
    if (
        not isinstance(path, str) or not path.startswith("/") or len(path) > 1024
        or any(part.strip() != part or part in {"", ".", ".."} for part in path[1:].split("/"))
        or any(char in "\\:*?\"<>|" or ord(char) < 32 for char in path)
    ):
        raise ValueError("Invalid DOORS module path.")
    if type(row_limit) is not int or not 1 <= row_limit <= MAX_ROWS:
        raise ValueError("Invalid DOORS row limit.")
    if not fields or len(fields) > 100 or any(
        item.kind not in FIELD_KINDS or not FIELD_KEY.fullmatch(item.key) or not item.name or len(item.name) > 256
        or any(ord(char) < 32 for char in item.name)
        for item in fields
    ):
        raise ValueError("Invalid DOORS attribute specification.")
    if len({item.key for item in fields}) != len(fields) or len({item.name.casefold() for item in fields}) != len(fields):
        raise ValueError("Duplicate DOORS attribute specification.")


def _validate_apply(fields, expected, creates, updates, deletes, row_limit):
    if not expected.database_id or not expected.parent_id or expected.exists != bool(expected.module_id):
        raise ValueError("Invalid DOORS target identity.")
    schema = {item.key: item.kind for item in fields}
    if any(schema.get(key) != kind for key, kind in expected.attributes.items()):
        raise _operation_error("EXPORT_TARGET_INCOMPATIBLE")
    if not expected.exists and (expected.rows or expected.attributes or updates or deletes):
        raise ValueError("Invalid operations for an absent DOORS target.")
    original = {row.absolute_number: row for row in expected.rows}
    if len(original) != len(expected.rows) or any(not _is_object_number(key) for key in original):
        raise ValueError("Invalid object identities in the DOORS snapshot.")
    changed = [update.absolute_number for update in updates] + list(deletes)
    if len(set(changed)) != len(changed) or any(not _is_object_number(key) or key not in original for key in changed):
        raise ValueError("Invalid object identities in the DOORS export.")
    if any(not original[key].can_delete for key in deletes):
        raise _operation_error("EXPORT_DELETE_BLOCKED")
    if len(original) > row_limit or len(original) + len(creates) > row_limit:
        raise _operation_error("EXPORT_TARGET_LIMIT")
    for row in expected.rows:
        if row.values.keys() != schema.keys() or any(
            not isinstance(value, str) or UNSUPPORTED_VALUE_CHAR.search(value) for value in row.values.values()
        ):
            raise ValueError("Invalid fields in the DOORS snapshot.")
    for values in (*creates, *(update.values for update in updates)):
        if not values or not values.keys() <= schema.keys():
            raise ValueError("Invalid DOORS export fields.")
        for key, value in values.items():
            _validate_value(schema[key], value)


def _validate_value(kind, value):
    if not isinstance(value, str) or UNSUPPORTED_VALUE_CHAR.search(value):
        raise ValueError("Invalid DOORS field value.")
    if value == "":
        return
    if kind == "date":
        try:
            canonical = date.fromisoformat(value).isoformat()
        except ValueError:
            canonical = ""
        if canonical != value:
            raise ValueError("DOORS date values must use ISO calendar format.")
    if kind == "integer":
        try:
            number = int(value)
        except ValueError:
            raise ValueError("Invalid DOORS integer value.") from None
        if str(number) != value or not -2_147_483_648 <= number <= MAX_ABSOLUTE_NUMBER:
            raise ValueError("Invalid DOORS integer value.")


def _execute(script):
    _validate_size(script)

    def run(client):
        # Export scripts contain private values and the destination snapshot.
        if client.config.debug_dxl:
            client.config = replace(client.config, debug_dxl=False)
        return client.run_dxl(script, check_syntax=True)

    result = execute_with_client(run)
    if not result.ok:
        errors = [line.split("\t", 2) for line in result.raw_lines if line.startswith("ERR\t")]
        if len(errors) != 1 or len(errors[0]) != 3 or errors[0][1] not in ERROR_MESSAGES:
            raise _invalid_result()
        raise _operation_error(errors[0][1])
    return result.raw_lines


def _validate_size(script):
    if len(script.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise _operation_error("EXPORT_INPUT_LIMIT")


def _parse_snapshot(lines, fields, row_limit):
    lines = _payload(lines, "COMPLIANCE_TARGET_READ")
    header = lines[0].split("\t") if lines else []
    if len(header) != 6 or header[0] != "TARGET" or header[1] not in {"EXISTS", "ABSENT"}:
        raise _invalid_result()
    database_id, parent_id, module_id, module_path = map(_decode, header[2:])
    if not database_id or not parent_id or not module_path.startswith("/"):
        raise _invalid_result()
    if header[1] == "ABSENT":
        if module_id or len(lines) != 1:
            raise _invalid_result()
        return TargetSnapshot(False, database_id=database_id, parent_id=parent_id, module_path=module_path)
    if not module_id:
        raise _invalid_result()

    names = [item.key for item in fields]
    attributes = {}
    rows = {}
    for line in lines[1:]:
        cells = line.split("\t")
        tag = cells[0]
        if tag == "FIELD" and len(cells) == 3:
            _, key, kind = cells
            if key in attributes or key not in names or kind not in FIELD_KINDS | {"incompatible"}:
                raise _invalid_result()
            attributes[key] = kind
        elif tag == "ROW" and len(cells) == 3 + len(names) and cells[2] in {"0", "1"}:
            number = _object_number(cells[1])
            if number in rows or len(rows) >= row_limit:
                raise _invalid_result()
            values = dict(zip(names, map(_decode, cells[3:]), strict=True))
            rows[number] = TargetRow(number, values, cells[2] == "1")
        else:
            raise _invalid_result()
    return TargetSnapshot(True, module_id, attributes, tuple(rows.values()), database_id, parent_id, module_path)


def _parse_apply_result(lines, expected, create_count, updates, deletes):
    lines = _payload(lines, "COMPLIANCE_TARGET_APPLIED")
    header = lines[-1].split("\t") if lines else []
    if len(header) != 3 or header[0] != "APPLIED":
        raise _invalid_result()
    database_id, module_id = map(_decode, header[1:])
    if database_id != expected.database_id or not module_id or (expected.exists and module_id != expected.module_id):
        raise _invalid_result()

    receipts = {"CREATED": [], "UPDATED": [], "DELETED": []}
    for line in lines[:-1]:
        parts = line.split("\t")
        if len(parts) != 2 or parts[0] not in receipts:
            raise _invalid_result()
        receipts[parts[0]].append(_object_number(parts[1]))
    created, updated, deleted = (tuple(numbers) for numbers in receipts.values())
    if (
        len(created) != create_count or len(set(created)) != len(created)
        or set(created).intersection(row.absolute_number for row in expected.rows)
        or updated != tuple(update.absolute_number for update in updates) or deleted != tuple(deletes)
    ):
        raise _invalid_result()
    return ApplyResult(module_id, created, updated, deleted)


def _payload(lines, marker):
    if not lines or lines[-1] != f"OK\t{marker}":
        raise DoorsDxlError("DOORS did not confirm the Compliance export outcome.", reason="incomplete_result")
    return lines[:-1]


def _object_number(value):
    try:
        number = int(value)
    except (ValueError, TypeError):
        raise _invalid_result() from None
    if str(number) != value or not _is_object_number(number):
        raise _invalid_result()
    return number


def _decode(value):
    if UNSUPPORTED_VALUE_CHAR.search(value) or not FIELD_WIRE.fullmatch(value):
        raise _invalid_result()
    return decode_field(value) or ""


def _is_object_number(value):
    return type(value) is int and 1 <= value <= MAX_ABSOLUTE_NUMBER


def _operation_error(code):
    return DoorsOperationError(ERROR_MESSAGES[code], code=code)


def _invalid_result():
    return DoorsDxlError("DOORS returned an invalid Compliance export result.")
