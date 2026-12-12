"""Cover decisions for validated document writes and import previews."""

from dataclasses import dataclass

from rest_framework import status
from rest_framework.exceptions import APIException

from .models import CoverPage


class CoverPageVersionConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "COVER_PAGE_VERSION_CONFLICT"
    default_detail = "This cover page changed after you opened it."


def cover_changed(cover, data):
    """An omitted issue is preserved. Null and blank represent the same revision."""
    return cover.number != data["number"] or (
        "issue" in data and (cover.issue or "") != (data["issue"] or "")
    )


@dataclass(frozen=True)
class CoverChange:
    target: CoverPage | None  # None creates a new, independent cover.
    number: str
    issue: str | None
    revise: bool = False


def _new_cover(data, current, confirmed_import):
    # Import preview supplies the old issue explicitly when detaching.
    # Manual renumbering carries it forward to a new numbered cover.
    number = data["number"]
    inherit = current and (not current.number or (number and not confirmed_import))
    return CoverChange(None, number, data.get("issue", current.issue if inherit else None))


def decide_cover_change(data, *, creating, current, matched, shared_blank, confirmed_import):
    """Choose the write using locked project-local covers without mutating them."""
    expected = data.get("version")
    target = matched
    if target is not None:
        data = {**data, "number": target.number}
    elif current is None or current.number or (shared_blank and cover_changed(current, data)):
        return _new_cover(data, current, confirmed_import)
    else:
        # Reuse a private blank or leave an unchanged shared blank in place.
        target = current
        if not shared_blank and expected is None:
            expected = current.version

    attaching = creating and expected is None and data.get("issue") in (None, "")
    if attaching or not cover_changed(target, data):
        return CoverChange(target, target.number, target.issue)

    # The document carries its original cover's version. Only confirmation
    # has checked the identity and version of a different destination.
    if current and current.pk != target.pk and not confirmed_import:
        raise CoverPageVersionConflict()
    if expected != target.version:
        raise CoverPageVersionConflict()
    return CoverChange(target, data["number"], data.get("issue", target.issue), revise=True)
