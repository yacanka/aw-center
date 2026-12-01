"""Compose authorized feature references without coupling the job kernel to JIRA."""

from integrations.jira.access_policy import readable_resources
from integrations.jira.issue_draft_models import JiraIssueDraft


def job_links(actor, jobs):
    source_ids = [job.pk for job in jobs if job.kind in {"word.analyze", "jira.read_meeting_minutes"}]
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
