"""Watcher import and bounded live JIRA status projection."""

import re
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import APIException

from integrations.jira.sessions import jira_connector_for
from integrations.jira.client import is_completed_status
from .permissions import WATCHER
from .access_policy import VIEWER, require_project_scope, require_resource_role
from .document_fields import field
from .document_snapshot import DccSnapshotError, resolve_enabled_projects, validate_parent_issue
from .workflow_models import JiraTrackedIssue
from .record_services import create_record
from .services.jira_links import build_jira_issue_url
from .services.project_resolver import DccProjectResolutionError, resolve_projects_from_jira_components
from .watcher_fields import display_value, issue_detail_fields
from .record_services import JiraTrackedIssueVersionConflict, locked_record


class WatcherDuplicate(APIException):
    status_code = 409
    default_code = "DCC_RECORD_ALREADY_TRACKED"
    default_detail = "You already track this JIRA issue."


def watcher_issue_key(reference):
    """Accept only a key or a browse link on the configured JIRA origin/path."""
    value = reference.strip()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,19}-[1-9][0-9]*", value, re.I):
        try:
            base, url = urlsplit(settings.JIRA_URL.rstrip("/")), urlsplit(value)
        except ValueError as error:
            raise DccSnapshotError("Enter a valid JIRA browse URL.", "DCC_ISSUE_INVALID") from error
        prefix = base.path.rstrip("/") + "/browse/"
        if (url.scheme != base.scheme or url.netloc != base.netloc or
                url.username or url.password or not url.path.startswith(prefix)):
            raise DccSnapshotError("Enter a configured JIRA browse URL or issue key.", "DCC_ISSUE_INVALID")
        value = url.path[len(prefix):]
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,19}-[1-9][0-9]*", value, re.I):
        raise DccSnapshotError("Enter a valid JIRA issue key.", "DCC_ISSUE_INVALID")
    return value.upper()


def read_issue(actor, key, *, include_field_names=False, fallback_projects=None):
    connector = jira_connector_for(actor)
    connector.set_issue(key)
    issue = connector.get_issue(include_field_names=True) if include_field_names else connector.get_issue()
    validate_parent_issue(issue)
    # A tracked issue retains its authorized project scope when JIRA removes all components.
    # Import still requires trusted project resolution; it cannot choose a fallback scope.
    if not component_names(issue) and fallback_projects is not None:
        return issue, list(fallback_projects)
    try:
        definitions = resolve_projects_from_jira_components(field(issue.fields, "components") or [])
    except DccProjectResolutionError as error:
        raise DccSnapshotError("The JIRA task does not identify a supported DCC project.",
                               "DCC_PROJECT_INVALID") from error
    return issue, resolve_enabled_projects(definitions)


def import_watcher_record(actor, reference):
    """Resolve trusted metadata; serialize same-owner imports without holding locks over I/O."""
    key = watcher_issue_key(reference)
    issue, projects = read_issue(actor, key)
    require_project_scope(actor, projects, WATCHER)
    # JIRA may redirect an old key after moving an issue to another project.
    key = watcher_issue_key(str(field(issue, "key") or ""))
    title = str(field(issue.fields, "summary") or "").strip()
    if not title or len(title) > 255:
        raise DccSnapshotError("The JIRA task has an invalid title.", "DCC_ISSUE_INVALID")
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=actor.pk)
        if JiraTrackedIssue.objects.filter(owner=actor, issue=key).exists():
            raise WatcherDuplicate()
        return create_record(actor, {"issue": key, "title": title, "projects": projects,
                                     "components": component_names(issue)})


def live_watcher_status(actor, record):
    require_resource_role(actor, record, VIEWER)
    issue, projects = read_issue(actor, record.issue, include_field_names=True,
                                fallback_projects=record.projects.all())
    components = component_names(issue)
    require_project_scope(actor, projects, WATCHER)
    if {project.pk for project in projects} != set(record.projects.values_list("pk", flat=True)):
        raise DccSnapshotError("The record projects no longer match the JIRA task.",
                               "DCC_PROJECT_MISMATCH", 409)
    subtasks = [status_item(task) for task in field(issue.fields, "subtasks") or []]
    status = status_item(issue)
    title = str(field(issue.fields, "summary") or "").strip()
    if not title or len(title) > 255:
        raise DccSnapshotError("The JIRA task has an invalid title.", "DCC_ISSUE_INVALID")
    # Do not hold a database lock over JIRA I/O or let a stale sync overwrite a mutation.
    with transaction.atomic():
        current = locked_record(record.pk)
        require_resource_role(actor, current, VIEWER)
        if current.version != record.version:
            raise JiraTrackedIssueVersionConflict()
        if current.title != title or current.components != components:
            changed = JiraTrackedIssue.objects.filter(pk=current.pk, version=record.version).update(
                title=title, components=components, version=F("version") + 1, updated_at=timezone.now())
            if not changed:
                raise JiraTrackedIssueVersionConflict()
            current.version += 1
    return {
        **status,
        "title": title,
        "issue_completed": status["completed"],
        "record_version": current.version,
        "project_slugs": [project.slug for project in projects],
        "components": components,
        "detail_fields": issue_detail_fields(issue),
        "subtasks": subtasks,
        "completed": all(task["completed"] for task in subtasks) if subtasks else status["completed"],
        "ecd_number": text_field(issue.fields, "customfield_45000"),
        "ecd_revision": text_field(issue.fields, "customfield_45001"),
        "dcc_number": text_field(issue.fields, "customfield_45002"),
        "checked_at": timezone.now().isoformat(),
    }


def component_names(issue):
    """Return bounded display names without leaking raw JIRA metadata."""
    components = field(issue.fields, "components") or []
    if not isinstance(components, (list, tuple)) or len(components) > 100:
        raise DccSnapshotError("The JIRA task has invalid components.", "DCC_ISSUE_INVALID")
    names = []
    for component in components:
        name = (component if isinstance(component, str) else str(field(component, "name") or "")).strip()
        if len(name) > 255:
            raise DccSnapshotError("The JIRA task has invalid components.", "DCC_ISSUE_INVALID")
        if name and name not in names:
            names.append(name)
    return names


def status_item(issue):
    key = watcher_issue_key(str(field(issue, "key") or ""))
    fields = field(issue, "fields")
    status = field(fields, "status")
    name = text_field(status, "name")
    completed = is_completed_status(status)
    return {"issue": key, "title": text_field(fields, "summary"), "status": name,
            "completed": completed, "jira_issue_url": build_jira_issue_url(key)}


def text_field(value, name):
    return display_value(field(value, name))[:255]
