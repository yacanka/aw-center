"""Read one complete Finder result for a technical document or cover."""

import re
from time import monotonic

from .operations import document_issues
from .services import execute_with_client

MAX_PAGES = 20
LOOKUP_SECONDS = 30


def _order(issue):
    # The revision label determines the published issue, even when dates are missing.
    return tuple(int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", issue))


def _published(client, number):
    released, in_work = {}, set()
    matched = False
    start = 0
    deadline = monotonic() + LOOKUP_SECONDS
    for _ in range(MAX_PAGES):
        if monotonic() >= deadline:
            break
        page = document_issues(client, number, start)
        for hit in page["results"]:
            issue = hit["issue"].strip()
            if not issue or hit["document_number"].strip() != number:
                continue
            if len(issue) > 255:
                return None, [], "Incomplete results", None
            matched = True
            statuses = {status.strip().casefold() for status in hit["statuses"]}
            if "released" in statuses:
                released[issue] = released.get(issue) or hit["released_at"]
            if "in work" in statuses:
                in_work.add(issue)
        offset = page["next_start"]
        if offset is None:
            if not matched:
                return None, [], "Document not found", None
            latest = max(released, key=_order, default=None)
            return latest, sorted(in_work, key=_order, reverse=True), None, released.get(latest)
        if type(offset) is not int or offset <= start:
            break
        start = offset
    return None, [], "Incomplete results", None


def published_revision(number, *, owner, version):
    return execute_with_client(
        lambda client: _published(client, number), owner=owner, expected_version=version,
    )
