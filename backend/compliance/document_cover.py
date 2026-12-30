"""Generate one private cover from the saved document, without allocating a new number."""

from collections import defaultdict

from django.db.models import F, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from awcenter.api_errors import error_response
from excel.cover_pages import build_template_row, load_template_bytes, render_cover_page, resolve_project_label
from orgs.access_policy import has_project_role
from orgs.models import PanelAtaChapter, ResponsibleAssignment
from projects.configuration import ProjectConfigurationError
from projects.cover_templates import CoverTemplateUnavailable, render_project_cover

from .models import ComplianceDocument
from .panel_assignments import document_panel_data, with_document_panels
from .project_scope import ProjectComplianceMixin


def _signatories(project, panels):
    """Resolve each role per chapter, then fall back to panel and project assignments."""
    rows = ResponsibleAssignment.objects.filter(
        Q(panel=None) | Q(panel_id__in=[p["panel"] for p in panels], panel__project=project),
        Q(ata_chapter=None) | Q(ata_chapter__project=project, ata_chapter__panel_id=F("panel_id")),
        project=project, responsibility_role__in=("AS", "CVE"),
    ).values_list("panel_id", "ata_chapter__ata", "responsibility_role", "person__name")
    names = defaultdict(set)
    for panel, chapter, role, name in rows:
        names[panel, chapter, role].add(name)
    result = {}
    for role in ("AS", "CVE"):
        matches = set()
        for entry in panels or [{"panel": None, "ata_chapters": []}]:
            panel = entry["panel"]
            for chapter in entry["ata_chapters"] or [None]:
                matches.update(names[panel, chapter, role] or names[panel, None, role] or names[None, None, role])
        result[role] = ", ".join(sorted(matches))
    return result


def _cover_row(document, user):
    data = document_panel_data(document)
    panels = data["panel_assignments"]
    codes = {code for panel in panels for code in panel["ata_chapters"]}
    disciplines = PanelAtaChapter.objects.filter(
        project=document.project, panel_id__in=[p["panel"] for p in panels], ata__in=codes,
    ).exclude(discipline="").values_list("discipline", flat=True)
    people = {}
    if has_project_role(user, document.project, "organization", "viewer"):
        people = _signatories(document.project, panels)
    fields = {
        "Cover Page Number": document.cover_page.number,
        "Cover Page Issue": document.cover_page.issue,
        "ATA Chapter": ", ".join(sorted(codes.union(data["unassigned_ata_chapters"]))),
        "Disciplines": ", ".join(sorted(set(disciplines))),
        "Technical Document Name": document.document_name,
        "CAT": document.cat or "",
        "Requirements": ", ".join(document.requirements),
        "MoC": document.moc_text or "",
        "Technical Document Number": document.document_no or "",
        "Technical Document Issue": document.document_issue or "",
        "AS Name": people.get("AS", ""),
        "CVE Name": people.get("CVE", ""),
    }
    # A register row has a real project even before an Excel cover rule is configured.
    try:
        label = resolve_project_label(document.cover_page.number)
    except ProjectConfigurationError:
        label = document.project.name
    return build_template_row(fields, label)


class DocumentCoverView(ProjectComplianceMixin, APIView):
    required_feature = "office"

    def get(self, request, project_slug, document_id):
        document = get_object_or_404(
            with_document_panels(ComplianceDocument.objects.select_related("project__cover_template", "panel", "cover_page")),
            pk=document_id, project=self.project, cover_page__project=self.project,
        )
        if not document.cover_page.number.strip() or not (document.cover_page.issue or "").strip():
            return error_response(
                "Save a cover page number and issue before creating the cover page.",
                "COVER_PAGE_INCOMPLETE", response_status=422,
            )
        row = _cover_row(document, request.user)
        try:
            content = render_project_cover(document.project, row)
        except CoverTemplateUnavailable:
            return error_response(
                "The project cover page template could not be used. Contact your project administrator.",
                "COVER_TEMPLATE_UNAVAILABLE", response_status=422,
            )
        return HttpResponse(
            content if content is not None else render_cover_page(row, load_template_bytes()),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": f'attachment; filename="cover-{document.pk}.docx"',
            },
        )
