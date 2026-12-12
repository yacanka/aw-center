"""Plan a shared numbered cover revision once across accepted import groups."""

from collections import defaultdict
from dataclasses import replace

from .identity import identity_value
from .import_groups import batches
from .models import ComplianceDocument, CoverPage, ReviewTask


def _cover_impacts(project, changes, rows, lock_existing):
    """Describe members of the cover at the point its revision will be written."""
    if not changes:
        return (), ()
    documents = ComplianceDocument.objects.filter(project=project)
    reviews = ReviewTask.objects.filter(
        document__project=project, status=ReviewTask.Status.PENDING,
    )
    if lock_existing:
        documents = documents.select_for_update()
        reviews = reviews.select_for_update(of=("self",))
    members = []
    by_document = defaultdict(list)
    for batch in batches(changes):
        members.extend(documents.filter(cover_page_id__in=batch).order_by("cover_page_id", "pk").values_list(
            "cover_page_id", "pk", "document_name", "document_no", "version",
        ))
        for document_id, pk, source_version in reviews.filter(
            document__cover_page_id__in=batch,
        ).order_by("document_id", "pk").values_list("document_id", "pk", "source_version"):
            by_document[document_id].append((str(pk), source_version))

    target_positions = {row.target.pk: index for index, row in enumerate(rows) if row.target}
    snapshot, warnings = [], []
    for cover_id, pk, name, number, version in members:
        writer_index, old_issue, new_issue, revision_source = changes[cover_id]
        # An earlier accepted group can already have moved this member away.
        if pk in target_positions and target_positions[pk] < writer_index:
            continue
        writer = rows[writer_index]
        pending = by_document[pk]
        snapshot.append((str(cover_id), str(pk), version, pending))
        if writer.target and pk == writer.target.pk:
            continue
        warnings.append({
            "row": revision_source.row_number,
            "source_rows": list(revision_source.source_rows),
            "positions": list(revision_source.positions),
            "code": "IMPORT_SHARED_COVER_IMPACT",
            "fields": {
                "cover_page_no": writer.payload["cover_page"]["number"],
                "previous_issue": old_issue,
                "cover_page_issue": new_issue,
                "document_id": str(pk),
                "document_name": name,
                "document_no": number,
                "version": version,
                "version_after_cover_change": version + 1,
                "pending_reviews": [review_id for review_id, _ in pending],
            },
        })
    return tuple(warnings), tuple(snapshot)


def _blank_cover_members(project, rows, covers, lock_existing):
    # The serializer reuses a sole document's blank cover, and splits a shared
    # one when its number or revision changes. Bind that choice to the preview.
    ids = set()
    for row in rows:
        if row.target is None or row.target.cover_page.number:
            continue
        data = row.payload["cover_page"]
        if data["number"] in covers:
            continue
        if data["number"] or ("issue" in data and (data["issue"] or "") != (row.target.cover_page.issue or "")):
            ids.add(row.target.cover_page_id)
    documents = ComplianceDocument.objects.filter(project=project)
    if lock_existing:
        documents = documents.select_for_update()
    members = []
    for batch in batches(ids):
        pairs = documents.filter(cover_page_id__in=batch).order_by("cover_page_id", "pk")
        members.extend((str(cover_id), str(doc_id)) for cover_id, doc_id in pairs.values_list("cover_page_id", "pk"))
    return tuple(members)


def plan_covers(rows, project, *, lock_existing):
    """Input actions include document, panel and workflow changes, excluding numbered cover issues."""
    numbers = {row.payload["cover_page"]["number"] for row in rows} - {""}
    existing = CoverPage.objects.filter(project=project)
    if lock_existing:
        existing = existing.select_for_update()
    covers = {cover.number: cover for batch in batches(numbers)
              for cover in existing.filter(number__in=batch).order_by("pk")}
    # An exact existing number may select one of multiple legacy case variants.
    # Newly created covers have one spelling across all accepted source groups.
    spelling = {}
    for number in sorted(numbers - covers.keys()):
        spelling.setdefault(identity_value(number), number)
    numbers_by_source = {
        number: number if number in covers else spelling[identity_value(number)] for number in numbers
    }
    issues = defaultdict(dict)
    source_rows = defaultdict(set)
    for row in rows:
        cover = row.payload["cover_page"]
        if cover["number"]:
            number = numbers_by_source[cover["number"]]
            source_rows[number].update(row.source_rows)
            if "issue" in cover:
                revision = str(cover["issue"]).strip() if cover["issue"] is not None else ""
                issues[number].setdefault(revision or None, row)
    for revisions in issues.values():
        if len(revisions) > 1:
            revisions.pop(None, None)
    accepted, errors = [], []
    processed = set()
    conflict_positions = {}
    changes = {}
    for row in rows:
        data = dict(row.payload["cover_page"])
        number = data["number"] = numbers_by_source.get(data["number"], "")
        requested = issues.get(number)
        if requested and len(requested) > 1:
            fields = {
                "document_name": row.payload["document_name"],
                "document_no": row.payload.get("document_no"),
                "cover_page_no": number,
                "cover_page_issue": data.get("issue"),
            }
            # Keep the preview linear even when thousands of groups share a cover.
            if number in conflict_positions:
                fields["conflict_report_at"] = conflict_positions[number]
            else:
                fields["conflicting_issues"] = sorted(requested)
                fields["conflicting_cover_rows"] = sorted(source_rows[number])
                conflict_positions[number] = row.positions[0]
            errors.append({
                "row": row.row_number, "source_rows": list(row.source_rows),
                "positions": list(row.positions),
                "document_name": row.payload["document_name"], "document_no": row.payload.get("document_no"),
                "code": "IMPORT_CONFLICTING_COVER_PAGE_ISSUE",
                "fields": fields,
            })
            continue

        action = row.action
        if number:
            data.pop("issue", None)
        if requested is not None and number not in processed:
            processed.add(number)
            revision, revision_source = next(iter(requested.items()))
            cover = covers.get(number)
            if cover is None or (cover.issue or None) != revision:
                data["issue"] = revision
                if action == "unchanged":
                    action = "update"
                if cover is not None:
                    changes[cover.pk] = (len(accepted), cover.issue, revision, revision_source)
        accepted.append(replace(row, payload={**row.payload, "cover_page": data}, action=action))
    warnings, members = _cover_impacts(project, changes, accepted, lock_existing)
    used_numbers = {row.payload["cover_page"]["number"] for row in accepted}
    cover_state = tuple(
        (str(cover.pk), cover.version, cover.issue)
        for number, cover in sorted(covers.items()) if number in used_numbers
    )
    blank_members = _blank_cover_members(project, accepted, covers, lock_existing)
    return tuple(accepted), tuple(errors), warnings, (cover_state, members, blank_members)
