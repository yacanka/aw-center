"""Compose authorized feature references without coupling the job kernel to JIRA."""

from django.db.models import Q
from django.db.models.fields.json import KeyTextTransform

from compliance.doors_export_access import (
    DOORS_EXPORT_KINDS, doors_export_project_slugs, has_doors_export_permission,
)
from integrations.jira.access_policy import readable_resources
from integrations.jira.issue_draft_models import JiraIssueDraft
from integrations.jira.meeting_jobs import MEETING_JOB_KIND
from integrations.jira.permissions import DOCUMENTS, can_use
from integrations.jira.template_jobs import JOB_KIND as TEMPLATE_JOB_KIND


def visible_owned_jobs(actor, jobs):
    """Enforce live permission checks on owned jobs and downloads."""
    owned = jobs.filter(owner=actor)
    if not can_use(actor, DOCUMENTS):
        owned = owned.exclude(kind=TEMPLATE_JOB_KIND)
    if not has_doors_export_permission(actor):
        return owned.exclude(kind__in=DOORS_EXPORT_KINDS)
    return owned.alias(export_project=KeyTextTransform("project_slug", "parameters")).filter(
        ~Q(kind__in=DOORS_EXPORT_KINDS) | Q(export_project__in=doors_export_project_slugs(actor))
    )


def job_links(actor, jobs):
    source_ids = [job.pk for job in jobs if job.kind == MEETING_JOB_KIND]
    if not source_ids:
        return {}
    drafts = readable_resources(actor, JiraIssueDraft.objects.filter(source_job_id__in=source_ids))
    return {
        item["source_job_id"]: {
            "id": str(item["id"]), "status": item["status"], "version": item["version"],
            "jira_issue_key": item["jira_issue_key"],
        }
        for item in drafts.values("source_job_id", "id", "status", "version", "jira_issue_key")
    }
