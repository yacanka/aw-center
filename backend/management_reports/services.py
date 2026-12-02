"""Server-calculated portfolio metrics and immutable report capture."""

import hashlib
from uuid import UUID, uuid5

from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Subquery
from rest_framework.exceptions import APIException
from datetime import timedelta

from django.utils import timezone

from compliance.dashboard import build_dashboard
from compliance.compdoc_operations_summary import build_operational_summary
from compliance.models import ComplianceDocument, WorkflowEvent
from management_reports.models import ReportSnapshot

SCHEMA_VERSION = 1
METRIC_KEYS = (
    "document_count",
    "issued_count",
    "approved_count",
    "approval_percentage",
    "scheduled_count",
    "schedule_variance",
    "high_risk_count",
    "action_overdue_count",
    "action_due_soon_count",
    "unassigned_count",
    "pending_review_count",
    "pending_approval_count",
    "data_quality_issue_count",
)


def scope_key(slugs):
    return hashlib.sha256(",".join(sorted(slugs)).encode("utf-8")).hexdigest()


def monday_of(value):
    return value - timedelta(days=value.weekday())


def build_report(definitions, title="Executive summary", management_note=""):
    """Capture current metrics using the existing dashboard definitions."""
    captured_at = timezone.now()
    projects, priorities = [], []
    for definition in definitions:
        metrics, project_priorities = _project_report(
            definition, timezone.localdate(captured_at)
        )
        projects.append({
            "slug": definition.slug,
            "display_name": definition.name,
            **metrics,
        })
        priorities.extend(project_priorities)
    totals = {key: sum(item[key] for item in projects) for key in METRIC_KEYS}
    totals["approval_percentage"] = _percentage(
        totals["approved_count"], totals["document_count"]
    )
    priorities.sort(key=lambda item: (
        -item["score"], -item["stage_age_days"],
        item["document_name"].casefold(), item["document_id"],
    ))
    return {
        "id": None,
        "title": title,
        "management_note": management_note,
        "captured_at": captured_at.isoformat(),
        "week_start": monday_of(timezone.localdate(captured_at)).isoformat(),
        "schema_version": SCHEMA_VERSION,
        "project_slugs": sorted(item.slug for item in definitions),
        "totals": totals,
        "projects": projects,
        "priorities": priorities[:5],
    }


class CaptureConflict(APIException):
    status_code = 409
    default_code = "REPORT_CAPTURE_CONFLICT"
    default_detail = "This operation key was already used for a different capture."


def capture_report(user, definitions, title, management_note, operation_key=None):
    """Persist only server-calculated metrics and the validated author inputs."""
    identity = {}
    project_slugs = sorted(project.slug for project in definitions)
    if operation_key:
        namespace = UUID("61029a97-6630-4f9b-a59c-b6cba7e35f5a")
        identity["pk"] = uuid5(namespace, f"{user.pk}:{operation_key}")

    def existing_capture():
        existing = ReportSnapshot.objects.filter(owner=user, **identity).first()
        if existing and (existing.project_slugs != project_slugs or
                         existing.payload["title"] != title or
                         existing.payload["management_note"] != management_note):
            raise CaptureConflict()
        return existing

    if identity and (existing := existing_capture()):
        return existing
    report = build_report(definitions, title, management_note)
    snapshot = ReportSnapshot(
        **identity,
        owner=user,
        captured_at=report["captured_at"],
        week_start=report["week_start"],
        schema_version=report["schema_version"],
        scope_key=scope_key(report["project_slugs"]),
        project_slugs=report["project_slugs"],
        payload=report,
    )
    report["id"] = str(snapshot.pk)
    try:
        with transaction.atomic():
            snapshot.save(force_insert=True)
    except IntegrityError:
        if identity and (existing := existing_capture()):
            return existing
        raise
    return snapshot


def report_list_item(snapshot):
    return {
        "id": str(snapshot.pk),
        "title": snapshot.payload["title"],
        "captured_at": snapshot.captured_at.isoformat(),
        "week_start": snapshot.week_start.isoformat(),
        "schema_version": snapshot.schema_version,
        "project_slugs": snapshot.project_slugs,
    }


def _project_report(definition, today):
    dashboard = build_dashboard(definition, today=today)
    operations = build_operational_summary(definition, today=today)
    metrics = _metrics(dashboard, operations)
    priorities = dashboard["risk"]["priorities"][:5]
    documents = ComplianceDocument.objects.filter(
        project=definition,
        pk__in=[item["document_id"] for item in priorities],
        is_archived=False,
    ).select_related("owner", "owner_group").annotate(
        decision_reference=Subquery(WorkflowEvent.objects.filter(document_id=OuterRef("pk"))
                                    .order_by("-sequence").values("pk")[:1])
    )
    context = {str(item.pk): item for item in documents}
    return metrics, [
        _priority(item, definition, context[item["document_id"]])
        for item in priorities if item["document_id"] in context
    ]


def _metrics(dashboard, operations):
    metrics = {
        "document_count": dashboard["total"],
        "issued_count": dashboard["performance"]["actual"]["filled"],
        "approved_count": dashboard["performance"]["approved"]["filled"],
        "scheduled_count": dashboard["performance"]["scheduled"]["filled"],
        "high_risk_count": sum(dashboard["risk"]["counts"][level] for level in ("high", "very_high")),
        "action_overdue_count": operations["action_overdue"],
        "action_due_soon_count": operations["action_due_soon"],
        "unassigned_count": operations["unassigned"],
        "pending_review_count": operations["pending_review"],
        "pending_approval_count": operations["pending_approval"],
        "data_quality_issue_count": dashboard["data_quality"]["issue_count"],
    }
    metrics["approval_percentage"] = _percentage(
        metrics["approved_count"], metrics["document_count"]
    )
    metrics["schedule_variance"] = metrics["issued_count"] - metrics["scheduled_count"]
    return metrics


def _priority(item, definition, document):
    owner = None
    if document.owner:
        owner = document.owner.get_username()
    elif document.owner_group:
        owner = document.owner_group.name
    fields = ("document_id", "document_name", "status", "score", "level", "stage_age_days")
    return {
        **{key: item[key] for key in fields},
        "project_slug": definition.slug,
        "project_name": definition.name,
        "reason": "; ".join(signal["detail"] for signal in item["signals"]),
        "owner": owner,
        "decision_reference": str(document.decision_reference) if document.decision_reference else None,
        "next_action_due_date": (
            document.next_action_due_date.isoformat()
            if document.next_action_due_date else None
        ),
    }


def _percentage(approved, count):
    return round(approved * 100 / count, 1) if count else 0.0
