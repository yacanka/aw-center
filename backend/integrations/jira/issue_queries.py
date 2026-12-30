"""Bounded reads against the Jira Data Center REST v2 contract."""

import re
from itertools import islice

from jira import JIRAError
from jira.resources import Issue

MAX_ITEMS = 200
PAGE_SIZE = 50
_ISSUE_KEY = re.compile(r"[A-Z][A-Z0-9_]{0,19}-[1-9][0-9]*")


class JiraIncompleteResult(JIRAError):
    """The server did not confirm a complete, consistent result."""


def issue_key(value):
    """Only whole keys may enter a JQL literal or a REST path."""
    if not isinstance(value, str) or len(value) > 64 or not _ISSUE_KEY.fullmatch(value):
        raise ValueError("Invalid JIRA issue key.")
    return value


def bounded_text(value, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\0" in value:
        raise ValueError("Invalid JIRA text.")
    return value


def bounded_limit(value, maximum=MAX_ITEMS):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("Invalid JIRA result limit.")
    return value


def numeric_id(value):
    if not isinstance(value, (int, str)) or not re.fullmatch(r"[1-9][0-9]{0,18}", str(value)):
        raise ValueError("Invalid JIRA identifier.")
    return str(value)


def checked_items(items, limit):
    if (not isinstance(items, list) or len(items) > limit
            or not all(isinstance(item, dict) for item in items)):
        raise JiraIncompleteResult("Invalid JIRA response.")
    return items


def get_json(jira, path, **params):
    """Use the authenticated client without following redirects or logging response bodies."""
    with jira._session.get(jira._get_url(path), params=params, allow_redirects=False) as response:
        if response.status_code != 200:
            raise JIRAError("JIRA rejected the read.", status_code=response.status_code)
        return response.json()


def _last_page(page, offset, count, total):
    """Servers may cap a page below maxResults, even when more items remain."""
    last = page.get("isLast")
    if total is None:
        if not count and last is False:
            raise JiraIncompleteResult("Incomplete JIRA response.")
        return not count or last is True
    if type(total) is not int or total < offset:
        raise JiraIncompleteResult("Invalid JIRA result count.")
    complete = offset == total
    if (not count and not complete) or (last is not None and last is not complete):
        raise JiraIncompleteResult("Incomplete JIRA response.")
    return complete


def read_pages(jira, path, collection, max_items, **params):
    """Advance by the actual server page size and reject partial or drifting results."""
    bounded_limit(max_items)
    offset, total = 0, None
    while True:
        size = min(PAGE_SIZE, max_items + 1 - offset)
        page = get_json(jira, path, startAt=offset, maxResults=size, **params)
        items = checked_items(page.get(collection) if isinstance(page, dict) else None, size)
        if page.get("errorMessages") or page.get("errors"):
            raise JiraIncompleteResult("JIRA returned errors.")
        if page.get("startAt", offset) != offset or (total is not None and page.get("total") != total):
            raise JiraIncompleteResult("Inconsistent JIRA pagination.")
        total = page.get("total")
        offset += len(items)
        complete = _last_page(page, offset, len(items), total)
        if offset > max_items or (total is not None and total > max_items):
            raise JiraIncompleteResult("JIRA result limit exceeded.")
        yield page, items
        if complete:
            return


def search_issues(jira, jql, fields, include_field_names, max_items):
    # SDK search_issues fetches /field for aliases and drops the page-level names
    # on conversion. Use REST field IDs directly and retain SDK Issue objects.
    params = {"jql": bounded_text(jql, 4096), "fields": fields}
    if include_field_names:
        params["expand"] = "names"
    issues, seen = [], set()
    for page, items in read_pages(jira, "search", "issues", max_items, **params):
        for raw in items:
            try:
                key = issue_key(raw.get("key"))
            except ValueError as error:
                raise JiraIncompleteResult("Invalid JIRA search key.") from error
            if key in seen or not isinstance(raw.get("fields"), dict):
                raise JiraIncompleteResult("Invalid JIRA search result.")
            seen.add(key)
            issue = Issue(jira._options, jira._session, raw=raw)
            if include_field_names and isinstance(page.get("names"), dict):
                issue.raw["names"] = page["names"]
            issues.append(issue)
    return issues


def ordered_issues(search, keys, fields, include_field_names, allow_missing):
    requested = [issue_key(key) for key in islice(keys, MAX_ITEMS + 1)]
    if len(requested) > MAX_ITEMS:
        raise ValueError("Too many JIRA issue keys.")
    unique = list(dict.fromkeys(requested))
    found = {}
    for offset in range(0, len(unique), PAGE_SIZE):
        batch = unique[offset:offset + PAGE_SIZE]
        literals = ", ".join(f'"{key}"' for key in batch)
        issues = search(
            f"key IN ({literals}) ORDER BY key ASC", max_items=len(batch),
            fields=fields, include_field_names=include_field_names,
        )
        for issue in issues:
            if issue.key not in batch or issue.key in found:
                raise JiraIncompleteResult("Unexpected JIRA issue.")
            found[issue.key] = issue
    if not allow_missing and len(found) != len(unique):
        raise JiraIncompleteResult("JIRA did not return all requested issues.")
    return [found.get(key) for key in requested]
