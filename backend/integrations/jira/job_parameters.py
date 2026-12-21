"""Deterministic parameter contracts for DCC document jobs."""


def build_preview_parameters(issue_key, snapshot):
    """Return idempotency parameters without transient credentials."""

    return {
        "issue_key": issue_key,
        "project_ids": [int(project_id) for project_id in snapshot["project_ids"]],
        "snapshot_schema": snapshot["schema_version"],
        "project_version": snapshot["project_version"],
        "project_versions": snapshot.get("project_versions"),
        "confirmation_required": True,
    }


def revisions_match(source, current):
    """JIRA order may differ from the database order. Compare by stable ID."""
    expected = source.get("project_versions")
    if expected is not None:
        return expected == current and all(type(v) is int for v in expected.values())
    # Earlier snapshots only pinned the first project in JIRA order.
    identifiers = source.get("project_ids")
    if not identifiers or "project_version" not in source:
        return True
    return current.get(str(identifiers[0])) == source["project_version"]
