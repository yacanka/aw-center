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
    """Persist cleanup intent in the same transaction as the gallery change."""
    files = {name: digest for name, digest in artifacts if name}
    if not files:
        return
    PendingPresentationDeletion.objects.bulk_create(
        [PendingPresentationDeletion(name=name, sha256=digest) for name, digest in files.items()],
        update_conflicts=True, unique_fields=["name"], update_fields=["sha256"],
    )
    for name in files:
        transaction.on_commit(partial(_delete_or_defer, name))


def _delete_or_defer(name):
    # Never let a cleanup failure make the executor discard newly committed slides.
    try:
        _retry_one(name)
    except (OSError, DatabaseError) as error:
        logger.warning(
            "Presentation cleanup deferred until storage is accessible.",
            extra={"error_type": type(error).__name__},
        )


def _gallery_path(name):
    if (
        not name.startswith("presentations/")
        or Path(name).as_posix() != name
        or ".." in Path(name).parts
    ):
        raise SuspiciousFileOperation()
    path = Path(private_job_storage.path(name))
    try:
        resolved = path.resolve(strict=True)
    except (RuntimeError, ValueError) as error:
        raise SuspiciousFileOperation() from error
    if resolved != path:
        raise SuspiciousFileOperation()
    return path


def retry_pending_deletions():
    """Run after job cleanup commits, including after a worker restart."""
    # SQLite does not isolate an open result iterator from deletes on the same connection.
    pending = PendingPresentationDeletion.objects.order_by("pk").values_list("name", flat=True)
    last = ""
    while names := list(pending.filter(pk__gt=last)[:100]):
        for name in names:
            _delete_or_defer(name)
        last = names[-1]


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
        path = _gallery_path(name)
        # Windows requires the verification handle to be closed before deletion.
        with open_verified_private_file(path, pending.sha256):
            pass
        private_job_storage.delete(name)
    except FileNotFoundError:
        pass
    except (PrivateFileIntegrityError, SuspiciousFileOperation):
        logger.warning("Skipped an obsolete presentation cleanup request after a file change.")
    pending.delete()
