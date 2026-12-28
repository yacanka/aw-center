"""Read-only project and panel analytics for the canonical compliance aggregate."""

from re import escape

from django.db.models import Exists, F, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from .certification_targets import certification_targets
from .dashboard_analytics import (
    UNASSIGNED_PANEL_NAME, aggregate_dashboard, document_quality, paginate_dashboard_risks, set_document_memberships,
)
from .risk import score_document
from .models import ComplianceDocument, DocumentAtaChapter, DocumentPanel, DocumentStatus, WorkflowEvent


SUMMARY_BUCKETS = ("all", "approved", "issued", "remaining")
UNISSUED_BUCKETS = ("delayed", "expected", "missing_target")
# Match Python's str.strip() character set in both SQLite and PostgreSQL.
CAT_PADDING = "[\x09-\x0d\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]*"


def build_dashboard(project, *, today=None):
    """Aggregate all documents, independent of table pagination.

    ATA, cover page and named-panel analytics share one snapshot so every chart and risk list
    can switch scope together without fetching document bodies in the browser.
    Related events are prefetched in bounded batches; priorities are capped at 25
    per scope. No workflow, history, tracking or document state is mutated.
    """
    current_day = today or timezone.localdate()
    documents = ComplianceDocument.objects.filter(project=project)
    summary = aggregate_dashboard(
        project.slug, _dashboard_records(documents),
        list(DocumentStatus.objects.filter(project=project).values("value", "label")),
        current_day, timezone.now(),
    )
    summary["certification_targets"] = certification_targets(project)
    return summary


def build_dashboard_risk_page(project, query):
    documents = ComplianceDocument.objects.filter(project=project)
    return paginate_dashboard_risks(_dashboard_records(documents), timezone.localdate(), query)


def with_publication_stage(documents):
    return documents.annotate(publication_stage=Subquery(
        DocumentStatus.objects.filter(project_id=OuterRef("project_id"), value=OuterRef("status"))
        .values("publication_stage")[:1]
    ))


def _dashboard_records(documents):
    rows = (
        with_publication_stage(documents).select_related("panel", "cover_page")
        .only(
            "id", "project_id", "document_name", "company", "status", "cat", "moc", "moc_values",
            "document_no", "document_issue", "cover_page__issue",
            "target_date", "revised_target_date", "release_date",
            "panel__id", "panel__name", "panel__ata", "panel__project_id", "cover_page__number", "cover_page__project_id",
        )
        .prefetch_related(Prefetch(
            "workflow_events",
            queryset=WorkflowEvent.objects.only(
                "document_id", "sequence", "status", "effective_date",
            ).order_by("sequence"),
            to_attr="dashboard_events",
        ))
    )
    return (_dashboard_record(doc) for doc in _with_memberships(rows).iterator(chunk_size=500))


def _with_memberships(queryset):
    return queryset.prefetch_related(
        Prefetch("panel_links", queryset=DocumentPanel.objects.select_related("panel"), to_attr="dashboard_panels"),
        Prefetch("ata_links", queryset=DocumentAtaChapter.objects.select_related("panel_chapter"), to_attr="dashboard_atas"),
    )


def _dashboard_record(document):
    legacy_panel = document.panel
    if legacy_panel and legacy_panel.project_id != document.project_id:
        legacy_panel = None
    fields = {
        "id": document.pk,
        "document_name": document.document_name,
        "company": document.company,
        "status": document.status,
        "cat": document.cat,
        "moc": document.moc,
        "moc_values": document.moc_values,
        "publication_stage": document.publication_stage,
        "document_no": document.document_no,
        "document_issue": document.document_issue,
        "cover_page_issue": document.cover_page.issue if document.cover_page.project_id == document.project_id else "",
        "panel_id": legacy_panel.pk if legacy_panel else None,
        "panel": legacy_panel.name if legacy_panel else None,
        "ata": legacy_panel.ata if legacy_panel else None,
        "cover_page_no": document.cover_page.number if document.cover_page.project_id == document.project_id else "",
        "target_date": document.target_date,
        "revised_target_date": document.revised_target_date,
        "release_date": document.release_date,
    }
    set_document_memberships(
        fields,
        ((link.panel_id, link.panel.name) for link in document.dashboard_panels
         if link.panel.project_id == document.project_id),
        ((link.ata, link.panel_chapter.panel_id if link.panel_chapter_id
          and link.panel_chapter.project_id == document.project_id else None)
         for link in document.dashboard_atas),
    )
    return fields, [(event.status, event.effective_date) for event in getattr(document, "dashboard_events", ())]


def filter_dashboard_slice(queryset, *, delivery=None, cat=None, panel=None, panel_id=None, ata=None,
                           cover_page_no=None, risk=None, quality=None):
    """Match an active dashboard slice within an already project-scoped queryset."""
    if panel is not None or panel_id is not None:
        queryset = _filter_panel_scope(queryset, panel, panel_id, ata)
    if cover_page_no is not None:
        queryset = queryset.filter(
            cover_page__project_id=F("project_id"),
            cover_page__number__regex=f"^{CAT_PADDING}{escape(cover_page_no)}{CAT_PADDING}$",
        )
    if cat is not None:
        pattern = f"^{CAT_PADDING}{escape(cat)}{CAT_PADDING}$" if cat else f"^{CAT_PADDING}$"
        category = Q(cat__regex=pattern)
        if not cat:
            category |= Q(cat__isnull=True)
        queryset = queryset.filter(category)
    if risk or quality:
        today = timezone.localdate()
        rows = _with_memberships(with_publication_stage(queryset).select_related("panel", "cover_page"))
        if quality == "out_of_order_dates":
            rows = rows.prefetch_related(Prefetch(
                "workflow_events", queryset=WorkflowEvent.objects.only(
                    "document_id", "sequence", "status", "effective_date",
                ).order_by("sequence"), to_attr="dashboard_events",
            ))
        ids = []
        for doc in rows.iterator(chunk_size=500):
            values, entries = _dashboard_record(doc)
            if risk and score_document(values, today)[1] != risk:
                continue
            if quality and not document_quality(values, entries, today)[quality]:
                continue
            ids.append(doc.pk)
        queryset = queryset.filter(pk__in=ids)
    return _filter_delivery_slice(queryset, delivery) if delivery else queryset


def _filter_panel_scope(queryset, name, panel_id, ata):
    members = DocumentPanel.objects.filter(document_id=OuterRef("pk"), panel__project_id=OuterRef("project_id"))
    chapters = DocumentAtaChapter.objects.filter(document_id=OuterRef("pk"))
    legacy_panel = ~Exists(members) & ~Exists(chapters) & Q(panel__project_id=F("project_id"))
    unassigned = ~Exists(members) & ~legacy_panel
    if panel_id == "unassigned":
        if ata is not None:
            # A document may have both assigned panels and an unresolved ATA.
            chapter = chapters.filter(ata=ata)
            panel_ids = DocumentPanel.objects.filter(
                document_id=OuterRef("document_id"), panel__project_id=OuterRef("document__project_id"),
            ).values("panel_id")
            resolved = chapter.filter(
                panel_chapter__project_id=OuterRef("project_id"), panel_chapter__panel_id__in=panel_ids,
            )
            return queryset.filter(Exists(chapter), ~Exists(resolved))
        return queryset.filter(unassigned)

    matching = members
    if name is not None:
        matching = matching.filter(panel__name=name)
        legacy_panel &= Q(panel__name=name)
    if panel_id is not None:
        matching = matching.filter(panel_id=panel_id)
        legacy_panel &= Q(panel_id=panel_id)
    scope = Q(Exists(matching))
    if ata is not None:
        scope &= Exists(chapters.filter(
            ata=ata, panel_chapter__panel_id=panel_id, panel_chapter__project_id=OuterRef("project_id"),
        ))
        legacy_panel &= Q(panel__ata=ata)
    if name == UNASSIGNED_PANEL_NAME and panel_id is None:
        scope |= unassigned
    return queryset.filter(scope | legacy_panel)


def _filter_delivery_slice(queryset, delivery):
    today = timezone.localdate()
    if delivery == "all":
        return queryset
    if delivery == "approved":
        return queryset.filter(status="authority_approved")
    if delivery == "issued":
        return queryset.filter(release_date__lte=today)
    if delivery.startswith("issued:"):
        status = delivery.removeprefix("issued:")
        statuses = ("unknown", "") if status == "unknown" else (status,)
        return queryset.filter(release_date__lte=today, status__in=statuses)
    unissued = queryset.filter(Q(release_date__isnull=True) | Q(release_date__gt=today)).alias(
        dashboard_target=Coalesce("revised_target_date", "target_date"),
    )
    if delivery == "remaining":
        return unissued
    if delivery == "missing_target":
        return unissued.filter(dashboard_target__isnull=True)
    lookup = "dashboard_target__lt" if delivery == "delayed" else "dashboard_target__gte"
    return unissued.filter(**{lookup: today})
