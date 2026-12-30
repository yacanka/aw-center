"""Project-scoped, read-only register checks and safe spreadsheet export."""

from collections import Counter
from io import BytesIO

from django.http import HttpResponse, QueryDict
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.spreadsheet_security import spreadsheet_safe_value
from .dashboard import _dashboard_records
from .document_filters import (
    DATE_FILTER_FIELDS, DATE_FILTER_SUFFIXES, SELECT_FILTER_FIELDS, TEXT_FILTER_FIELDS,
    document_list_queryset,
)
from .models import ComplianceDocument
from .project_scope import ProjectComplianceMixin
from .quality import RULES, UNCHECKED, document_quality


DASHBOARD_FILTERS = {"dashboard_delivery", "dashboard_cat", "dashboard_risk", "dashboard_quality"}
DASHBOARD_SCOPES = {"dashboard_panel", "dashboard_panel_id", "dashboard_ata", "dashboard_cover_page_no"}
REGISTER_FILTERS = (
    TEXT_FILTER_FIELDS | SELECT_FILTER_FIELDS | DASHBOARD_FILTERS | DASHBOARD_SCOPES
    | {"missing_cover_page", "search"}
    | {name + suffix for name in DATE_FILTER_FIELDS for suffix in DATE_FILTER_SUFFIXES}
)


class QualityRequest(serializers.Serializer):
    scope = serializers.ChoiceField(choices=("project", "selected", "filtered"), default="project")
    ids = serializers.ListField(child=serializers.UUIDField(), max_length=10000, required=False)
    filters = serializers.DictField(required=False)

    def validate(self, attrs):
        if attrs["scope"] == "selected" and not attrs.get("ids"):
            raise serializers.ValidationError({"ids": "Select at least one document."})
        if attrs["scope"] == "filtered" and not attrs.get("filters"):
            raise serializers.ValidationError({"filters": "Select at least one filter."})
        return attrs


def _query(project, options):
    if options["scope"] == "filtered":
        params = QueryDict(mutable=True)
        filters = options["filters"]
        if filters.keys() - REGISTER_FILTERS or (filters.keys() & DASHBOARD_SCOPES and not filters.keys() & DASHBOARD_FILTERS):
            raise serializers.ValidationError({"filters": "Unsupported register filter or dashboard scope."})
        for key, value in filters.items():
            values = value if isinstance(value, list) else [value]
            limit = 100 if key in SELECT_FILTER_FIELDS else 1
            if not 1 <= len(values) <= limit or not all(
                isinstance(v, str) and len(v) <= 512 and (v.strip() or key == "dashboard_cat") for v in values
            ):
                raise serializers.ValidationError({"filters": "Invalid filter values."})
            params.setlist(key, values)
        return document_list_queryset(project, params).prefetch_related(None)
    rows = ComplianceDocument.objects.filter(project=project)
    if options["scope"] == "selected":
        ids = set(options["ids"])
        rows = rows.filter(pk__in=ids)
        if rows.count() != len(ids):
            raise serializers.ValidationError({"ids": "Choose documents from this project only."})
    return rows


def quality_report(project, payload):
    request = QualityRequest(data=payload)
    request.is_valid(raise_exception=True)
    today = timezone.localdate()
    checked = affected = 0
    findings = []
    for doc, entries in _dashboard_records(_query(project, request.validated_data)):
        checked += 1
        rules = [key for key, match in document_quality(doc, entries, today).items() if match]
        affected += any(key not in UNCHECKED for key in rules)
        for key in rules:
            findings.append({
                "document_id": str(doc["id"]), "document_name": doc["document_name"],
                "document_no": doc["document_no"] or "", "panel": doc["panel"], "ata": doc["ata"], "rule": key,
            })
    return {"checked": checked, "affected": affected, "results": findings}


def _sheet(book, title, headers, widths):
    sheet = book.create_sheet(title)
    sheet.freeze_panes = "A2"
    cells = []
    for index, (header, width) in enumerate(zip(headers, widths, strict=True), 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
        cell = WriteOnlyCell(sheet, header)
        cell.font = Font(bold=True, color="FFFFFFFF")
        cell.fill = PatternFill("solid", fgColor="FF173047")
        cells.append(cell)
    sheet.append(cells)
    return sheet


def _text(value):
    return spreadsheet_safe_value(ILLEGAL_CHARACTERS_RE.sub("", value))


def _workbook(report):
    counts = Counter(row["rule"] for row in report["results"])
    book = Workbook(write_only=True)
    summary = _sheet(book, "Summary", ["Metric", "Count"], [36, 16])
    summary.append(["Checked documents", report["checked"]])
    summary.append(["Affected documents", report["affected"]])
    summary.append(["Findings", sum(n for k, n in counts.items() if k not in UNCHECKED)])
    summary.append(["Unable to check", sum(counts[k] for k in UNCHECKED)])
    issues = _sheet(book, "Issues", ["Code", "Severity", "Rule", "Count"], [12, 18, 48, 14])
    for key, rule in RULES.items():
        issues.append([*rule, counts[key]])
    data = _sheet(book, "Data", ["Code", "Severity", "Rule", "Document", "Number", "Panel", "ATA", "ID"],
                  [12, 18, 48, 60, 26, 30, 22, 40])
    for row in report["results"]:
        data.append([*RULES[row["rule"]], *(_text(row[k]) for k in (
            "document_name", "document_no", "panel", "ata", "document_id"
        ))])
    data.auto_filter.ref = f"A1:H{len(report['results']) + 1}"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


class QualityView(ProjectComplianceMixin, APIView):
    export = False

    @property
    def required_feature(self):
        return "office" if self.export else None

    def post(self, request, project_slug):
        report = quality_report(self.project, request.data)
        headers = {"Cache-Control": "private, no-store"}
        if not self.export:
            return Response(report, headers=headers)
        headers["Content-Disposition"] = 'attachment; filename="Compliance-Quality.xlsx"'
        return HttpResponse(_workbook(report), headers=headers,
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
