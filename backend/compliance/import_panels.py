"""Read-only panel planning for Compliance tabular imports."""

from collections import defaultdict
from dataclasses import dataclass, replace
import json
import re

from rest_framework.exceptions import ValidationError

from orgs.ata import normalize_ata_chapter
from orgs.models import Panel, PanelAtaChapter, normalize_panel_name

from .panel_assignments import (
    MAX_DOCUMENT_ATA_CHAPTERS, MAX_DOCUMENT_PANELS, normalize_document_ata, ordered_panel_data,
)


# Normalize whole numeric chains so malformed codes cannot yield a partial chapter.
_ATA_SEPARATOR = re.compile(r"(?<=\d)(?:[^\w,;\r\n]|_)++(?=\d)")
_EMBEDDED_ATA = re.compile(r"(?<!\w)(?<!\d-)(?:\d{2}-\d{2}|\d{4}|\d{2})(?!\w|-\d)")


def _import_ata(value, corrections):
    # Excel may have stored a four-digit chapter as a number, dropping its first zero.
    text = str(int(value)) if isinstance(value, float) and value.is_integer() else str(value).strip()
    if re.fullmatch(r"[0-9]{3}", text):
        code = normalize_document_ata("0" + text)
        corrections.add(f"{text} → 0{text} ({code})")
        return code
    try:
        return normalize_document_ata(value)
    except ValidationError:
        if not isinstance(value, str):
            raise
        normalized = _ATA_SEPARATOR.sub("-", value)
        chapters = {normalize_ata_chapter(match[0]) for match in _EMBEDDED_ATA.finditer(normalized)}
        if len(chapters) != 1:
            raise
        return chapters.pop()


def _parts(value):
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(part.strip() for part in value.splitlines() if part.strip())
    return (value,)


def panel_names(names):
    return tuple(sorted({normalize_panel_name(name) for name in names}))


def _import_panel_name(value, original_names):
    # Existing catalog names can contain the numeric prefix stripped from new input.
    name = str(value).strip()
    if name in original_names:
        return name
    return _panel_name(re.sub(r"^[0-9]+ *- *", "", name, count=1))


def _panel_name(value):
    name = str(value).strip()
    if not name or len(name) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise ValidationError({"panel": "Use single-line panel names of at most 255 characters."})
    return name


@dataclass(frozen=True, slots=True)
class SourcePanels:
    names: tuple[str, ...] | None
    chapters: tuple[str, ...] | None
    exact: tuple[tuple[str, tuple[str, ...]], ...] = ()
    unassigned: tuple[str, ...] = ()
    explicit: bool = False
    parts: tuple = ()
    ata_corrections: tuple[str, ...] = ()

    @classmethod
    def parse(cls, source):
        raw = source.get("panel_assignments")
        if isinstance(raw, cls):
            return raw
        exported = cls._parse_explicit(raw) if raw not in (None, "") else None
        original_names = set(exported.names) if exported else set()
        names = tuple(dict.fromkeys(
            _import_panel_name(value, original_names) for value in _parts(source.get("panel"))
        ))
        corrections = set()
        chapters = tuple(dict.fromkeys(_import_ata(value, corrections) for value in _parts(source.get("ata"))))
        notices = tuple(sorted(corrections))
        if exported:
            # Omitted columns carry no edit. A mapped blank explicitly clears the field.
            if "panel" not in source:
                names = exported.names
            original_chapters = exported.chapters + exported.unassigned
            if "ata" not in source:
                chapters = original_chapters
            if set(names) == original_names and set(chapters) == set(original_chapters):
                return replace(exported, ata_corrections=notices)
        if len(names) > MAX_DOCUMENT_PANELS or len(chapters) > MAX_DOCUMENT_ATA_CHAPTERS:
            raise ValidationError({"panel": "Use at most 100 panel names and 100 ATA chapters per row."})
        structured = "panel_assignments" in source
        return cls(names if structured or "panel" in source else None,
                   chapters if structured or "ata" in source else None, ata_corrections=notices)

    @classmethod
    def from_workbook_pairs(cls, pairs):
        """Keep exact panel names, memberships without chapters and unattached ATA values."""
        names = {}
        chapters = defaultdict(list)
        owners = {}
        corrections = set()
        for panel, ata in pairs:
            key = None
            if panel not in (None, ""):
                name = _panel_name(panel)
                key = normalize_panel_name(name)
                if key in names and names[key] != name:
                    raise ValidationError({"panel": "Use the same spelling for each panel."})
                names[key] = name
            if ata not in (None, ""):
                code = _import_ata(ata, corrections)
                if code in owners and owners[code] != key:
                    raise ValidationError({"ata": "Assign each ATA to at most one panel."})
                if code not in owners:
                    chapters[key].append(code)
                    owners[code] = key
        if len(names) > MAX_DOCUMENT_PANELS or len(owners) > MAX_DOCUMENT_ATA_CHAPTERS:
            raise ValidationError({"panel": "Use at most 100 panels and 100 ATA chapters per document."})
        exact = tuple((name, tuple(chapters[key])) for key, name in names.items())
        assigned = tuple(code for _, codes in exact for code in codes)
        return cls(tuple(names.values()), assigned, exact, tuple(chapters[None]), explicit=True,
                   ata_corrections=tuple(sorted(corrections)))

    @classmethod
    def _parse_explicit(cls, raw):
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or set(data) != {"panel_assignments", "unassigned_ata_chapters"}:
                raise ValueError
            items = data["panel_assignments"]
            unassigned = data["unassigned_ata_chapters"]
            if not isinstance(items, list) or not isinstance(unassigned, list) or len(items) > MAX_DOCUMENT_PANELS:
                raise ValueError
            exact = []
            for item in items:
                if not isinstance(item, dict) or set(item) != {"name", "ata_chapters"} or not isinstance(item["name"], str):
                    raise ValueError
                if not isinstance(item["ata_chapters"], list):
                    raise ValueError
                exact.append((_panel_name(item["name"]), tuple(normalize_document_ata(code) for code in item["ata_chapters"])))
            names = tuple(name for name, _ in exact)
            codes = [code for _, chapters in exact for code in chapters]
            blanks = tuple(normalize_document_ata(code) for code in unassigned)
            if len({normalize_panel_name(name) for name in names}) != len(names):
                raise ValueError
            if (
                len(codes) + len(blanks) > MAX_DOCUMENT_ATA_CHAPTERS
                or len(set(codes + list(blanks))) != len(codes) + len(blanks)
            ):
                raise ValueError
        except (TypeError, ValueError, RecursionError) as error:
            raise ValidationError({"panel_assignments": "Use valid exported panel and ATA assignments."}) from error
        return cls(names, tuple(codes), tuple(exact), blanks, explicit=True)

    @classmethod
    def combine(cls, selections):
        if len(selections) == 1:
            return selections[0]
        def union(field):
            values = [getattr(item, field) for item in selections if getattr(item, field) is not None]
            return tuple(sorted({v for value in values for v in value})) if values else None
        names, codes = union("names"), union("chapters")
        explicit_unassigned = set(union("unassigned") or ()) - set(codes or ())
        if (len({normalize_panel_name(v) for v in names or ()}) > MAX_DOCUMENT_PANELS
                or len(set(codes or ()) | explicit_unassigned) > MAX_DOCUMENT_ATA_CHAPTERS):
            raise ValidationError({"panel": "Use at most 100 panels and 100 ATA chapters per document."})
        evidence = tuple(pair for selection in selections for pair in selection.evidence())
        return cls(names, codes, evidence, tuple(sorted(explicit_unassigned)), explicit=True, parts=tuple(selections))

    def evidence(self):
        if self.explicit:
            return self.exact
        if self.names and len({normalize_panel_name(name) for name in self.names}) == 1:
            return ((self.names[0], self.chapters or ()),)
        return ()


class ImportPanels:
    def __init__(self, project, *, lock_existing=False):
        panels = Panel.objects.filter(project=project).order_by("pk")
        chapters = PanelAtaChapter.objects.filter(project=project).order_by("pk")
        if lock_existing:
            panels = panels.select_for_update()
            chapters = chapters.select_for_update()
        self.panels = {panel.name_key: panel for panel in panels}
        self.catalog = {chapter.ata: chapter.panel_id for chapter in chapters}
        self.by_id = {panel.pk: key for key, panel in self.panels.items()}
        self.snapshot = (
            tuple((panel.pk, panel.name) for panel in self.panels.values()),
            tuple(self.catalog.items()),
        )

    def confirmed_pairs(self, selections):
        suggestions = defaultdict(set)
        display_names = defaultdict(set)
        known = {code: self.by_id[panel_id] for code, panel_id in self.catalog.items()}
        for selection in selections:
            for name in selection.names or ():
                display_names[normalize_panel_name(name)].add(name)
            for name, codes in selection.evidence():
                key = normalize_panel_name(name)
                for code in codes:
                    suggestions[code].add(key)
        blocked = set()
        for code, owners in suggestions.items():
            if code in known:
                continue
            if len(owners) == 1:
                known[code] = next(iter(owners))
            else:
                blocked.add(code)
        return known, blocked, {key: min(names) for key, names in display_names.items()}

    def resolve_all(self, inputs):
        known, blocked, displays = self.confirmed_pairs(selection for selection, _ in inputs)
        # Pairs inferred by elimination will enter the catalog on confirmation.
        # Use them in this preview too, revisiting only documents that cite them.
        references = defaultdict(set)
        for index, (selection, _) in enumerate(inputs):
            for code in selection.chapters or ():
                references[code].add(index)
        choices = [None] * len(inputs)
        pending = range(len(inputs))
        while pending:
            inferred = defaultdict(set)
            for index in pending:
                selection, old = inputs[index]
                state, unresolved = self.resolve(selection, old, known, blocked, displays)
                choices[index] = old, state, unresolved
                if state is None:
                    continue
                for item in state["panel_assignments"]:
                    key = normalize_panel_name(item["name"])
                    for code in item["ata_chapters"]:
                        if code not in known and code not in blocked:
                            inferred[code].add(key)
            pending = set()
            for code, owners in inferred.items():
                if len(owners) == 1:
                    known[code] = next(iter(owners))
                else:
                    blocked.add(code)
                pending.update(references[code])
        return choices

    def resolve(self, selection, prior, known, blocked, displays):
        if selection.parts:
            return self._resolve_parts(selection.parts, prior, known, blocked, displays)
        if selection.names is None and selection.chapters is None:
            return None, ()
        prior_panels = {
            normalize_panel_name(item["name"]): item for item in prior["panel_assignments"]
        } if prior is not None else {}
        names = {normalize_panel_name(name): name for name in selection.names} if selection.names is not None else {
            key: item["name"] for key, item in prior_panels.items()
        }
        assigned = {key: set() for key in names}
        unassigned = set(selection.unassigned)
        warnings = []
        if selection.chapters is None:
            if prior is not None:
                unassigned.update(prior["unassigned_ata_chapters"])
            for key, item in prior_panels.items():
                (assigned[key] if key in assigned else unassigned).update(item["ata_chapters"])
        else:
            configured = {
                code: normalize_panel_name(name) for name, chapters in selection.exact for code in chapters
            }
            pending = []
            for code in selection.chapters:
                confirmed = known.get(code)
                owner = configured.get(code, confirmed)
                if selection.names is None and prior is None and owner is not None:
                    names[owner] = self.panels[owner].name if owner in self.panels else displays[owner]
                    assigned.setdefault(owner, set())
                if owner in assigned and (confirmed is None or confirmed == owner) and code not in blocked:
                    assigned[owner].add(code)
                elif owner is not None or code in blocked:
                    unassigned.add(code)
                    warnings.append(code)
                else:
                    pending.append(code)
            remaining = [key for key, codes in assigned.items() if not codes]
            candidates = remaining or list(assigned)
            if len(candidates) == 1:
                assigned[candidates[0]].update(pending)
            else:
                unassigned.update(pending)
                warnings.extend(pending)
        return ordered_panel_data([
            {
                "panel": self.panels[key].pk if key in self.panels else None,
                "name": self.panels[key].name if key in self.panels else displays.get(key, name),
                "ata_chapters": assigned[key],
            }
            for key, name in names.items()
        ], unassigned), tuple(sorted(set(warnings)))

    def _resolve_parts(self, selections, prior, known, blocked, displays):
        memberships = {}
        owners = defaultdict(set)
        allowed = {}
        explicitly_unassigned = set()
        unassigned = set()
        warnings = set()
        present = False
        for selection in selections:
            state, unresolved = self.resolve(selection, prior, known, blocked, displays)
            if state is None:
                continue
            present = True
            warnings.update(unresolved)
            explicitly_unassigned.update(selection.unassigned)
            if selection.names:
                keys = {normalize_panel_name(name) for name in selection.names}
                explicit = {code: {normalize_panel_name(name)} for name, codes in selection.exact for code in codes}
                for code in unresolved:
                    candidates = explicit.get(code, keys)
                    allowed[code] = allowed[code] & candidates if code in allowed else candidates
            unassigned.update(state["unassigned_ata_chapters"])
            for item in state["panel_assignments"]:
                key = normalize_panel_name(item["name"])
                membership = memberships.setdefault(key, {**item, "ata_chapters": []})
                membership["name"] = min(item["name"], membership["name"])
                for code in item["ata_chapters"]:
                    owners[code].add(key)
        if not present:
            return None, ()
        for code, keys in owners.items():
            if len(keys) == 1 and keys <= allowed.get(code, keys) and code not in explicitly_unassigned:
                memberships[next(iter(keys))]["ata_chapters"].append(code)
                unassigned.discard(code)
                warnings.discard(code)
            else:
                unassigned.add(code)
                warnings.add(code)
        return ordered_panel_data(list(memberships.values()), unassigned), tuple(sorted(warnings))

    def changes(self, states):
        names = {}
        pairs = {}
        for state in states:
            if state is None:
                continue
            for item in state["panel_assignments"]:
                name = item["name"]
                key = normalize_panel_name(name)
                names[key] = min(names.get(key, name), name)
                for code in item["ata_chapters"]:
                    pairs[code] = key
        with_chapters = set(pairs.values())
        return tuple(
            {
                "ata": code, "old_name": None, "new_name": names[key], "action": "create",
                **({"panel_id": self.panels[key].pk} if key in self.panels else {}),
            }
            for code, key in sorted(pairs.items()) if code not in self.catalog
        ) + tuple(
            {"ata": "", "old_name": None, "new_name": names[key], "action": "create"}
            for key in sorted(names.keys() - self.panels.keys() - with_chapters)
        )


def apply_panel_changes(changes, project):
    planned = {}
    for change in changes:
        name = change["new_name"]
        key = normalize_panel_name(name)
        panel = planned.get(key)
        if panel is None:
            panel = (
                Panel.objects.get(project=project, pk=change["panel_id"])
                if change.get("panel_id") is not None
                else Panel.objects.create(project=project, name=name)
            )
            planned[key] = panel
        if change["ata"]:
            PanelAtaChapter.objects.create(project=project, panel=panel, ata=change["ata"])
    return {panel.name_key: panel.pk for panel in Panel.objects.filter(project=project)}
