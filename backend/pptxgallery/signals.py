"""Presentation lifecycle hooks that keep private storage and projections aligned."""

from django.db.models.signals import post_delete, pre_delete
from django.dispatch import receiver

from jobs.models import Job, JobStatus

from .cleanup import delete_after_commit
from .models import Presentation, Slide


@receiver(pre_delete, sender=Job)
def retain_terminal_conversion_status(sender, instance, **_kwargs):
    """Preserve gallery status when retained Job audit rows expire."""

    if instance.kind != "presentations.convert":
        return
    status_value = "ready" if instance.status == JobStatus.SUCCEEDED else "failed"
    Presentation.objects.filter(conversion_job=instance).update(status=status_value)


@receiver(post_delete, sender=Presentation)
def delete_presentation_source(sender, instance, **_kwargs):
    """Delete a private source only after its database deletion commits."""

    delete_after_commit((instance.file.name, instance.source_sha256))


@receiver(post_delete, sender=Slide)
def delete_slide_files(sender, instance, **_kwargs):
    """Delete private slide images only after their database deletion commits."""

    delete_after_commit(
        (instance.image.name, instance.image_sha256),
        (instance.thumb.name, instance.thumb_sha256),
    )
