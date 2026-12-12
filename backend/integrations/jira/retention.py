"""Retention of durable job artifacts linked to JIRA drafts."""

from django.db.models import Exists, OuterRef, Q

from .issue_draft_models import JiraIssueDraft, JiraIssueDraftStatus


def exclude_retained_sources(jobs, cutoff):
    """Keep review evidence and meeting actions through the publication retention period."""
    retained = JiraIssueDraft.objects.filter(
        Q(source_job_id=OuterRef("pk")) | Q(publication_job_id=OuterRef("pk"))
    ).exclude(
        status=JiraIssueDraftStatus.PUBLISHED, published_at__lt=cutoff,
    )
    return jobs.exclude(Exists(retained))
