"""Project-local document identity shared by import and ordinary writes."""

from hashlib import sha256


def panel_key(panel_ids):
    """Stable across catalog renames and ordering. Bound the index size for up to 100 IDs."""
    ids = ",".join(map(str, sorted(set(panel_ids))))
    return sha256(ids.encode("ascii")).hexdigest() if ids else ""


def stored_panel_key(snapshot, panel_id):
    if snapshot:
        return panel_key(item["panel"] for item in snapshot["panel_assignments"])
    return panel_key([panel_id]) if panel_id is not None else ""


def identity_value(value):
    return "" if value is None else str(value).strip().casefold()


def identity_key(name, document_number, company, panels):
    """Within a project, company and panel set, prefer the number over the name."""
    number = identity_value(document_number)
    kind, value = ("number", number) if number else ("name", identity_value(name))
    return kind, value, identity_value(company), panels
