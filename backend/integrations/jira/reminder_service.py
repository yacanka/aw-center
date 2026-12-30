"""Prepare an authorized, transient Watcher draft without enqueueing mail."""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from integrations.jira.sessions import jira_connector_for

from .access_policy import OPERATOR, project_records_for_user, require_resource_role
from .document_fields import field
from .document_snapshot import DccSnapshotError, validate_parent_issue
from .services.jira_links import build_jira_issue_url
from .services.project_resolver import DccProjectResolutionError, resolve_projects_from_jira_components

MAX_RECIPIENTS = 200


def authorized_record(actor, record_id, version):
    record = get_object_or_404(project_records_for_user(actor), pk=record_id)
    require_resource_role(actor, record, OPERATOR)
    if record.version != version:
        raise ValidationError({"version": "The DCC record changed; reload and retry."})
    return record


def prepare_reminder_draft(actor, record_id, values):
    """Recheck scope after remote JIRA calls before disclosing recipient addresses."""
    record = authorized_record(actor, record_id, values["version"])
    draft = build_reminder_snapshot(actor, record, values)
    authorized_record(actor, record_id, values["version"])
    return draft


def build_reminder_snapshot(actor, record, values):
    connector = jira_connector_for(actor)
    connector.set_issue(record.issue)
    issue = connector.get_issue()
    validate_parent_issue(issue)
    try:
        definitions = resolve_projects_from_jira_components(field(issue.fields, "components"))
    except DccProjectResolutionError as error:
        raise DccSnapshotError(
            "The JIRA task does not identify a supported DCC project.",
            "DCC_PROJECT_INVALID",
        ) from error
    jira_slugs = {definition.slug for definition in definitions}
    record_slugs = {project.slug for project in record.projects.all()}
    if jira_slugs != record_slugs:
        raise ValidationError(
            {"record": "The DCC record projects no longer match the JIRA task."}
        )
    recipients = reminder_recipients(connector.get_open_subtask(MAX_RECIPIENTS))
    if not recipients:
        raise ValidationError(
            {"recipients": "No valid email address exists on an open JIRA subtask assignee."}
        )
    labels = sorted({
        str(definition.dcc_label or definition.jira_component or definition.slug)
        for definition in definitions
    })
    subject = f"[{', '.join(labels)}] CCB {values['ccb_no']} · Açık Görev Hatırlatması"
    if not subject.isprintable():
        raise ValidationError({"subject": "The project label contains invalid characters."})
    return {
        "subject": subject,
        "to": recipients,
        "issue": record.issue,
        "title": record.title,
        "jira_url": build_jira_issue_url(record.issue),
        "ccb_no": values["ccb_no"],
        "due_date": values["due_date"].isoformat(),
    }


def reminder_recipients(subtasks):
    recipients = set()
    for subtask in subtasks:
        assignee = field(subtask.fields, "assignee")
        candidate = str(field(assignee, "emailAddress") or "").strip()
        if not candidate or any(char in candidate for char in ",;\r\n"):
            continue
        try:
            validate_email(candidate)
        except DjangoValidationError:
            continue
        recipients.add(candidate.casefold())
    if len(recipients) > MAX_RECIPIENTS:
        raise ValidationError({"recipients": "The reminder has too many recipients."})
    return sorted(recipients)
