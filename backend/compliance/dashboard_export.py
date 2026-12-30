"""Public-format Certification Dashboard snapshots from authorized project aggregates."""

from collections import defaultdict
from datetime import datetime

from django.http import JsonResponse
from django.utils import timezone
from django.utils.cache import patch_cache_control
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from orgs.models import ProjectRoleAssignment

from .dashboard import build_dashboard
from .dashboard_access import dashboard_projects


EXPORT_FILENAME = "certification-dashboard.json"
# Only these predefined values may be used verbatim as status keys in a public file.
PUBLIC_STATUSES = frozenset({
    "to_be_issued", "expected", "missing_target", "delayed", "to_be_updated",
    "airworthiness_review", "to_be_re-submitted", "authority_review", "authority_approved", "unknown",
})


class DashboardExportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        slugs = request.query_params.getlist("project")
        if len(slugs) != 1 or not slugs[0] or len(slugs[0]) > 50:
            raise ValidationError({"project": "Select exactly one project."})
        project = dashboard_projects(request.user, ProjectRoleAssignment.Role.VIEWER).filter(slug=slugs[0]).first()
        if project is None:
            raise PermissionDenied({
                "detail": "You do not have access to a Certification Dashboard project.",
                "code": "PROJECT_ROLE_REQUIRED",
            })

        captured_at = timezone.now()
        report_day = timezone.localdate(captured_at, timezone.get_default_timezone())
        response = JsonResponse({
            "schema_version": 1,
            "generated_at": captured_at.isoformat(),
            "projects": [_export_project(build_dashboard(project, today=report_day), "project-01")],
        }, headers={"Content-Disposition": f'attachment; filename="{EXPORT_FILENAME}"'})
        patch_cache_control(response, private=True, no_store=True)
        return response


def _private_order(dimension, value):
    # A public catalog in source order could reveal the original names behind ordinal aliases.
    return salted_hmac(f"compliance.dashboard.export.{dimension}", value, algorithm="sha256").digest()


def _aliases(values, prefix):
    ordered = sorted(set(values), key=lambda value: _private_order(prefix, value))
    width = max(2, len(str(len(ordered))))
    return {value: f"{prefix}-{index:0{width}d}" for index, value in enumerate(ordered, start=1)}


def _export_project(dashboard, project_id):
    status_order = [status["value"] for status in dashboard["statuses"]]
    status_keys = set(status_order) | dashboard["chart_status_counts"].keys()
    status_aliases = {
        **{key: key for key in PUBLIC_STATUSES},
        **_aliases(status_keys - PUBLIC_STATUSES, "status"),
    }
    category_aliases = {**_aliases(filter(None, dashboard["cat_counts"]), "cat"), "": "unspecified"}
    moc_aliases = {**_aliases(filter(None, dashboard["unissued_moc_counts"]), "moc"), "": "unspecified"}
    panels = dashboard["panels"]
    panel_aliases = _aliases(
        (row["panel"] for row in dashboard["panel_groups"] if row["id"] != "unassigned"), "panel",
    )
    ata_aliases = _aliases((row["ata"] for row in panels if row["ata"]), "ata")
    group_atas = defaultdict(set)

    def export_analytics(analytics):
        return _export_analytics(analytics, status_aliases, category_aliases, moc_aliases)

    def panel_alias(row):
        return "unassigned" if row["id"] == "unassigned" else panel_aliases[row["panel"]]

    ordered_panels = sorted(panels, key=lambda row: (panel_alias(row), ata_aliases.get(row["ata"], "")))
    exported_panels = []
    for index, row in enumerate(ordered_panels, start=1):
        panel = panel_alias(row)
        ata = [ata_aliases[row["ata"]]] if row["ata"] else []
        group_atas[panel].update(ata)
        exported_panels.append({
            "id": f"row-{index:02d}", "panel": panel, "ata": ata,
            "analytics": export_analytics(row["analytics"]),
        })

    exported_groups = []
    for row in dashboard["panel_groups"]:
        panel = panel_alias(row)
        exported_groups.append({
            "id": panel, "panel": panel,
            "ata": sorted(group_atas[panel]),
            "analytics": export_analytics(row["analytics"]),
        })

    return {
        "id": project_id,
        "statuses": [key for key in status_order if key in PUBLIC_STATUSES]
        + sorted(status_aliases[key] for key in status_order if key not in PUBLIC_STATUSES),
        "analytics": export_analytics(dashboard),
        "panels": exported_panels,
        "panel_groups": sorted(exported_groups, key=lambda row: row["id"]),
    }


def _export_analytics(analytics, status_aliases, category_aliases, moc_aliases):
    return {
        "total": analytics["total"],
        "chart_status_counts": _counts(analytics["chart_status_counts"], status_aliases),
        "cat_counts": _counts(analytics["cat_counts"], category_aliases),
        "publication": {
            key: {
                "total": analytics["publication"][key]["total"],
                "status_counts": _counts(analytics["publication"][key]["status_counts"], status_aliases),
            }
            for key in ("issued", "not_issued")
        },
        "unissued_moc_counts": _counts(analytics["unissued_moc_counts"], moc_aliases),
        "timeline": _export_timeline(analytics["timeline"]),
        "performance": {
            key: {field: analytics["performance"][key][field] for field in ("filled", "percentage")}
            for key in ("scheduled", "actual", "approved")
        },
    }


def _counts(counts, aliases):
    return dict(sorted((aliases[key], count) for key, count in counts.items()))


def _export_timeline(timeline):
    def point(source):
        return {"x": datetime.strptime(source["x"], "%d.%m.%Y").date().isoformat(), "y": source["y"]}

    return {
        **{
            key: [point(source) for source in timeline[key]]
            for key in ("scheduled", "revised_scheduled", "actual", "today")
        },
        "last_actual": point(timeline["last_actual"]) if timeline["last_actual"] is not None else None,
    }
