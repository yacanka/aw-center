"""Framework-independent Certification Dashboard calculations for web and desktop readers."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import nsmallest
import re

from .dashboard_timeline import build_timeline
from .risk import (
    LEVEL_KEYS,
    accumulate_assessed_risk,
    assess_document_risk,
    create_risk_state,
    priority_sort_key,
    serialize_risk,
)


PENDING_BUCKETS = {
    "to_be_updated": "ubm",
    "airworthiness_review": "aw",
    "to_be_re-submitted": "aw",
    "authority_review": "authority",
}
QUALITY_KEYS = ("missing_panel", "unknown_status", "blank_cover_page", "out_of_order_dates")
UNASSIGNED_PANEL_NAME = "Unassigned"
RISK_PAGE_SIZE = 25


@dataclass(frozen=True)
class RiskPageQuery:
    page: int = 1
    level: str | None = None
    panel: str | None = None
    panel_id: str | None = None
    ata: str | None = None
    cover_page_no: str | None = None


def parse_risk_page_query(params):
    raw_page = params.get("page", "1")
    level = params.get("level")
    panel = params.get("panel")
    panel_id = params.get("panel_id")
    ata = params.get("ata")
    cover = params.get("cover_page_no")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", raw_page):
        raise ValueError("Select a valid risk page.")
    if level is not None and level not in LEVEL_KEYS:
        raise ValueError("Select a supported risk level.")
    if panel is not None and (not 0 < len(panel) <= 255 or panel_id is not None):
        raise ValueError("Select a valid panel group.")
    if panel_id not in (None, "unassigned") and not re.fullmatch(r"[1-9][0-9]{0,18}", panel_id):
        raise ValueError("Select a valid panel.")
    if ata is not None and (panel_id is None or not 0 < len(ata) <= 128):
        raise ValueError("Select a valid ATA chapter and panel.")
    if cover is not None and (not cover.strip() or len(cover) > 32 or panel is not None or panel_id is not None):
        raise ValueError("Select a valid cover page number.")
    return RiskPageQuery(int(raw_page), level, panel, panel_id, ata, cover.strip() if cover else None)


def paginate_dashboard_risks(records, today, query):
    """Filter all positive scores in scope and return one deterministically ranked page."""
    count = 0

    def matching():
        nonlocal count
        for document, entries in records:
            if not _matches_risk_scope(document, query):
                continue
            item = assess_document_risk(document, entries, _chart_status(document, today), today)
            if item["score"] > 0 and (query.level is None or item["level"] == query.level):
                count += 1
                yield item

    ranked = nsmallest(query.page * RISK_PAGE_SIZE, matching(), key=priority_sort_key)
    page = min(query.page, max(1, (count + RISK_PAGE_SIZE - 1) // RISK_PAGE_SIZE))
    end = page * RISK_PAGE_SIZE
    return {"page": page, "page_size": RISK_PAGE_SIZE, "count": count, "results": ranked[end - RISK_PAGE_SIZE:end]}


def _matches_risk_scope(document, query):
    if query.cover_page_no is not None:
        return document["cover_page_no"].strip() == query.cover_page_no
    memberships = document["panel_memberships"]
    if query.panel_id == "unassigned":
        if query.ata is not None:
            return query.ata in document["unassigned_atas"]
        return not memberships
    if query.panel_id is not None:
        return any(
            member["id"] == query.panel_id and (query.ata is None or query.ata in member["atas"])
            for member in memberships
        )
    return query.panel is None or any(member["panel"] == query.panel for member in memberships)


def set_document_memberships(document, panels, chapters):
    """Project the same resolved panel and ATA links for both database readers."""
    panel_names = dict(panels)
    by_panel = defaultdict(set)
    unresolved = set()
    for code, panel_id in chapters:
        if panel_id in panel_names:
            by_panel[panel_id].add(code)
        else:
            unresolved.add(code)
    if not panel_names and not unresolved and document["panel_id"] is not None:
        # A legacy document has only a scalar panel/ATA pair.
        legacy_id = document["panel_id"]
        panel_names[legacy_id] = document["panel"]
        if document["ata"]:
            by_panel[legacy_id].add(document["ata"])
    memberships = [
        {"id": str(pk), "panel": name, "atas": sorted(by_panel[pk])}
        for pk, name in sorted(panel_names.items(), key=lambda pair: (pair[1].casefold(), pair[0]))
    ]
    document["panel_memberships"] = memberships
    document["unassigned_atas"] = sorted(unresolved)
    document["panel_id"] = memberships[0]["id"] if memberships else None
    document["panel"] = ", ".join(item["panel"] for item in memberships)
    document["ata"] = ", ".join(sorted(unresolved.union(*by_panel.values())))


# Unreleased records come first. Within that stage, surface overdue work first.
_BREAKDOWN_ORDER = (
    "delayed", "missing_target", "expected", "to_be_issued", "unknown",
    "to_be_updated", "airworthiness_review", "to_be_re-submitted",
    "authority_review", "authority_approved",
)
_BREAKDOWN_RANK = {status: rank for rank, status in enumerate(_BREAKDOWN_ORDER)}


def _progress_key(status):
    # Custom statuses have no configured progression. Resolve ties independently of row order.
    return _BREAKDOWN_RANK.get(status, _BREAKDOWN_RANK["unknown"]), status


def _count_panel_units(group, document, status):
    # Missing identifiers must not merge unrelated documents.
    for field in ("document_name", "cover_page_no"):
        key = (document[field] or "").strip() or ("blank", document["id"])
        units = group[field]
        if key not in units or _progress_key(status) < _progress_key(units[key]):
            units[key] = status


def aggregate_dashboard(slug, records, statuses, current_day, generated_at):
    """Build all scopes from (flat document, ordered status/date entries) pairs."""
    overall = _empty_state()
    panels = {}
    panel_groups = {}
    cover_pages = defaultdict(_empty_state)
    unassigned_atas = defaultdict(_empty_state)
    for document, entries in records:
        scopes = [overall]
        # These scopes belong to the document, independently of its panel links.
        cover = document["cover_page_no"].strip()
        if cover:
            scopes.append(cover_pages[cover])
        for ata in document["unassigned_atas"]:
            if ata.strip():
                scopes.append(unassigned_atas[ata])
        memberships = document["panel_memberships"] or [
            {"id": "unassigned", "panel": UNASSIGNED_PANEL_NAME, "atas": [""]}
        ]
        publication = publication_status(document, current_day)
        for member in memberships:
            pk, name, atas = member["id"], member["panel"], member["atas"]
            # Older databases represented chapters as different panel IDs with the same name.
            key = None if pk == "unassigned" else name
            if key not in panel_groups:
                panel_groups[key] = {
                    "panel": name, "ids": set(), "chapters": set(), "state": _empty_state(),
                    "document_name": {}, "cover_page_no": {},
                }
            group = panel_groups[key]
            _count_panel_units(group, document, publication)
            group["ids"].add(pk)
            group["chapters"].update(filter(None, atas))
            scopes.append(group["state"])
            for ata in atas:
                if (pk, ata) not in panels:
                    panels[pk, ata] = {
                        "id": "unassigned" if pk == "unassigned" else f"{pk}:{ata}",
                        "panel_id": pk, "panel": name, "ata": ata, "state": _empty_state(),
                    }
                scopes.append(panels[pk, ata]["state"])
        _accumulate(scopes, document, entries, current_day)
    ordered_panels = sorted(
        panels.values(), key=lambda item: (item["panel"].casefold(), item["ata"])
    )
    return {
        "project": slug,
        "statuses": statuses,
        **_serialize(overall, current_day),
        "cover_page_groups": [
            {"cover_page_no": number, "analytics": _serialize(cover_pages[number], current_day)}
            for number in sorted(cover_pages, key=str.casefold)
        ],
        "unassigned_ata_groups": [
            {"ata": ata, "analytics": _serialize(unassigned_atas[ata], current_day)}
            for ata in sorted(unassigned_atas)
        ],
        "panels": [
            {
                "id": panel["id"],
                "panel_id": panel["panel_id"],
                "panel": panel["panel"],
                "ata": panel["ata"],
                "analytics": _serialize(panel["state"], current_day),
            }
            for panel in ordered_panels
        ],
        "generated_at": generated_at.isoformat(),
        "panel_groups": [
            {
                "id": f"panel:{name}" if name is not None else "unassigned",
                "panel_id": next(iter(group["ids"])) if len(group["ids"]) == 1 else None,
                "panel": group["panel"],
                "ata": ", ".join(sorted(group["chapters"])),
                "breakdown_counts": {
                    field: dict(Counter(group[field].values()))
                    for field in ("document_name", "cover_page_no")
                },
                "analytics": _serialize(group["state"], current_day),
            }
            for name, group in sorted(panel_groups.items(), key=lambda item: item[1]["panel"].casefold())
        ],
    }


def _empty_state():
    return {
        "total": 0,
        "statuses": Counter(),
        "chart_statuses": Counter(),
        "cats": Counter(),
        "issued_statuses": Counter(),
        "unissued_statuses": Counter(),
        "unissued_mocs": Counter(),
        "revised_scheduled": Counter(),
        "has_revised_target": False,
        "scheduled": Counter(),
        "actual": Counter(),
        "pending_days": Counter({"authority": 0, "ubm": 0, "aw": 0}),
        # An empty Counter can copy the first document's flags as booleans.
        "quality": Counter(dict.fromkeys(QUALITY_KEYS, 0)),
        "risk": create_risk_state(),
    }


def _accumulate(scopes, document, entries, today):
    """Evaluate document evidence once, then update each independent scope."""
    current_target = document["revised_target_date"] or document["target_date"]
    status = _chart_status(document, today)
    publication = publication_status(document, today)
    quality = document_quality(document, entries)
    risk = assess_document_risk(document, entries, status, today)
    pending = _pending_days(entries, today)
    # Initial planned dates can precede any workflow event in imported records.
    if not entries and status == "delayed":
        pending["ubm"] += (today - current_target).days
    for state in scopes:
        state["total"] += 1
        state["statuses"][document["status"]] += 1
        state["cats"][(document["cat"] or "").strip()] += 1
        state["chart_statuses"][publication] += 1
        if document["release_date"]:
            state["issued_statuses"][publication] += 1
            state["actual"][document["release_date"]] += 1
        else:
            state["unissued_statuses"][publication] += 1
            state["unissued_mocs"][(document["moc"] or "").strip()] += 1
        if document["target_date"]:
            state["scheduled"][document["target_date"]] += 1
        if current_target:
            state["revised_scheduled"][current_target] += 1
        state["has_revised_target"] |= bool(document["revised_target_date"])
        state["quality"].update(quality)
        state["pending_days"].update(pending)
        accumulate_assessed_risk(state["risk"], risk)


def document_quality(document, entries):
    return {
        "missing_panel": not document["panel_id"],
        "blank_cover_page": not document["cover_page_no"].strip(),
        "unknown_status": not document["status"] or document["status"] == "unknown",
        "out_of_order_dates": sum(
            current[1] < previous[1] for previous, current in zip(entries, entries[1:])
        ),
    }


def publication_status(document, today):
    """Delivery is the publication evidence, independent of workflow status."""
    if document["release_date"]:
        return document["status"] or "unknown"
    target = document["revised_target_date"] or document["target_date"]
    if not target:
        return "missing_target"
    return "delayed" if target < today else "expected"


def _chart_status(document, today):
    current_target = document["revised_target_date"] or document["target_date"]
    if (
        document["status"] == "to_be_issued"
        and current_target
        and current_target < today
        and not document["release_date"]
    ):
        return "delayed"
    return document["status"] or "unknown"


def _pending_days(entries, today):
    pending = Counter()
    for index, (status, started_at) in enumerate(entries):
        next_date = entries[index + 1][1] if index + 1 < len(entries) else None
        if next_date and next_date < started_at:
            continue
        elapsed = max(0, (min(next_date or today, today) - started_at).days)
        bucket = PENDING_BUCKETS.get(status)
        if bucket:
            pending[bucket] += elapsed
        elif status == "to_be_issued" and next_date is None:
            pending["ubm"] += elapsed
    return pending


def _serialize(state, today):
    total = state["total"]
    quality = {key: state["quality"][key] for key in QUALITY_KEYS}
    scheduled = sum(count for day, count in state["revised_scheduled"].items() if day <= today)
    return {
        "total": total,
        # Publication/deadline buckets are dashboard projections. Preserve the
        # canonical workflow counts and never persist the projected statuses.
        "status_counts": dict(state["statuses"]),
        "chart_status_counts": dict(state["chart_statuses"]),
        "cat_counts": dict(state["cats"]),
        "publication": {
            "issued": _publication_group(state["issued_statuses"]),
            "not_issued": _publication_group(state["unissued_statuses"]),
        },
        "unissued_moc_counts": dict(state["unissued_mocs"]),
        "pending_days": dict(state["pending_days"]),
        "timeline": build_timeline(
            state["scheduled"], state["actual"], total, today,
            revised=state["revised_scheduled"] if state["has_revised_target"] else None,
        ),
        "performance": {
            "scheduled": _metric(scheduled, total),
            "actual": _metric(sum(state["actual"].values()), total),
            "approved": _metric(state["statuses"]["authority_approved"], total),
        },
        "risk": serialize_risk(state["risk"], total),
        "data_quality": {"issue_count": sum(quality.values()), **quality},
    }


def _publication_group(counts):
    return {"total": sum(counts.values()), "status_counts": dict(counts)}


def _metric(filled, total):
    return {
        "filled": filled,
        "empty": total - filled,
        "percentage": round(filled / total * 100) if total else 0,
    }
