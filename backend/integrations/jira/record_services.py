"""Transactional DCC record mutations with optimistic concurrency."""

from django.db import transaction
from django.contrib.auth import get_user_model
from django.http import Http404
from rest_framework.exceptions import APIException

from .permissions import WATCHER, can_use
from .access_policy import OPERATOR, require_project_scope, require_resource_role
from .workflow_models import JiraTrackedIssue


class JiraTrackedIssueVersionConflict(APIException):
    status_code = 409
    default_code = "DCC_RECORD_VERSION_CONFLICT"
    default_detail = "The DCC record changed. Refresh it before continuing."


def create_record(actor, values):
    projects = list(values.pop("projects"))
    assigned_users = list(values.pop("assigned_users", ()))
    require_project_scope(actor, projects, WATCHER)
    with transaction.atomic():
        record = JiraTrackedIssue.objects.create(owner=actor, **values)
        record.projects.set(projects)
        record.assigned_users.set(assigned_users)
    return record


def track_published_issue(actor, issue, title, projects):
    """ECR completion must not depend on the optional Watcher application."""
    if not can_use(actor, WATCHER):
        return None
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=actor.pk)
        existing = JiraTrackedIssue.objects.filter(owner=actor, issue=issue).first()
        if existing is not None:
            return existing
        return create_record(actor, {"issue": issue, "title": title, "projects": projects})


def update_record(record_id, actor, values):
    expected_version = values.pop("version")
    with transaction.atomic():
        record = locked_record(record_id)
        require_resource_role(actor, record, OPERATOR)
        if record.version != expected_version:
            raise JiraTrackedIssueVersionConflict()
        projects = list(values.pop("projects", record.projects.all()))
        require_project_scope(actor, projects, WATCHER)
        assigned_users = values.pop("assigned_users", None)
        if "issue" in values and values["issue"] != record.issue:
            record.components = None
        for field, value in values.items():
            setattr(record, field, value)
        record.version += 1
        record.save()
        record.projects.set(projects)
        if assigned_users is not None:
            record.assigned_users.set(assigned_users)
    return record


def delete_record(record_id, actor, expected_version):
    with transaction.atomic():
        record = locked_record(record_id)
        require_resource_role(actor, record, OPERATOR)
        if record.version != expected_version:
            raise JiraTrackedIssueVersionConflict()
        record.delete()


def locked_record(record_id):
    try:
        return JiraTrackedIssue.objects.select_for_update().get(pk=record_id)
    except JiraTrackedIssue.DoesNotExist as error:
        raise Http404 from error
