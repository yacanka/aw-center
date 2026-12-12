"""Retry locked gallery files without scanning unrelated private storage."""

import logging
from functools import partial
from pathlib import Path

from django.core.exceptions import SuspiciousFileOperation
from django.db import DatabaseError, transaction
from django.db.models import Q

from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from jobs.storage import private_job_storage

from .models import PendingPresentationDeletion, Presentation, Slide

logger = logging.getLogger(__name__)


def delete_after_commit(*artifacts):
    """Capture immutable file names and digests while their rows still exist."""
    for name, digest in artifacts:
        if name:
            transaction.on_commit(partial(_delete_or_defer, name, digest))


def _delete_or_defer(name, digest):
    try:
        private_job_storage.delete(name)
    except SuspiciousFileOperation:
        logger.error("Refused an invalid presentation storage path.")
    except OSError:
        # The replacement is already committed. Never propagate a cleanup failure
        # to the executor, which would discard the newly published files.
        try:
            PendingPresentationDeletion.objects.update_or_create(
                name=name, defaults={"sha256": digest},
            )
        except DatabaseError as error:
            logger.error(
                "Presentation cleanup could not be scheduled.",
                extra={"error_type": type(error).__name__},
            )
        else:
            logger.warning("Presentation cleanup deferred until storage is accessible.")


def retry_pending_deletions():
    """Run after job cleanup commits, including after a worker restart."""
    # SQLite does not isolate an open result iterator from deletes on the same connection.
    names = list(PendingPresentationDeletion.objects.values_list("name", flat=True))
    for name in names:
        try:
            _retry_one(name)
        except OSError as error:
            logger.warning(
                "Presentation file is still unavailable.",
                extra={"error_type": type(error).__name__},
            )


@transaction.atomic
def _retry_one(name):
    pending = PendingPresentationDeletion.objects.select_for_update().filter(pk=name).first()
    if pending is None:
        return
    if Presentation.objects.filter(file=name).exists() or Slide.objects.filter(
        Q(image=name) | Q(thumb=name)
    ).exists():
        return
    try:
        path = Path(private_job_storage.path(name))
        if not name.startswith("presentations/") or path.resolve() != path or ".." in Path(name).parts:
            raise SuspiciousFileOperation()
        # Windows requires the verification handle to be closed before deletion.
        with open_verified_private_file(path, pending.sha256):
            pass
        private_job_storage.delete(name)
    except FileNotFoundError:
        pass
    except (PrivateFileIntegrityError, SuspiciousFileOperation):
        logger.warning("Skipped an obsolete presentation cleanup request after a file change.")
    pending.delete()
