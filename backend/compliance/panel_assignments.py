"""Document panel memberships, ATA links and assignment-scoped recipients."""

from django.db.models import Prefetch, Q, prefetch_related_objects
from rest_framework.exceptions import ValidationError

from orgs.ata import normalize_ata_chapter
from orgs.models import Panel, PanelAtaChapter, Person, ResponsibleAssignment, normalize_panel_name

from .models import DocumentAtaChapter, DocumentPanel

MAX_DOCUMENT_PANELS = 100
MAX_DOCUMENT_ATA_CHAPTERS = 100


def _panel_prefetches():
    return (
        Prefetch("panel_links", queryset=DocumentPanel.objects.select_related("panel")),
        Prefetch("ata_links", queryset=DocumentAtaChapter.objects.select_related("panel_chapter")),
    )


def with_document_panels(queryset):
    return queryset.prefetch_related(*_panel_prefetches())


def document_panel_data(document):
    if document is None:
        return {"panel_assignments": [], "unassigned_ata_chapters": []}
    panels = {
        link.panel_id: {"panel": link.panel_id, "name": link.panel.name, "ata_chapters": []}
        for link in document.panel_links.all()
        if link.panel.project_id == document.project_id
    }
    unassigned = []
    for link in document.ata_links.all():
        panel = (
            panels.get(link.panel_chapter.panel_id)
            if link.panel_chapter_id and link.panel_chapter.project_id == document.project_id else None
        )
        if panel is not None:
            panel["ata_chapters"].append(link.ata)
        else:
            unassigned.append(link.ata)
    # Older internal callers can construct a document with the scalar FK.
    if (
        not document.panel_snapshot and not panels and document.panel_id
        and document.panel.project_id == document.project_id
    ):
        panels[document.panel_id] = {
            "panel": document.panel_id, "name": document.panel.name,
            "ata_chapters": [document.panel.ata] if document.panel.ata else [],
        }
    return ordered_panel_data(list(panels.values()), unassigned)


def ordered_panel_data(panels, unassigned):
    return {
        "panel_assignments": sorted(
            [{**panel, "ata_chapters": sorted(set(panel["ata_chapters"]))} for panel in panels],
            key=lambda panel: normalize_panel_name(panel["name"]),
        ),
        "unassigned_ata_chapters": sorted(set(unassigned)),
    }


def normalize_document_ata(value):
    try:
        normalized = normalize_ata_chapter(value)
    except ValueError as error:
        raise ValidationError({"ata": "Use an ATA code such as 27-00 or a digit-free label such as Hardware."}) from error
    if len(normalized) > 128 or any(ord(character) < 32 or ord(character) == 127 for character in normalized):
        raise ValidationError({"ata": "Use a single ATA chapter of at most 128 characters."})
    return normalized


def validate_panel_data(project, panels, unassigned, *, lock=False):
    ids = {entry["panel"] for entry in panels if entry.get("panel") is not None}
    names = {normalize_panel_name(entry["name"]) for entry in panels if entry.get("name")}
    references = Panel.objects.filter(project=project).filter(Q(pk__in=ids) | Q(name_key__in=names))
    if lock:
        references = references.order_by("pk").select_for_update()
    by_id = {panel.pk: panel for panel in references}
    by_name = {panel.name_key: panel for panel in by_id.values()}
    chapter_query = PanelAtaChapter.objects.filter(project=project, panel_id__in=by_id)
    if lock:
        chapter_query = chapter_query.order_by("pk").select_for_update()
    chapters = set(chapter_query.values_list("panel_id", "ata"))
    used_names = set()
    used_chapters = set()
    checked = []
    for entry in panels:
        panel_id = entry.get("panel")
        name = str(entry.get("name") or "").strip()
        panel = by_id.get(panel_id) if panel_id is not None else by_name.get(normalize_panel_name(name))
        if panel_id is not None and panel is None:
            raise ValidationError({"panel_assignments": "Select a panel in this project."})
        if panel is not None:
            name = panel.name
            panel_id = panel.pk
        name_key = normalize_panel_name(name)
        if not name_key or name_key in used_names or any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise ValidationError({"panel_assignments": "Use distinct single-line panel names."})
        used_names.add(name_key)
        codes = {normalize_document_ata(code) for code in entry.get("ata_chapters", ())}
        if used_chapters & codes:
            raise ValidationError({"panel_assignments": "An ATA chapter can belong to only one panel."})
        if any((panel_id, code) not in chapters for code in codes):
            raise ValidationError({"panel_assignments": "Select ATA chapters assigned to this panel."})
        used_chapters.update(codes)
        checked.append({"panel": panel_id, "name": name, "ata_chapters": sorted(codes)})
    unassigned = {normalize_document_ata(code) for code in unassigned}
    if used_chapters & unassigned:
        raise ValidationError({"unassigned_ata_chapters": "An assigned ATA chapter cannot also be unassigned."})
    if len(used_chapters | unassigned) > MAX_DOCUMENT_ATA_CHAPTERS:
        raise ValidationError({"panel_assignments": f"Use at most {MAX_DOCUMENT_ATA_CHAPTERS} ATA chapters per document."})
    return ordered_panel_data(checked, unassigned)


def materialize_panel_data(project, state):
    for item in state["panel_assignments"]:
        if item["panel"] is None:
            panel, _ = Panel.objects.get_or_create(
                project=project, name_key=normalize_panel_name(item["name"]), defaults={"name": item["name"]},
            )
            item["panel"], item["name"] = panel.pk, panel.name
    return state


def store_panel_data(document, state):
    chapter_ids = {
        (panel_id, code): pk for panel_id, code, pk in PanelAtaChapter.objects.filter(
            project=document.project,
            ata__in=[code for item in state["panel_assignments"] for code in item["ata_chapters"]],
        ).values_list("panel_id", "ata", "pk")
    }
    document.ata_links.all().delete()
    document.panel_links.all().delete()
    DocumentPanel.objects.bulk_create([
        DocumentPanel(document=document, panel_id=item["panel"]) for item in state["panel_assignments"]
    ])
    DocumentAtaChapter.objects.bulk_create([
        DocumentAtaChapter(document=document, ata=code, panel_chapter_id=chapter_ids[item["panel"], code])
        for item in state["panel_assignments"] for code in item["ata_chapters"]
    ] + [
        DocumentAtaChapter(document=document, ata=code) for code in state["unassigned_ata_chapters"]
    ])
    if hasattr(document, "_prefetched_objects_cache"):
        for related in ("panel_links", "ata_links"):
            document._prefetched_objects_cache.pop(related, None)


def recipient_assignments(panel_ids):
    return ResponsibleAssignment.objects.filter(panel_id__in=panel_ids).exclude(person__email="")


def eligible_responsibles(document=None, assignments=None):
    if assignments is None:
        if document is not None:
            prefetch_related_objects([document], *_panel_prefetches())
        assignments = document_panel_data(document)["panel_assignments"]
    panel_ids = {item["panel"] for item in assignments if item["panel"] is not None}
    if not panel_ids:
        return Person.objects.none()
    scope = Q(ata_chapter__isnull=True)
    for item in assignments:
        if item["panel"] is not None and item["ata_chapters"]:
            scope |= Q(
                panel_id=item["panel"], ata_chapter__ata__in=item["ata_chapters"],
            )
    return Person.objects.filter(pk__in=recipient_assignments(panel_ids).filter(scope).values("person_id"))
