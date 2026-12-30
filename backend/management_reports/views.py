"""Authenticated, owner-scoped reporting endpoints."""
from datetime import datetime, timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from management_reports.access import authorized_project, project_options
from management_reports.comparison import compare_report
from management_reports.models import ReportSnapshot
from management_reports.serializers import CaptureSerializer
from management_reports.services import build_report, capture_report, report_list_item, scope_key


def _query_project(request):
    return authorized_project(request.user, request.query_params.getlist("projects"))


def _snapshot(request, pk):
    snapshot = get_object_or_404(ReportSnapshot.objects.filter(owner=request.user), pk=pk)
    authorized_project(request.user, snapshot.project_slugs)
    return snapshot


def _envelope(request, report, explicit_baseline=False):
    baseline = request.query_params.get("baseline") if explicit_baseline else None
    priorities = []
    for item in report["priorities"]:
        # Old report snapshots stay immutable while their public projection uses the current key.
        if "name" in item:
            item = dict(item)
            item.setdefault("document_name", item.pop("name"))
        priorities.append(item)
    report = {**report, "priorities": priorities}
    return {"report": report, "comparison": compare_report(request.user, report, baseline)}


class ReportAdministrator(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_active and (user.is_staff or user.is_superuser)


class ReportView(APIView):
    permission_classes = [IsAuthenticated, ReportAdministrator]


class OptionsView(ReportView):
    def get(self, request):
        return Response({"projects": project_options(request.user)})


class OverviewView(ReportView):
    def get(self, request):
        project = _query_project(request)
        report = build_report(project)
        latest = ReportSnapshot.objects.filter(owner=request.user, scope_key=scope_key(project.slug)).first()
        envelope = _envelope(request, report)
        envelope["capture_schedule"] = {
            "latest": latest.captured_at if latest else None,
            "next_week": latest.week_start + timedelta(days=7) if latest else report["week_start"],
        }
        return Response(envelope)


class ReportsPagination(PageNumberPagination):
    page_size = 20


class ReportsView(ReportView):
    def get(self, request):
        queryset = ReportSnapshot.objects.filter(owner=request.user)
        if "projects" in request.query_params:
            project = _query_project(request)
            queryset = queryset.filter(scope_key=scope_key(project.slug))
        else:
            # Only single-project captures with current read access may appear in history.
            keys = [scope_key(item["slug"]) for item in project_options(request.user)]
            queryset = queryset.filter(scope_key__in=keys)
        if current_id := request.query_params.get("compatible_with"):
            try:
                current = _snapshot(request, UUID(current_id))
            except ValueError:
                raise ValidationError({"compatible_with": "Expected a report UUID."})
            queryset = queryset.filter(scope_key=current.scope_key, schema_version=current.schema_version,
                                       captured_at__lt=current.captured_at)
        if search := request.query_params.get("search", "").strip()[:120]:
            from django.utils.dateparse import parse_date
            criteria = Q(payload__title__icontains=search)
            try:
                day = datetime.strptime(search, "%d.%m.%Y").date() if "." in search else parse_date(search)
            except ValueError:
                day = None
            if day:
                criteria |= Q(captured_at__date=day)
            queryset = queryset.filter(criteria)
        paginator = ReportsPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([report_list_item(item) for item in page])

    def post(self, request):
        values = CaptureSerializer(data=request.data)
        values.is_valid(raise_exception=True)
        data = values.validated_data
        project = authorized_project(request.user, data["project_slugs"])
        key = request.headers.get("Idempotency-Key")
        if key is not None:
            try:
                key = UUID(key)
            except ValueError:
                raise ValidationError({"idempotency_key": "Expected a UUID."})
        with transaction.atomic():
            snapshot = capture_report(request.user, project, data["title"], data["management_note"], key)
            envelope = _envelope(request, snapshot.payload)
        return Response(envelope, status=201)


class ReportDetailView(ReportView):
    def get(self, request, pk):
        return Response(_envelope(request, _snapshot(request, pk).payload, explicit_baseline=True))


class ReportPdfView(ReportView):
    def get(self, request, pk):
        report = _envelope(request, _snapshot(request, pk).payload, explicit_baseline=True)
        from management_reports.pdf import build_report_pdf
        selected = request.query_params.getlist("risk")
        payload = report["report"]
        if selected:
            allowed = {row["document_id"] for row in payload["priorities"]}
            if len(payload["project_slugs"]) != 1 or len(selected) > 2 or not set(selected) <= allowed:
                raise ValidationError({"risk": "Choose up to two risks from a single-project snapshot."})
            payload = {**payload, "priorities": [row for row in payload["priorities"] if row["document_id"] in selected]}
        content = build_report_pdf(payload, report["comparison"])
        response = HttpResponse(content, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="management-report-{pk}.pdf"'
        response["Cache-Control"] = "private, no-store"
        return response
