"""Validated document list queries and the matching field capabilities."""

from django.db.models import Case, Exists, F, Min, OuterRef, Q, When
from django.db.models.functions import Coalesce
from rest_framework import serializers

from .dashboard import UNISSUED_BUCKETS, filter_dashboard_slice
from .dashboard_analytics import QUALITY_KEYS
from .risk import LEVEL_KEYS
from .models import ComplianceDocument, DocumentAtaChapter, DocumentPanel
from .panel_assignments import with_document_panels


TEXT_FILTER_FIELDS = frozenset(
    {
        "document_name",
        "cover_page_no",
        "cover_page_issue",
        "document_no",
        "document_issue",
        "responsible",
        "moc",
        "cat",
        "mom_no",
    }
)
SELECT_FILTER_FIELDS = frozenset({"panel", "panel_name", "ata", "status"})
DATE_FILTER_FIELDS = frozenset(
    {"target_date", "revised_target_date", "release_date", "next_action_due_date", "created_at", "updated_at"}
)
FILTER_FIELD_LOOKUPS = {
    "cover_page_no": "cover_page__number",
    "cover_page_issue": "cover_page__issue",
    "ata": "panel__ata",
    "panel_name": "panel__name",
}
DATE_FILTER_FIELD_LOOKUPS = {
    "created_at": "created_at__date",
    "updated_at": "updated_at__date",
}
ORDERING_FIELDS = {
    **{field: FILTER_FIELD_LOOKUPS.get(field, field) for field in TEXT_FILTER_FIELDS},
    **{field: FILTER_FIELD_LOOKUPS.get(field, field) for field in SELECT_FILTER_FIELDS | DATE_FILTER_FIELDS},
    "ata": "panel__ata",
    "is_archived": "is_archived",
}
DATE_FILTER_SUFFIXES = {"": "", "__not": "", "__gt": "__gt", "__gte": "__gte", "__lt": "__lt", "__lte": "__lte"}


def document_list_queryset(project, query_params):
    """Apply list-only defaults, then filter and order a single project's documents."""
    queryset = with_document_panels(ComplianceDocument.objects.filter(project=project).select_related(
        "project", "panel", "cover_page", "owner", "owner_group"
    ))
    archived = query_params.get("archived")
    if archived not in (None, "", "false", "true", "all"):
        raise serializers.ValidationError(
            {"archived": "Use false, true, or all."}
        )
    if archived == "true":
        queryset = queryset.filter(is_archived=True)
    elif archived != "all":
        queryset = queryset.filter(is_archived=False)
    missing_cover_page = query_params.get("missing_cover_page")
    if missing_cover_page not in (None, "", "true", "false"):
        raise serializers.ValidationError(
            {"missing_cover_page": "Use true or false."}
        )
    if missing_cover_page == "true":
        queryset = queryset.filter(cover_page__number="")
    elif missing_cover_page == "false":
        queryset = queryset.exclude(cover_page__number="")
    search = query_params.get("search", "").strip()[:200]
    if search:
        queryset = queryset.filter(
            Q(document_name__icontains=search)
            | Q(cover_page__number__icontains=search)
            | Q(document_no__icontains=search)
        )
    queryset = _apply_document_filters(queryset, query_params)
    queryset = _apply_dashboard_slice(queryset, query_params)
    return _apply_document_ordering(queryset, query_params.get("ordering"))


def _apply_document_filters(queryset, query_params):
    for field in TEXT_FILTER_FIELDS:
        value = str(query_params.get(field, "")).strip()
        if value:
            queryset = queryset.filter(
                **{f"{FILTER_FIELD_LOOKUPS.get(field, field)}__icontains": value[:200]}
            )
    for field in SELECT_FILTER_FIELDS:
        values = [str(value).strip() for value in query_params.getlist(field) if str(value).strip()]
        if values:
            queryset = _filter_selection(queryset, field, values[:100])
    archived_filter = query_params.get("is_archived")
    if archived_filter is not None:
        queryset = queryset.filter(is_archived=_parse_query_boolean(archived_filter, "is_archived"))
    return _filter_dates(queryset, query_params)


def _filter_selection(queryset, field, values):
    validator = (
        serializers.IntegerField(min_value=1)
        if field == "panel"
        else serializers.CharField(max_length=255 if field == "panel_name" else 128)
    )
    validated = [validator.run_validation(value) for value in values]
    if field == "ata":
        links = DocumentAtaChapter.objects.filter(document_id=OuterRef("pk"), ata__in=validated)
        return queryset.filter(Q(Exists(links)) | Q(panel_snapshot={}, panel__ata__in=validated))
    if field in {"panel", "panel_name"}:
        lookup = "panel_id__in" if field == "panel" else "panel__name__in"
        links = DocumentPanel.objects.filter(document_id=OuterRef("pk"), **{lookup: validated})
        return queryset.filter(Q(Exists(links)) | Q(panel_snapshot={}, **{lookup: validated}))
    return queryset.filter(**{f"{FILTER_FIELD_LOOKUPS.get(field, field)}__in": validated})


def _filter_dates(queryset, query_params):
    date_field = serializers.DateField()
    for field in DATE_FILTER_FIELDS:
        for suffix, lookup_suffix in DATE_FILTER_SUFFIXES.items():
            key = f"{field}{suffix}"
            raw_value = query_params.get(key)
            if raw_value in (None, ""):
                continue
            value = date_field.run_validation(raw_value)
            lookup = f"{DATE_FILTER_FIELD_LOOKUPS.get(field, field)}{lookup_suffix}"
            if suffix == "__not":
                queryset = queryset.exclude(**{lookup: value})
            else:
                queryset = queryset.filter(**{lookup: value})
    return queryset


def _apply_dashboard_slice(queryset, query_params):
    """Read a dashboard slice and its optional panel, ATA or cover page scope.

    Delivery accepts issued:<status> or an unissued bucket. An empty CAT selects
    the unspecified category. The panel scope is a group name or a panel ID.
    """
    delivery = query_params.get("dashboard_delivery")
    cat = query_params.get("dashboard_cat")
    risk = query_params.get("dashboard_risk")
    quality = query_params.get("dashboard_quality")
    if risk is not None:
        serializers.ChoiceField(choices=LEVEL_KEYS).run_validation(risk)
    if quality is not None:
        serializers.ChoiceField(choices=QUALITY_KEYS).run_validation(quality)
    if delivery is None and cat is None and risk is None and quality is None:
        return queryset
    if delivery is not None:
        issued_status = delivery.removeprefix("issued:")
        if delivery not in UNISSUED_BUCKETS and not (
            delivery.startswith("issued:") and 0 < len(issued_status) <= 128
        ):
            raise serializers.ValidationError({"dashboard_delivery": "Invalid delivery bucket."})
        serializers.CharField(max_length=135, trim_whitespace=False).run_validation(delivery)
    if cat is not None:
        cat = serializers.CharField(
            max_length=12, allow_blank=True, trim_whitespace=False,
        ).run_validation(cat)
    panel = query_params.get("dashboard_panel")
    if panel is not None:
        panel = serializers.CharField(max_length=255, trim_whitespace=False).run_validation(panel)
    panel_id = query_params.get("dashboard_panel_id")
    if panel_id is not None and panel_id != "unassigned":
        panel_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(panel_id)
    ata = query_params.get("dashboard_ata")
    if ata is not None:
        if panel_id is None or (panel_id == "unassigned" and panel is not None):
            raise serializers.ValidationError({"dashboard_ata": "Select a panel for this ATA chapter."})
        ata = serializers.CharField(max_length=128, trim_whitespace=False).run_validation(ata)
    cover_page_no = query_params.get("dashboard_cover_page_no")
    if cover_page_no is not None:
        if panel_id is not None or panel is not None:
            raise serializers.ValidationError({"dashboard_cover_page_no": "Choose one dashboard breakdown."})
        cover_page_no = serializers.CharField(max_length=32).run_validation(cover_page_no)
    return filter_dashboard_slice(
        queryset, delivery=delivery, cat=cat, panel=panel, panel_id=panel_id, ata=ata, risk=risk, quality=quality,
        cover_page_no=cover_page_no,
    )


def _apply_document_ordering(queryset, raw_ordering):
    if not raw_ordering:
        return queryset
    descending = str(raw_ordering).startswith("-")
    field = str(raw_ordering)[1:] if descending else str(raw_ordering)
    lookup = ORDERING_FIELDS.get(field)
    if lookup is None:
        raise serializers.ValidationError({"ordering": "Select a supported ordering field."})
    if field in {"ata", "panel_name"}:
        membership = "ata_links__ata" if field == "ata" else "panel_links__panel__name"
        queryset = queryset.alias(membership_order=Coalesce(
            Min(membership), Case(When(panel_snapshot={}, then=F(lookup))),
        ))
        lookup = "membership_order"
    prefix = "-" if descending else ""
    return queryset.order_by(f"{prefix}{lookup}", "id")


def _parse_query_boolean(value, field):
    normalized = str(value).strip().casefold()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise serializers.ValidationError({field: "Use true or false."})


def field_capabilities(field, statuses=()):
    public_field = "cover_page_no" if field == "cover_page" else field
    if public_field in DATE_FILTER_FIELDS:
        filter_kind = "date"
    elif public_field in SELECT_FILTER_FIELDS:
        filter_kind = "select"
    elif public_field == "is_archived":
        filter_kind = "boolean"
    elif public_field in TEXT_FILTER_FIELDS:
        filter_kind = "text"
    else:
        filter_kind = "none"
    choices = []
    option_source = {"panel": "panels", "ata": "atas"}.get(field)
    if field == "status":
        choices = [{"value": item["value"], "label": item["label"]} for item in statuses]
    return {
        "filter_kind": filter_kind,
        "sortable": public_field in ORDERING_FIELDS,
        "choices": choices,
        "option_source": option_source,
    }
