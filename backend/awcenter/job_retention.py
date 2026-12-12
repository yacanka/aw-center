"""Bind durable job retention to records that still need their source artifacts."""

from django.db.models import Exists, OuterRef, Q

from integrations.jira.issue_draft_models import JiraIssueDraft, JiraIssueDraftStatus
from pptxgallery.cleanup import retry_pending_deletions


def cleanup_feature_artifacts():
    """Retry private file cleanup owned by individual features."""
    retry_pending_deletions()


def exclude_retained_sources(jobs, cutoff):
    """Keep review evidence and meeting actions through the publication retention period."""
    retained = JiraIssueDraft.objects.filter(
        Q(source_job_id=OuterRef("pk")) | Q(publication_job_id=OuterRef("pk"))
    ).exclude(
        status=JiraIssueDraftStatus.PUBLISHED, published_at__lt=cutoff,
    )
    return jobs.exclude(Exists(retained))
