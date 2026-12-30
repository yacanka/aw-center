"""Typed values returned by the DOORS adapter."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class OperationResult:
    """Represent a high-level DXL operation result."""

    ok: bool
    message: str = ""
    raw_lines: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DoorsObject:
    """Represent an IBM Rational DOORS object."""

    absolute_number: int
    identifier: str = ""
    level: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable API representation."""
        return {
            "absolute_number": self.absolute_number,
            "identifier": self.identifier,
            "level": self.level,
            "attributes": self.attributes,
        }


class DoorsObjectPage(list[DoorsObject]):
    """List-compatible first page for existing callers, with explicit continuation."""

    def __init__(self, items, *, offset: int, limit: int, has_more: bool):
        super().__init__(items)
        self.offset = offset
        self.limit = limit
        self.has_more = has_more
        self.next_offset = offset + len(self) if has_more else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": len(self),
            "results": [item.to_dict() for item in self],
            "offset": self.offset,
            "limit": self.limit,
            "has_more": self.has_more,
            "next_offset": self.next_offset,
            "truncated": self.has_more,
        }
