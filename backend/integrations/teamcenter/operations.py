"""Composite Teamcenter reads and validated worker input conversion."""

from collections import defaultdict

from integrations.teamcenter.models import ModelReference, PropertyUpdate
from .exceptions import TeamcenterProtocolError
from .search import MAX_OFFSET, model_objects, property_values, service_data, summary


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


def document_issues(client, document_number, start):
    """Keep Finder order and paging across hits without a displayed Revision."""
    page = client.search(document_number, start=start, limit=5)
    rows = []
    for hit in page["results"]:
        cells = hit["cells"]
        issue = cells.get("Revision")
        if issue:
            rows.append({
                "document_number": cells.get("Item ID") or cells.get("ID") or "",
                "name": hit["name"],
                "issue": issue,
                "statuses": hit["statuses"],
            })
    return {"results": rows, "next_start": page["next_start"]}
