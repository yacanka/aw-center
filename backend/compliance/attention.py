"""Compliance-owned Action Center projections."""

from datetime import datetime, time, timedelta

from django.db.models import F
from django.utils import timezone

from orgs.access_policy import authorized_project_ids
from orgs.models import ProjectRoleAssignment

from .models import ComplianceDocument, NotificationLog, ReviewTask, TrackingProfile


def compliance_attention_items(user, item_factory, visible):
    project_ids = authorized_project_ids(
        user, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.VIEWER
    )
    boundary = timezone.localdate() + timedelta(days=7)
    documents = ComplianceDocument.objects.filter(
        owner=user, project_id__in=project_ids, is_archived=False,
        next_action_due_date__lte=boundary,
    ).select_related("project").order_by("next_action_due_date", "pk")
    tasks = ReviewTask.objects.filter(
        assignee=user, status=ReviewTask.Status.PENDING, due_date__lte=boundary,
        document__project_id__in=project_ids, document__is_archived=False,
        source_version=F("document__version"),
    ).select_related("document__project").order_by("due_date", "pk")
    revisions = TrackingProfile.objects.filter(
        document__owner=user, document__project_id__in=project_ids,
        document__is_archived=False, docproof_status="revision_available",
    ).select_related("document__project").order_by("docproof_checked_at", "pk")
    failures = NotificationLog.objects.filter(
        profile__document__owner=user, profile__document__project_id__in=project_ids,
        profile__document__is_archived=False, status=NotificationLog.Status.FAILED,
    ).select_related("profile__document__project").order_by("next_attempt_at", "pk")
    return [
        *visible(documents, lambda doc: _owner_item(item_factory, doc)),
        *visible(tasks, lambda task: _review_item(item_factory, task)),
        *visible(revisions, lambda profile: _revision_item(item_factory, profile)),
        *visible(failures, lambda log: _notification_failure_item(item_factory, log)),
    ]


def first_assignment(user):
    project_ids = authorized_project_ids(user, ProjectRoleAssignment.Domain.COMPLIANCE,
                                         ProjectRoleAssignment.Role.VIEWER)
    task = ReviewTask.objects.filter(
        assignee=user, status=ReviewTask.Status.PENDING, document__project_id__in=project_ids,
        document__is_archived=False, source_version=F("document__version"),
    ).select_related("document__project").order_by(F("due_date").asc(nulls_last=True), "pk").first()
    if task:
        return {"label": f"Open assigned {task.kind}: {task.document.document_name}",
                "path": f"/compdocs/{task.document.project.slug}?document={task.document_id}&workspace=reviews"}
    doc = ComplianceDocument.objects.filter(owner=user, project_id__in=project_ids, is_archived=False
        ).select_related("project").order_by(F("next_action_due_date").asc(nulls_last=True), "pk").first()
    if doc:
        return {"label": f"Open your document: {doc.document_name}",
                "path": f"/compdocs/{doc.project.slug}?document={doc.pk}&workspace=ownership"}
    return None


def _owner_item(item_factory, document):
    overdue = document.next_action_due_date < timezone.localdate()
    return item_factory(
        identifier=f"compliance-owner:{document.pk}",
        kind="compliance_owner",
        severity="critical" if overdue else "warning",
        title=f"Document action: {document.document_name}",
        detail="Owner action is overdue." if overdue else "Owner action is due within seven days.",
        guidance="Review ownership, deadline, and the next lifecycle action.",
        action_label="Open document",
        action_path=(
            f"/compdocs/{document.project.slug}?document={document.pk}&workspace=ownership"
        ),
        occurred_at=timezone.now(),
        due_at=_due_datetime(document.next_action_due_date),
    )


def _review_item(item_factory, task):
    overdue = task.due_date < timezone.localdate()
    return item_factory(
        identifier=f"compliance-review:{task.pk}",
        kind=f"compliance_{task.kind}",
        severity="critical" if overdue else "warning",
        title=f"{task.get_kind_display()} decision required",
        detail="Assigned decision is overdue." if overdue else "Assigned decision is due soon.",
        guidance="Open the document, review its evidence, and record a decision.",
        action_label="Open review",
        action_path=(
            f"/compdocs/{task.document.project.slug}?document={task.document_id}&workspace=reviews"
        ),
        occurred_at=task.created_at,
        due_at=_due_datetime(task.due_date),
    )


def _revision_item(item_factory, profile):
    document = profile.document
    return item_factory(
        identifier=f"compliance-revision:{profile.pk}:{profile.docproof_issue}",
        kind="compliance_revision",
        severity="warning",
        title=f"DocProof revision: {document.document_name}",
        detail=f"DocProof issue {profile.docproof_issue} differs from the tracked document issue.",
        guidance="Review the published revision and update the compliance evidence.",
        action_label="Open tracking",
        action_path=(
            f"/compdocs/{document.project.slug}?document={document.pk}&workspace=tracking"
        ),
        occurred_at=profile.docproof_checked_at or profile.updated_at,
        due_at=None,
    )


def _notification_failure_item(item_factory, log):
    document = log.profile.document
    return item_factory(
        identifier=f"compliance-notification:{log.pk}",
        kind="compliance_notification",
        severity="warning",
        title=f"Notification delivery: {document.document_name}",
        detail="A compliance notification could not be delivered.",
        guidance="Review recipients and mail availability before the next retry.",
        action_label="Open tracking",
        action_path=(
            f"/compdocs/{document.project.slug}?document={document.pk}&workspace=tracking"
        ),
        occurred_at=log.updated_at,
        due_at=log.next_attempt_at,
    )


def _due_datetime(value):
    return timezone.make_aware(datetime.combine(value, time.min))
