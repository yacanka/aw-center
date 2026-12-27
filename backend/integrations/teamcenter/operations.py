"""Composite Teamcenter reads and validated worker input conversion."""

import logging
from collections import defaultdict

from integrations.teamcenter.models import ModelReference, PropertyUpdate
from .exceptions import TeamcenterConnectionError, TeamcenterProtocolError, TeamcenterServiceError
from .search import MAX_OFFSET, model_objects, property_values, release_timestamp, service_data, summary

LOGGER = logging.getLogger(__name__)


def compare_objects(client, objects, properties):
    """Compare two objects in a single read without conflating missing and empty values."""
    models = model_objects(service_data(client.get_properties(objects, properties)))
    rows = []
    for name in properties:
        left, right = (property_values(models.get(obj.uid), name) for obj in objects)
        rows.append({
            "property": name, "left": left, "right": right,
            "changed": None if left is None or right is None else left != right,
        })
    return {"rows": rows}


def related_objects(client, source, relation, start, limit):
    """Follow one relation property and hydrate only the requested page in one batch."""
    data = service_data(client.get_properties([source], [relation]))
    refs = property_values(model_objects(data).get(source.uid), relation)
    if refs is None or any(not uid or len(uid) > 128 for uid in refs):
        raise TeamcenterProtocolError("Teamcenter relation is unavailable.")
    uids = list(dict.fromkeys(refs))
    selected = uids[start:start + limit]
    models = model_objects(service_data(client.load_objects(selected))) if selected else {}
    return {
        "results": [summary(uid, models.get(uid)) for uid in selected],
        "total": len(uids),
        "start": start,
        "next_start": start + limit if start + limit < len(uids) and start + limit <= MAX_OFFSET else None,
    }


def build_property_updates(raw_updates):
    """Convert validated property updates into transport-layer value objects."""

    updates = defaultdict(list)
    for item in raw_updates:
        model = ModelReference(**item["object"])
        for name, values in item["properties"].items():
            updates[model].append(PropertyUpdate.many(name, values))
    return updates


def _missing_release_dates(client, references):
    """Some Finder configurations omit requested attributes. Read them once per page."""
    try:
        response = client.get_properties(references, ["date_released"])
        models = model_objects(service_data(response))
    except (TeamcenterConnectionError, TeamcenterProtocolError, TeamcenterServiceError) as error:
        # Preserve Finder results on optional property failures. Session errors still propagate.
        LOGGER.warning("Teamcenter release date lookup failed: %s", type(error).__name__)
        return {}
    return {
        ref.uid: release_timestamp(property_values(models.get(ref.uid), "date_released"))
        for ref in references
    }


def document_issues(client, document_number, start):
    """Keep Finder order and paging across hits without a displayed Revision."""
    page = client.search(document_number, start=start, limit=5)
    rows = []
    pending = []
    for hit in page["results"]:
        cells = hit["cells"]
        issue = cells.get("Revision")
        if not issue:
            continue
        released = any(status.strip().casefold() == "released" for status in hit["statuses"])
        row = {
            "document_number": cells.get("Item ID") or cells.get("ID") or "",
            "name": hit["name"],
            "issue": issue,
            "statuses": hit["statuses"],
            "released_at": hit.get("released_at") if released else None,
        }
        rows.append(row)
        if released and "released_at" not in hit:
            ref = ModelReference(hit["uid"], hit["type"] or "WorkspaceObject")
            pending.append((ref, row))
    if pending:
        dates = _missing_release_dates(client, [ref for ref, _ in pending])
        for ref, row in pending:
            row["released_at"] = dates.get(ref.uid)
    return {"results": rows, "next_start": page["next_start"]}
