"""Page the merged event index before loading the evidence for the requested page."""

from uuid import UUID

from django.core import signing
from django.db.models import CharField, F, Q, Value
from django.utils.dateparse import parse_datetime
from django.db.models.functions import Cast
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.utils.urls import remove_query_param, replace_query_param

from awcenter.pagination import StandardResultsSetPagination

from .models import ReviewTask
from .serializers import ReviewTaskSerializer, WorkflowEventSerializer


def activity_index(document, before=None):
    def index(queryset, kind, timestamp, key="pk"):
        index_rows = queryset.order_by().annotate(
            at=F(timestamp), kind_key=Value(kind), row_key=Cast(key, CharField()),
        )
        if before:
            at, cursor_kind, row_key = before
            predicate = Q(at__lt=at)
            if kind == cursor_kind:
                predicate |= Q(at=at, row_key__lt=row_key)
            elif kind < cursor_kind:
                predicate |= Q(at=at)
            index_rows = index_rows.filter(predicate)
        return index_rows.values_list("at", "kind_key", "row_key")

    reviews = document.review_tasks.all()
    return index(document.workflow_events.all(), "workflow", "created_at").union(
        index(reviews, "request", "created_at"),
        index(reviews.filter(decided_at__isnull=False), "decision", "decided_at"),
        index(document.history.all(), "history", "history_date", "history_id"),
        all=True,
    ).order_by("-at", "-kind_key", "-row_key")


def paginated_activity(document, request):
    paginator = StandardResultsSetPagination()
    cursor = request.query_params.get("cursor")
    index = activity_index(document)
    if cursor is None:
        rows = paginator.paginate_queryset(index, request)
        response = paginator.get_paginated_response(activity_items(document, rows))
        more = paginator.page.has_next()
    else:
        try:
            if len(cursor) > 512:
                raise ValueError()
            doc_id, timestamp, kind, key = signing.loads(cursor, salt="compliance.activity")
            if doc_id != str(document.pk):
                raise ValueError()
            before = (parse_datetime(timestamp), kind, key)
        except (ValueError, TypeError, signing.BadSignature) as error:
            raise serializers.ValidationError({"cursor": "Invalid activity cursor."}) from error
        limit = paginator.get_page_size(request)
        window = list(activity_index(document, before)[:limit + 1])
        rows = window[:limit]
        more = len(window) > limit
        response = Response({"count": index.count(), "previous": None, "next": None,
                             "results": activity_items(document, rows)})
    next_cursor = None
    if more and rows:
        at, kind, key = rows[-1]
        next_cursor = signing.dumps([str(document.pk), at.isoformat(), kind, key], salt="compliance.activity")
        base = remove_query_param(request.build_absolute_uri(), "page")
        response.data["next"] = replace_query_param(base, "cursor", next_cursor)
    response.data["next_cursor"] = next_cursor
    return response


def activity_items(document, page):
    def rows(queryset, *kinds):
        field = queryset.model._meta.pk
        ids = [field.to_python(key) for _, kind, key in page if kind in kinds]
        return {row.pk: row for row in queryset.filter(pk__in=ids)}

    histories = rows(document.history.select_related("history_user"), "history")
    events = rows(document.workflow_events.select_related("actor"), "workflow")
    reviews = rows(document.review_tasks.all(), "request", "decision")
    items = []
    for at, kind, key in page:
        if kind == "history":
            row = histories[int(key)]
            data = {
                "history_id": row.history_id, "version": row.version,
                "history_type": row.get_history_type_display(),
                "history_user": str(row.history_user or ""),
                "history_change_reason": row.history_change_reason or "",
            }
        elif kind == "workflow":
            data = WorkflowEventSerializer(events[UUID(key)]).data
        else:
            data = ReviewTaskSerializer(reviews[UUID(key)]).data
            if kind == "request":
                data.update(status=ReviewTask.Status.PENDING, decision_note="", decided_by_username="", decided_at=None)
        items.append({
            "at": serializers.DateTimeField().to_representation(at),
            "type": "review" if kind in ("request", "decision") else kind,
            "data": data,
        })
    return items
