"""Collect presentation detail during the same pass that produces the charts."""

from collections import defaultdict

from .dashboard_analytics import aggregate_dashboard, publication_status


def presentation_snapshot(slug, records, statuses, today, generated_at, targets, assignments=None):
    overdue = []

    def collect():
        for doc, entries in records:
            if publication_status(doc, today) == "delayed":
                target = doc["revised_target_date"] or doc["target_date"]
                overdue.append({
                    "document_id": str(doc["id"]), "document_name": doc["document_name"],
                    "document_no": doc["document_no"] or "", "ata": doc["ata"],
                    "target_date": target.isoformat(), "days": (today - target).days,
                    "panel_ids": ["panel:" + link["panel"] for link in doc["panel_memberships"]] or ["unassigned"],
                })
            yield doc, entries

    summary = aggregate_dashboard(slug, collect(), statuses, today, generated_at)
    summary["certification_targets"] = targets
    return {
        "summary": summary,
        "overdue": sorted(overdue, key=lambda row: (-row["days"], row["document_name"], row["document_id"])),
        "assignments": _panel_assignments(summary, assignments) if assignments is not None else [],
        "can_view_assignments": assignments is not None,
    }


def _panel_assignments(summary, rows):
    # Resolve each chapter independently, falling back to panel, then project.
    names = defaultdict(set)
    for panel, chapter, name in rows:
        names[panel, chapter].add(name)
    result = []
    for group in summary["panel_groups"]:
        panel = group["panel"] if group["id"] != "unassigned" else None
        for code in group["ata"].split(", "):
            matches = names[panel, code] or names[panel, None] or names[None, None]
            result.extend({"panel_id": group["id"], "ata": code, "name": name} for name in sorted(matches))
    return result
