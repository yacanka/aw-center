"""Read-only panel planning for Compliance tabular imports."""

from collections import defaultdict
from dataclasses import dataclass
import json
import re

from rest_framework.exceptions import ValidationError

from orgs.ata import normalize_ata_chapter
from orgs.models import Panel, PanelAtaChapter, normalize_panel_name

from .panel_assignments import (
    MAX_DOCUMENT_ATA_CHAPTERS, MAX_DOCUMENT_PANELS, normalize_document_ata, ordered_panel_data,
)


_EMBEDDED_ATA = re.compile(r"(?<!\w)(?<!\d[-./])(?:\d{2}-\d{2}|\d{4}|\d{2})(?!\w|[-./]\d)")


def _import_ata(value):
    try:
        normalized = normalize_document_ata(value)
        if re.fullmatch(r"\d{2}-\d{2}", normalized):
            return normalized
        raise ValidationError({"ata": "Use an ATA chapter such as 27, 27-00, or 27-10."})
    except ValidationError:
        if not isinstance(value, str):
            raise
        chapters = {normalize_ata_chapter(match[0]) for match in _EMBEDDED_ATA.finditer(value)}
        if len(chapters) != 1:
            raise
        return chapters.pop()


def _parts(value):
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(part.strip() for part in value.splitlines() if part.strip())
    return (value,)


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

    @classmethod
    def parse(cls, source):
        raw = source.get("panel_assignments")
        if raw not in (None, ""):
            return cls._parse_explicit(raw)
        names = tuple(dict.fromkeys(_panel_name(value) for value in _parts(source.get("panel"))))
        chapters = tuple(dict.fromkeys(_import_ata(value) for value in _parts(source.get("ata"))))
        if len(names) > MAX_DOCUMENT_PANELS or len(chapters) > MAX_DOCUMENT_ATA_CHAPTERS:
            raise ValidationError({"panel": "Use at most 100 panel names and 100 ATA chapters per row."})
        return cls(names if "panel" in source else None, chapters if "ata" in source else None)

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
            for name, codes in selection.evidence():
                key = normalize_panel_name(name)
                for code in codes:
                    suggestions[code].add(key)
                    display_names[key].add(name)
        blocked = set()
        for code, owners in suggestions.items():
            if code in known:
                continue
            if len(owners) == 1:
                known[code] = next(iter(owners))
            else:
                blocked.add(code)
        return known, blocked, {key: min(names) for key, names in display_names.items()}

    def resolve(self, selection, prior, known, blocked, displays):
        if selection.names is None and selection.chapters is None:
            return None, ()
        prior_panels = {normalize_panel_name(item["name"]): item for item in prior["panel_assignments"]}
        names = {normalize_panel_name(name): name for name in selection.names} if selection.names is not None else {
            key: item["name"] for key, item in prior_panels.items()
        }
        assigned = {key: set() for key in names}
        unassigned = set(selection.unassigned)
        warnings = []
        if selection.chapters is None:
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
                if selection.names is None and not prior_panels and owner in self.panels:
                    names[owner] = self.panels[owner].name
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
