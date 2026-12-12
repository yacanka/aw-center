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
    """Persist cleanup intent in the caller's transaction before scheduling I/O."""
    for name, digest in artifacts:
        if name:
            PendingPresentationDeletion.objects.update_or_create(
                name=name, defaults={"sha256": digest},
            )
            transaction.on_commit(partial(_process_pending, name))


def retry_pending_deletions():
    """Run after job cleanup commits, including after a worker restart."""
    # SQLite does not isolate an open result iterator from deletes on the same connection.
    names = list(PendingPresentationDeletion.objects.values_list("name", flat=True))
    for name in names:
        _process_pending(name)


def _process_pending(name):
    # Propagating a post-commit failure would discard newly published files.
    try:
        _delete_if_obsolete(name)
    except (DatabaseError, OSError) as error:
        logger.warning(
            "Presentation cleanup deferred.",
            extra={"error_type": type(error).__name__},
        )


@transaction.atomic
def _delete_if_obsolete(name):
    pending = PendingPresentationDeletion.objects.select_for_update().filter(pk=name).first()
    if pending is None:
        return
    if Presentation.objects.filter(file=name).exists() or Slide.objects.filter(
        Q(image=name) | Q(thumb=name)
    ).exists():
        return
    try:
        path = Path(private_job_storage.path(name))
        if (
            not name.startswith("presentations/")
            or Path(name).as_posix() != name
            or ".." in Path(name).parts
            or path.resolve() != path
        ):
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
