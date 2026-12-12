"""Bind durable job retention to records that still need their source artifacts."""

from integrations.jira.retention import exclude_retained_sources
from pptxgallery.cleanup import retry_pending_deletions

__all__ = ["cleanup_feature_artifacts", "exclude_retained_sources"]


def cleanup_feature_artifacts():
    """Retry private file cleanup owned by individual features."""
    retry_pending_deletions()
