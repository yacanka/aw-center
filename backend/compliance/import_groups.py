"""Expand tabular sources and resolve project-local document groups before validation."""

from collections import defaultdict
from dataclasses import dataclass
import re
from uuid import UUID

from django.db.models import OuterRef, Subquery
from rest_framework.exceptions import ValidationError

from .identity import identity_value
from .import_panels import SourcePanels, panel_names
from .models import ComplianceDocument, CoverPage, WorkflowEvent
from .panel_assignments import document_panel_data, with_document_panels


# A mapped Excel error or formula with no cached result. A genuine blank is None.
UNREADABLE_CELL = object()
ScopedValue = tuple[str, tuple[str, ...], str]


@dataclass
class Fragment:
    row: int
    line: int
    values: dict
    problem: dict | None
    error_code: str = "IMPORT_ROW_INVALID"
    removed_lines: dict | None = None
    panels: tuple[str, ...] = ()

    def reject_identity(self, field, message, code="IMPORT_IDENTITY_CONFLICT"):
        self.problem = {**(self.problem or {}), field: message}
        self.error_code = code

    def key(self, field):
        return identity_value(self.values.get(field))

    def scoped_key(self, field) -> ScopedValue | None:
        """Missing names/numbers stay absent even when a company is specified."""
        value = self.key(field)
        return (self.key("company"), self.panels, value) if value else None


def provenance(parts):
    location = {
        "row": min(p.row for p in parts),
        "source_rows": sorted({p.row for p in parts}),
        "positions": [{"row": p.row, "line": p.line} for p in parts],
    }
    for field in ("document_name", "document_no", "company"):
        values = {str(p.values[field]).strip() for p in parts if p.key(field)}
        if len({identity_value(value) for value in values}) == 1:
            location[field] = min(values)
    return location


def number_text(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value


def normalize_number_label(value):
    value = number_text(value)
    if not isinstance(value, str):
        return value
    value = value.strip()
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value):
        return value
    match = re.search(r"\d+", value)
    return match[0] if match else value


def lines(value):
    if isinstance(value, str):
        if not value.strip():
            return [None]
        return [line.strip() or None for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return [number_text(value)]


def _clean_cells(source):
    """Keep cell errors for the report, excluding their raw values from identity matching."""
    problem = {field: "Resolve the spreadsheet error or recalculate and save the formula before import."
               for field, value in source.items() if value is UNREADABLE_CELL}
    for field, value in source.items():
        if isinstance(value, str) and "\x00" in value:
            problem[field] = "Remove the null character from this field before import."
    values = dict(source)
    for field in problem:
        values[field] = None
    return values, problem


def _remove_redundant_lines(columns, removed):
    """Drop only excess gaps. Never move a value into another document's missing slot."""
    multi = {field: values for field, values in columns.items() if len(values) > 1}
    if not any(None in values for values in multi.values()):
        return
    # A single name may be shared and an entirely blank column is allowed. All
    # populated per-document columns must have the same number of real entries.
    lengths = {sum(value is not None for value in values) for values in multi.values()}
    if len(lengths) != 1:
        return
    count = lengths.pop()
    for field in ("document_no", "document_issue"):
        if count > 1 and field not in multi and columns[field] != [None]:
            return
    gaps_by_size = {}
    for values in multi.values():
        gaps = [i for i, value in enumerate(values, 1) if value is None]
        if gaps_by_size.setdefault(len(values), gaps) != gaps:
            return  # Equal-length columns with different gaps are ambiguous.
    for field, values in multi.items():
        if gaps := gaps_by_size[len(values)]:
            removed[field] = gaps
            columns[field] = [value for value in values if value is not None]


def _validate_document_lines(names, numbers, issues, problem):
    numbered = numbers != [None]
    count = len(numbers) if numbered else len(names)
    if numbered and (None in numbers or len(names) not in (1, count)):
        problem["document_no"] = "Provide consecutive numbers and one shared name or one name per number."
    number_limit = ComplianceDocument._meta.get_field("document_no").max_length
    if any(len(str(value)) > number_limit for value in numbers):
        problem["document_no"] = "A document number exceeds the maximum length."
    if not numbered and count > 1 and None in names:
        problem["document_name"] = "Provide consecutive names for unnumbered documents."
    if issues != [None] and (len(issues) != count or None in issues):
        problem["document_issue"] = "Provide one issue per document or leave the entire cell empty."
    return count


def _normalize_shared_fields(values, count, problem, removed):
    if "company" in values:
        company = number_text(values["company"])
        if isinstance(company, str):
            company = company.strip()
            if len(company.splitlines()) > 1:
                problem["company"] = "Use one company per source row."
        values["company"] = company
    uuid_text = identity_value(values.get("id"))
    if count > 1 and uuid_text:
        problem["id"] = "A UUID identifies one document."
    values["id"] = ""
    if uuid_text:
        try:
            values["id"] = str(UUID(uuid_text))
        except ValueError:
            problem["id"] = "Use a valid document UUID."
    if "cover_page_no" in values:
        values["cover_page_no"] = number_text(values["cover_page_no"])
    for field in ("cover_page_no", "cover_page_issue"):
        entries = lines(values.get(field))
        if len(entries) <= 1:
            continue
        populated = [entry for entry in entries if entry is not None]
        if len(populated) == 1:
            values[field] = populated[0]
            removed[field] = [i for i, entry in enumerate(entries, 1) if entry is None]
        else:
            problem[field] = "Use one shared cover per source row."


def expand(number, source, remaining, *, grouped=True):
    """Expand one row, retaining positional errors even when its columns differ in length."""
    common, problem = _clean_cells(source)
    columns = {key: lines(common.get(key)) for key in ("document_name", "document_no", "document_issue")}
    # When no real number exists, only the names determine the document count.
    if all(identity_value(value) in ("", "tbd") for value in columns["document_no"]):
        columns["document_no"] = [None]
    if grouped and max(map(len, columns.values())) > remaining:
        raise ValidationError({"file": "Document import limit exceeded."}, code="IMPORT_ROW_LIMIT")
    anchor = "document_name" if columns["document_no"] == [None] else "document_no"
    original = columns[anchor]
    removed = {}
    _remove_redundant_lines(columns, removed)
    if not grouped:
        for field, values in columns.items():
            if len(values) > 1:
                problem[field] = "Use one document per row in the editable workbook."
            if field in common:
                common[field] = values[0]
        _normalize_shared_fields(common, 1, problem, removed)
        return [Fragment(number, 1, common, problem or None, removed_lines=removed)]
    names, numbers, issues = columns["document_name"], columns["document_no"], columns["document_issue"]
    # Validate gaps before removing placeholders so mixed cells retain their positions.
    count = _validate_document_lines(names, numbers, issues, problem)
    numbers = [None if identity_value(value) == "tbd" else value for value in numbers]
    _normalize_shared_fields(common, count, problem, removed)

    result = []
    positions = (i for i, value in enumerate(original, 1) if anchor not in removed or value is not None)
    for index, line in enumerate(positions):
        values = dict(common)
        values["document_no"] = numbers[index] if index < len(numbers) else None
        name_index = 0 if len(names) == 1 else index
        values["document_name"] = names[name_index] if name_index < len(names) else None
        if "document_issue" in common:
            values["document_issue"] = issues[index] if index < len(issues) else None
        result.append(Fragment(number, line, values, problem or None, removed_lines=removed))
    return result


def batches(values):
    ordered = sorted(values)
    for start in range(0, len(ordered), 400):
        yield ordered[start:start + 400]


def load_targets(parts, project, lock):
    base = ComplianceDocument.objects.filter(project=project)
    ids = set()
    for field, column in (("document_name_key", "document_name"), ("document_no_key", "document_no"), ("pk", "id")):
        values = {part.key(column) for part in parts} - {""}
        candidates = base.exclude(document_no_key="") if field == "document_no_key" else base
        for batch in batches(values):
            ids.update(candidates.filter(**{field + "__in": batch}).values_list("pk", flat=True))
    latest = WorkflowEvent.objects.filter(document_id=OuterRef("pk")).order_by("-sequence")
    docs = with_document_panels(base.select_related("cover_page", "panel")).annotate(
        latest_workflow_date=Subquery(latest.values("effective_date")[:1])
    )
    cover_query = CoverPage.objects.filter(project=project)
    if lock:
        docs = docs.select_for_update(of=("self",))
        cover_query = cover_query.select_for_update()
    documents = [doc for batch in batches(ids) for doc in docs.filter(pk__in=batch).order_by("pk")]
    covers = defaultdict(list)
    for batch in batches({p.key("cover_page_no") for p in parts} - {""}):
        for cover in cover_query.filter(number_key__in=batch).order_by("pk"):
            covers[cover.number_key].append(cover)
    return documents, covers


def _parse_panel_selection(part):
    try:
        selection = SourcePanels.parse(part.values)
    except ValidationError as error:
        part.problem = {**(part.problem or {}), **error.detail}
        return None
    part.values["panel_assignments"] = selection
    return selection


def _resolve_panel_scopes(parts, documents, by_id):
    """Use exact memberships when supplied. Never guess between panels when omitted."""
    by_number, by_name, drafts = defaultdict(set), defaultdict(set), defaultdict(set)
    for doc in documents:
        scope = by_id[str(doc.pk)]
        by_name[doc.company_key, doc.document_name_key].add(scope)
        if doc.document_no_key:
            by_number[doc.company_key, doc.document_no_key].add(scope)
        else:
            drafts[doc.company_key, doc.document_name_key].add(scope)
    requested = defaultdict(set)
    for part in parts:
        selection = _parse_panel_selection(part)
        if selection is None:
            continue
        uid = part.key("id")
        if selection.names is not None:
            part.panels = panel_names(selection.names)
            if uid in by_id:
                requested[uid].update(part.panels)
            continue
        if uid in by_id:
            part.panels = by_id[uid]
            continue
        company, number = part.key("company"), part.key("document_no")
        names = drafts if number else by_name
        scopes = by_number.get((company, number)) or names.get((company, part.key("document_name")), ())
        if len(scopes) > 1:
            part.reject_identity("panel", "Multiple panel selections match. Provide panels or a document UUID.")
        elif scopes:
            part.panels = next(iter(scopes))
    # Multiple fragments with an explicit UUID describe a single membership set.
    combined = {uid: tuple(sorted(names)) for uid, names in requested.items()}
    for part in parts:
        part.panels = combined.get(part.key("id"), part.panels)


def _valid_references(parts, by_id):
    references = []
    for part in parts:
        uid = part.key("id")
        if uid and uid not in by_id:
            # Fail the batch without revealing whether a missing ID exists in another project.
            if len(parts) > 1:
                raise ValidationError({
                    "id": "Choose documents from this project only.", "code": "IMPORT_DOCUMENT_NOT_FOUND",
                })
            part.reject_identity("id", "Document UUID does not exist in this project.", "IMPORT_DOCUMENT_NOT_FOUND")
        elif uid and "company" not in part.values:
            # Older workbooks did not export this column. Resolve it before grouping.
            part.values["company"] = by_id[uid].company
        if not part.problem or "id" not in part.problem:
            references.append(part)
    return references


@dataclass
class _NumberMatches:
    targets: dict[ScopedValue, ComplianceDocument]
    invalid_numbers: set[ScopedValue]
    invalid_targets: set[UUID]


def _number_claims(references, by_id, by_number):
    """An explicit UUID or existing number takes precedence over draft promotion."""
    claimed = defaultdict(set)
    explicitly_numbered = set()
    for part in references:
        number = part.scoped_key("document_no")
        if not number:
            continue
        if number in by_number:
            claimed[number].add(by_number[number])
        uid = part.key("id")
        if uid in by_id:
            claimed[number].add(by_id[uid])
            explicitly_numbered.add(uid)

    return claimed, explicitly_numbered


def _number_targets(references, by_id, by_number, unnumbered):
    claimed, explicitly_numbered = _number_claims(references, by_id, by_number)
    promotion_drafts = defaultdict(set)
    for name, draft in unnumbered.items():
        promotion_drafts[name].add(draft)
    for part in references:
        uid, name = part.key("id"), part.scoped_key("document_name")
        draft = by_id.get(uid)
        if draft and not draft.document_no_key and uid not in explicitly_numbered and name:
            promotion_drafts[name].add(draft)
    invalid_numbers = set()
    promotion_candidates = defaultdict(set)
    for part in references:
        number = part.scoped_key("document_no")
        if not number or number in claimed:
            continue
        drafts = promotion_drafts.get(part.scoped_key("document_name"), ())
        if len(drafts) > 1:
            invalid_numbers.add(number)
        elif drafts:
            promotion_candidates[number].update(drafts)

    number_targets = {}
    invalid_targets = set()
    for number, matches in (claimed | promotion_candidates).items():
        if len(matches) == 1 and number not in invalid_numbers:
            number_targets[number] = next(iter(matches))
        else:
            invalid_numbers.add(number)
            invalid_targets.update(doc.pk for doc in matches)
    return _NumberMatches(number_targets, invalid_numbers, invalid_targets)


@dataclass
class _NameMatches:
    candidates: dict[ScopedValue, set[tuple]]
    drafts: dict[ScopedValue, set[UUID]]
    competing_drafts: set[UUID]
    proposed_numbers: dict[UUID, set[ScopedValue]]


def _name_matches(references, by_id, unnumbered, numbers, scopes):
    name_candidates = defaultdict(set)
    for doc in by_id.values():
        name_candidates[doc.company_key, scopes[str(doc.pk)], doc.document_name_key].add(("id", doc.pk))
    proposed_numbers = defaultdict(set)
    draft_names = defaultdict(set)
    for part in references:
        name, number = part.scoped_key("document_name"), part.scoped_key("document_no")
        target = by_id.get(part.key("id")) or numbers.targets.get(number)
        if target:
            name_candidates[name].add(("id", target.pk))
            if number:
                proposed_numbers[target.pk].add(number)
            if name and not target.document_no_key:
                draft_names[target.pk].add(name)
        elif number:
            name_candidates[name].add(("number", number))

    # A promoted record loses its priority over numbered namesakes. Resolve
    # sparse rows the same way before and after applying that promotion.
    drafts_by_name = defaultdict(set)
    for name, draft in unnumbered.items():
        if draft.pk not in proposed_numbers:
            for alias in draft_names[draft.pk] | {name}:
                drafts_by_name[alias].add(draft.pk)
    return _NameMatches(
        name_candidates, drafts_by_name, _competing_drafts(drafts_by_name, unnumbered), proposed_numbers,
    )


def _competing_drafts(drafts_by_name, unnumbered):
    competing_drafts = set()
    for name, proposed in drafts_by_name.items():
        owners = proposed.copy()
        if name in unnumbered:
            owners.add(unnumbered[name].pk)
        if len(owners) > 1:
            competing_drafts.update(owners)
    return competing_drafts


def _sparse_key(part, names, ambiguous_names):
    name = part.scoped_key("document_name")
    drafts = names.drafts.get(name, ())
    if len(drafts) == 1:
        return ("id", next(iter(drafts)))
    if not name:
        return ("row", part.row, part.line)
    candidates = names.candidates.get(name, ())
    if len(candidates) == 1:
        return next(iter(candidates))
    if candidates:
        part.reject_identity("document", "Multiple documents have this name. Provide a number or UUID.")
        ambiguous_names.add(name)
    return ("name", name)


def _group_key(part, by_id, numbers, names, ambiguous_names):
    number = part.scoped_key("document_no")
    if number in numbers.invalid_numbers:
        part.reject_identity("document", "This number identifies multiple records in the source.")
        return ("number", number)

    invalid_uuid = part.problem and "id" in part.problem
    target = None if invalid_uuid else by_id.get(part.key("id"))
    target = target or numbers.targets.get(number)
    if target:
        return ("id", target.pk)
    if number:
        return ("number", number)
    if invalid_uuid:
        return ("row", part.row, part.line)
    return _sparse_key(part, names, ambiguous_names)


def _check_target(group, target, numbers, names, ambiguous_names, panels):
    old_name = (target.company_key, panels, target.document_name_key)
    if len({part.key("company") for part in group}) > 1:
        group[0].reject_identity("company", "Conflicting companies would update the same document.")
    elif target.pk in names.competing_drafts:
        group[0].reject_identity("document", "Multiple unnumbered documents would have the same name.")
    elif old_name in ambiguous_names and any(
        part.key("document_name") and part.scoped_key("document_name") != old_name
        for part in group
    ):
        # Moving this candidate away could make a rejected sparse fragment
        # overwrite its namesake on the next import of the same source.
        group[0].reject_identity("document", "Resolve the rows using this document's old name before renaming it.")
    elif target.pk in numbers.invalid_targets or len(names.proposed_numbers.get(target.pk, ())) > 1:
        group[0].reject_identity("document", "Conflicting document numbers or UUIDs would update this record.")


def _candidate_indexes(parts, documents, scopes):
    by_id = {str(doc.pk): doc for doc in documents}
    references = _valid_references(parts, by_id)
    _resolve_panel_scopes(parts, documents, scopes)
    by_number, unnumbered = {}, {}
    for uid, doc in by_id.items():
        if doc.document_no_key:
            by_number[doc.company_key, scopes[uid], doc.document_no_key] = doc
        else:
            unnumbered[doc.company_key, scopes[uid], doc.document_name_key] = doc
    numbers = _number_targets(references, by_id, by_number, unnumbered)
    return by_id, numbers, _name_matches(references, by_id, unnumbered, numbers, scopes)


def document_groups(parts, documents, scopes=None):
    """Match the entire source, so promotions and sparse rows never depend on order."""
    if scopes is None:
        scopes = {str(doc.pk): panel_names(item["name"] for item in document_panel_data(doc)["panel_assignments"])
                  for doc in documents}
    by_id, numbers, names = _candidate_indexes(parts, documents, scopes)
    ambiguous_names = set()
    groups = defaultdict(list)
    for part in parts:
        key = _group_key(part, by_id, numbers, names, ambiguous_names)
        groups[key].append(part)

    result = []
    for key, group in groups.items():
        target = by_id[str(key[1])] if key[0] == "id" else None
        if target:
            _check_target(group, target, numbers, names, ambiguous_names, scopes[str(target.pk)])
        result.append((group, target))
    return result
