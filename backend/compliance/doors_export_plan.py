"""Build a deterministic, reviewable plan from a project and a DOORS snapshot."""

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace

from django.conf import settings
from django.db.models import OuterRef, Subquery

from integrations.doors.compliance_export import ExportField, TargetUpdate
from jobs.contracts import JobExecutionFailure

from .identity import identity_key, identity_value
from .models import (
    ComplianceDocument, DocumentPurgeAudit, DocumentStatus, DoorsExportBinding, DoorsImportMapping, WorkflowEvent,
)
from .panel_assignments import document_panel_data, with_document_panels
from .workbook_format import workbook_status_label


FIELDS = tuple(ExportField(*definition) for definition in (
    ("document_name", "Object Heading", "text"),
    ("document_no", "Document Number", "string"),
    ("document_issue", "Document Issue", "string"),
    ("company", "Company", "string"),
    ("cover_page_no", "Cover Page Number", "string"),
    ("cover_page_issue", "Cover Page Issue", "string"),
    ("responsible", "Responsible", "text"),
    ("cat", "CAT", "string"),
    ("moc", "MOC", "string"),
    ("mom_no", "MoM Number", "string"),
    ("requirements", "Requirements", "text"),
    ("signature_panel", "Signature Panels", "text"),
    ("panel_assignments", "Panel ATA Assignments", "text"),
    ("status", "Compliance Status", "string"),
    ("effective_date", "Status Effective Date", "date"),
    ("target_date", "Target Date", "date"),
    ("revised_target_date", "Revised Target Date", "date"),
    ("release_date", "Release Date", "date"),
    ("notes", "Notes", "text"),
))
ACTIONS = ("unchanged", "update", "remove", "create", "protected", "conflict")
PREVIEW_TYPE = "compliance_doors_export_preview"


@dataclass(frozen=True)
class SourceDocument:
    id: str
    version: int
    values: dict[str, str]
    panels: tuple[str, ...]


@dataclass(frozen=True)
class ExportPlan:
    preview: dict
    creates: tuple[SourceDocument, ...]
    updates: tuple[TargetUpdate, ...]
    deletes: tuple[int, ...]
    adoptions: dict[str, int]


def as_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(as_json(value)).hexdigest()


def export_fields(project, path):
    """Use the existing module's last verified import aliases where writable."""
    saved = DoorsImportMapping.objects.filter(project=project, module_path=path).values_list("mapping", flat=True).first()
    if not saved:
        return FIELDS
    aliases = {
        key: name for name, key in saved.items()
        if name.strip() == name and 0 < len(name) <= 256 and name.casefold() not in {"object number", "absolute number"}
        and not any(ord(character) < 32 for character in name)
    }
    fields = tuple(replace(field, name=aliases[field.key]) if field.key in aliases else field for field in FIELDS)
    if len({field.name.casefold() for field in fields}) != len(fields):
        raise JobExecutionFailure("The saved DOORS field mapping contains conflicting attribute names.",
                                  "COMPDOC_DOORS_SCHEMA_CONFLICT")
    return fields


def target_fields(snapshot, fields):
    """Keep existing String attributes and mapped names. Create new Responsible fields as Text."""
    if not snapshot.exists:
        return FIELDS
    if snapshot.attributes.get("responsible") == "string":
        return tuple(replace(field, kind="string") if field.key == "responsible" else field for field in fields)
    return fields


def _panel_text(state):
    lines = [
        f'{item["name"]}: {", ".join(item["ata_chapters"])}' if item["ata_chapters"] else item["name"]
        for item in state["panel_assignments"]
    ]
    if state["unassigned_ata_chapters"]:
        lines.append(f'Unassigned ATA: {", ".join(state["unassigned_ata_chapters"])}')
    return "\n".join(lines)


def read_source(project, row_limit):
    """Project the full register without reading unrelated private or derived fields."""
    latest = WorkflowEvent.objects.filter(document_id=OuterRef("pk")).order_by("-sequence")
    labels = dict(DocumentStatus.objects.filter(project=project).values_list("value", "label"))
    queryset = ComplianceDocument.objects.filter(project=project).select_related("panel", "cover_page")
    documents = with_document_panels(queryset.annotate(
        export_effective_date=Subquery(latest.values("effective_date")[:1]),
    ).order_by("id")[:row_limit + 1])
    result = []
    source_bytes = 0
    for document in documents.iterator(chunk_size=100):
        state = document_panel_data(document)
        values = {
            "cover_page_no": document.cover_page.number,
            "cover_page_issue": document.cover_page.issue,
            "effective_date": document.export_effective_date,
            "status": workbook_status_label(document.status, labels),
            "panel_assignments": _panel_text(state),
            "moc": document.moc_text,
            "requirements": "\n".join(document.requirements),
            "signature_panel": "\n".join(document.signature_panel),
        }
        for field in FIELDS:
            raw = values[field.key] if field.key in values else getattr(document, field.key)
            values[field.key] = "" if raw is None else str(raw).replace("\r\n", "\n").replace("\r", "\n")
            if "\x00" in values[field.key]:
                raise JobExecutionFailure("A compliance field contains a character DOORS cannot store.",
                                          "COMPDOC_DOORS_INVALID_VALUE")
        panels = tuple(identity_value(item["name"]) for item in state["panel_assignments"])
        source = SourceDocument(str(document.pk), document.version, values, panels)
        source_bytes += len(as_json(asdict(source)))
        if len(result) >= row_limit or source_bytes > settings.DOORS_MAX_RESULT_BYTES:
            raise JobExecutionFailure("The project exceeds the DOORS export safety limit.", "COMPDOC_DOORS_LIMIT")
        result.append(source)
    return tuple(result)


def _identity(values, panels):
    return identity_key(values.get("document_name"), values.get("document_no"), values.get("company"), panels)


def _target_panels(values, known, max_length):
    """Match exported 'Panel: ATA' lines without guessing between ambiguous labels."""
    names = set()
    for line in (values.get("panel_assignments") or "").splitlines():
        text = identity_value(line)
        if not text:
            continue
        matches = {text} & known
        prefix = text[:max_length + 1]
        matches.update(prefix[:i] for i, char in enumerate(prefix) if char == ":" and prefix[:i] in known)
        if text.startswith("unassigned ata:"):
            if matches:
                return None
            continue
        if len(matches) != 1:
            return None
        names.update(matches)
    return tuple(sorted(names))


def _label(values, object_number=None):
    label = values.get("document_no") or values.get("document_name") or f"Object {object_number}"
    company = (values.get("company") or "").strip()
    panels = (values.get("panel_assignments") or "").splitlines()
    return " · ".join(part for part in (label, company, " / ".join(panels)) if part)


def _incompatible_fields(snapshot, fields):
    return [
        field for field in fields
        if field.key in snapshot.attributes and snapshot.attributes[field.key] != field.kind
    ]


def _pair_sources(source, target_rows, bindings, choices):
    """Prefer existing bindings, then match unique unclaimed rows by document identity."""
    claimed = set(bindings.values())
    target_by_number = {row.absolute_number: row for row in target_rows}
    known = {name for document in source for name in document.panels}
    max_length = max(map(len, known), default=0)
    candidates_by_identity = defaultdict(list)
    for row in target_rows:
        if row.absolute_number not in claimed:
            panels = _target_panels(row.values, known, max_length)
            if panels is not None:
                candidates_by_identity[_identity(row.values, panels)].append(row)
    if choices.keys() - {document.id for document in source}:
        raise JobExecutionFailure("A selected DOORS match is no longer valid.", "COMPDOC_DOORS_MATCH_INVALID")
    for document in source:
        if document.id in bindings:
            if document.id in choices:
                raise JobExecutionFailure("A selected DOORS match is already bound.", "COMPDOC_DOORS_MATCH_INVALID")
            yield document, target_by_number.get(bindings[document.id]), None
            continue
        candidates = candidates_by_identity[_identity(document.values, document.panels)]
        selected = choices.get(document.id)
        if selected is not None:
            candidate = next((row for row in candidates if row.absolute_number == selected), None)
            if candidate is None:
                raise JobExecutionFailure("A selected DOORS match is no longer valid.", "COMPDOC_DOORS_MATCH_INVALID")
            yield document, candidate, None
        elif len(candidates) == 1:
            yield document, candidates[0], None
        else:
            yield document, None, candidates


def build_plan(project, path, snapshot, source, choices, fields):
    """Compare complete snapshots without writing either system or adopting unreviewed rows."""
    stored = list(DoorsExportBinding.objects.filter(module_id=snapshot.module_id)) if snapshot.exists else []
    if any(binding.project_id != project.pk for binding in stored):
        raise JobExecutionFailure("This DOORS module belongs to another export project.", "COMPDOC_DOORS_TARGET_SCOPE")
    bindings = {str(binding.document_id): binding.object_number for binding in stored}
    counts = dict.fromkeys(ACTIONS, 0)
    rows, creates, updates, deletes = [], [], [], []
    adoptions = {}

    def add(action, label, **details):
        counts[action] += 1
        rows.append({"action": action, "document": label, **details})

    labels = {field.key: field.name for field in fields}
    missing = [
        {"name": field.name, "type": field.kind} for field in fields
        if field.key not in snapshot.attributes and (snapshot.exists or field.name != "Object Heading")
    ]
    for field in _incompatible_fields(snapshot, fields):
        add("conflict", field.name, reason=f"Expected {field.kind}, found {snapshot.attributes[field.key]}.")

    legacy_responsible = snapshot.attributes.get("responsible") == "string"
    matched = set()
    pending = set()
    for document, row, candidates in _pair_sources(source, snapshot.rows, bindings, choices):
        label = _label(document.values)
        if legacy_responsible:
            # String cannot hold paragraphs. Refuse oversized writes before touching the module.
            value = document.values["responsible"].replace("\n", ";")
            if len(value.encode("utf-8")) > 968:
                add("conflict", label, document_id=document.id,
                    reason=f'{labels["responsible"]} exceeds the DOORS String limit. Map it to a Text attribute.')
                if row:
                    pending.add(row.absolute_number)
                pending.update(candidate.absolute_number for candidate in candidates or ())
                continue
            document = replace(document, values={**document.values, "responsible": value})
        if candidates:
            pending.update(candidate.absolute_number for candidate in candidates)
            add("conflict", label, document_id=document.id, reason="Multiple existing objects match this document.",
                candidates=[{"object_number": match.absolute_number, "document": _label(match.values, match.absolute_number)}
                            for match in candidates])
        elif row is None and document.id in bindings:
            add("conflict", label, object_number=bindings[document.id], reason="The previously linked object is missing or deleted.")
        elif row is None:
            creates.append(document)
            add("create", label, changes=[{"field": labels[key], "before": "", "after": value}
                                         for key, value in document.values.items() if value])
        else:
            number = row.absolute_number
            if number in matched:
                add("conflict", label, object_number=number, reason="This object matches multiple source documents.")
                continue
            matched.add(number)
            changed = {key: value for key, value in document.values.items() if value != row.values.get(key, "")}
            changes = [{"field": labels[key], "before": row.values.get(key, ""), "after": value}
                       for key, value in changed.items()]
            link_existing = document.id not in bindings
            if link_existing:
                adoptions[document.id] = number
            if changed:
                updates.append(TargetUpdate(number, changed))
            add("update" if changed else "unchanged", label, object_number=number,
                changes=changes, link_existing=link_existing)

    bound_documents = {value: key for key, value in bindings.items()}
    purge_ids = set(map(str, DocumentPurgeAudit.objects.filter(
        project=project, document_id__in=set(bindings) - {document.id for document in source},
    ).values_list("document_id", flat=True)))
    for row in snapshot.rows:
        number = row.absolute_number
        if number in matched or number in pending:
            continue
        label = _label(row.values, number)
        if bound_documents.get(number) in purge_ids:
            if row.can_delete:
                deletes.append(number)
                add("remove", label, object_number=number)
            else:
                add("conflict", label, object_number=number, reason="DOORS does not allow safe deletion of this object.")
        else:
            add("protected", label, object_number=number)

    preview = {
        "type": PREVIEW_TYPE, "module_path": path, "create_module": not snapshot.exists,
        "attributes_to_create": missing, "counts": counts, "rows": rows,
        "can_apply": not counts["conflict"] and bool(not snapshot.exists or missing or creates or updates or deletes or adoptions),
    }
    return ExportPlan(preview, tuple(creates), tuple(updates), tuple(deletes), adoptions)
