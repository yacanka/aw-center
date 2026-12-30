"""Validate the private v1 response fields needed by AW Center."""

import json
import re
from dataclasses import dataclass, field


class NumaratorError(Exception):
    """Base safe integration failure."""


class NumaratorConflictError(NumaratorError):
    """The remote state must be reconciled before continuing."""


def valid_format_code(code):
    return isinstance(code, str) and code not in {".", ".."} and bool(re.fullmatch(r"[A-Za-z0-9._-]{1,100}", code))


def valid_id(value):
    return type(value) is int and 0 < value < 2**63


def valid_number(value):
    return (
        isinstance(value, str) and 0 < len(value) <= 200 and bool(value.strip())
        and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value)
    )


@dataclass(frozen=True)
class GeneratedNumber:
    remote_id: int
    number: str
    format_code: str
    status: str
    request_id: str


@dataclass(frozen=True, kw_only=True)
class AllocationIdentity:
    """Frozen request values, optionally including a previously persisted remote identity."""

    format_code: str
    external_reference: str
    context_data: dict = field(repr=False)
    metadata: dict = field(repr=False)
    remote_id: int | None = None
    number: str = ""

    def is_owned_allocation(self):
        """Require AW Center's persisted identifiers before changing a number's lifecycle."""
        return (
            valid_id(self.remote_id) and valid_number(self.number)
            and valid_format_code(self.format_code) and valid_number(self.external_reference)
            and isinstance(self.context_data, dict) and isinstance(self.metadata, dict)
            and self.metadata.get("source") == "aw-center"
            and self.metadata.get("allocation_id") == self.external_reference
            and isinstance(self.metadata.get("project"), str) and bool(self.metadata["project"].strip())
        )


@dataclass(frozen=True)
class NumberRecord(GeneratedNumber):
    """Readback for one revision. Do not forward private context or metadata to the browser."""

    external_reference: str
    context_data: dict = field(repr=False)
    metadata: dict = field(repr=False)
    revision_number: int
    is_latest: bool

    def verify(self, expected: AllocationIdentity):
        # A revision inherits the reference and metadata, but not the originating credential.
        if (
            self.revision_number != 1 or not self.is_latest
            or self.format_code != expected.format_code
            or self.external_reference != expected.external_reference
            or (expected.remote_id is not None and self.remote_id != expected.remote_id)
            or (expected.number and self.number != expected.number)
            or not _same_json(self.context_data, expected.context_data)
            or not _same_json(self.metadata, expected.metadata)
        ):
            raise NumaratorConflictError("Numarator did not confirm the expected allocation.")


def _same_json(left, right):
    # Python equality alone conflates JSON true, 1 and 1.0.
    try:
        return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return False


def number_record(data, request_id) -> NumberRecord:
    if (
        not isinstance(data, dict)
        or not valid_id(data.get("id")) or not valid_number(data.get("document_number"))
        or not valid_format_code(data.get("format_code"))
        or not isinstance(data.get("external_reference"), str) or len(data["external_reference"]) > 200
        or not isinstance(data.get("metadata"), dict) or not isinstance(data.get("context_data"), dict)
        or not valid_id(data.get("revision_number")) or type(data.get("is_latest")) is not bool
        or not isinstance(data.get("status"), str) or not data["status"]
        or data.get("valid") is not (data["status"] == "active")
    ):
        raise NumaratorConflictError("Numarator returned an invalid number record.")
    if data["status"] == "active" and (
        data.get("used_at", "") is not None or data.get("cancelled_at", "") is not None
    ):
        raise NumaratorConflictError("Numarator did not verify an unused active number.")
    return NumberRecord(
        remote_id=data["id"], number=data["document_number"], format_code=data["format_code"],
        status=data["status"], request_id=request_id, external_reference=data["external_reference"],
        context_data=data["context_data"], metadata=data["metadata"],
        revision_number=data["revision_number"], is_latest=data["is_latest"],
    )


def response_page(payload, page, limit):
    """Check completeness without following URLs returned by the provider."""
    data = payload.get("data")
    if not isinstance(data, list) or len(data) > limit or not all(isinstance(row, dict) for row in data):
        raise NumaratorConflictError("Numarator returned an invalid result list.")
    if "pagination" not in payload and page == 1:
        return data, len(data)
    info = payload.get("pagination")
    if not isinstance(info, dict):
        raise NumaratorConflictError("Numarator returned an invalid page.")
    count, size = info.get("count"), info.get("page_size")
    if (
        type(count) is not int or count < 0 or type(size) is not int or not 1 <= size <= limit
        or info.get("current_page") != page
        or info.get("total_pages") != max(1, (count + size - 1) // size)
        or len(data) != min(size, count - (page - 1) * size)
        or bool(info.get("next")) != (page * size < count)
    ):
        raise NumaratorConflictError("Numarator returned inconsistent pagination.")
    return data, count


def format_contract(data):
    code, fields = data.get("code"), data.get("required_context")
    if not valid_format_code(code) or not isinstance(fields, list):
        raise NumaratorConflictError("Numarator returned an invalid format contract.")
    return {"code": code, "fields": [_context_field(item) for item in fields]}


def _context_field(item):
    if not isinstance(item, dict):
        raise NumaratorConflictError("Numarator returned an invalid context field.")
    key, required = item.get("key"), item.get("required")
    if not isinstance(key, str) or not key or len(key) > 200 or type(required) is not bool:
        raise NumaratorConflictError("Numarator returned an invalid context field.")
    if item.get("type") == "select":
        options = _select_options(item.get("options"))
        return {
            "key": key, "type": "select", "required": True, "default": None,
            "max_length": max(len(option["code"]) for option in options), "options": options,
        }
    default, maximum = item.get("default"), item.get("max_length")
    if (
        type(maximum) is not int or not 1 <= maximum <= 8192
        or (default is not None and not isinstance(default, (str, int, float, bool)))
    ):
        raise NumaratorConflictError("Numarator returned an invalid context field.")
    return {"key": key, "required": required, "default": default, "max_length": maximum}


def _select_options(options):
    if not isinstance(options, list) or not 1 <= len(options) <= 100:
        raise NumaratorConflictError("Numarator returned invalid context options.")
    labels = {}
    for option in options:
        if not isinstance(option, dict):
            raise NumaratorConflictError("Numarator returned invalid context options.")
        code, label = option.get("code"), option.get("label")
        if (
            not isinstance(code, str) or not re.fullmatch(r"[A-Z0-9_-]{1,20}", code) or code in labels
            or not isinstance(label, str) or not label.strip() or len(label) > 100
        ):
            raise NumaratorConflictError("Numarator returned invalid context options.")
        labels[code] = label
    return [{"code": code, "label": label} for code, label in labels.items()]
