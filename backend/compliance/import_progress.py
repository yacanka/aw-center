"""Short-lived, owner-scoped progress for an in-flight import request."""

import logging
from time import monotonic

from django.core.cache import cache
from rest_framework import serializers


logger = logging.getLogger(__name__)
PROGRESS_TTL = 600
MIN_UPDATE_INTERVAL = 0.25


def progress_key(project, user, operation_id):
    return f"compliance:import-progress:{project.pk}:{user.pk}:{operation_id}"


class ImportProgress:
    def __init__(self, request, project, *, confirming):
        operation_id = request.data.get("progress_id")
        self.key = None
        self.phase = "reading"
        self.percentage = 10
        self.updated_at = 0
        self.confirming = confirming
        if operation_id is None:
            return
        try:
            operation_id = serializers.UUIDField().run_validation(operation_id)
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"progress_id": error.detail}) from error

        key = progress_key(project, request.user, operation_id)
        try:
            if cache.add(key, self._snapshot(), PROGRESS_TTL):
                self.key = key
        except Exception:
            logger.warning("Compliance import progress cache unavailable.")

    def _snapshot(self):
        return {"phase": self.phase, "percentage": self.percentage}

    def __call__(self, phase, processed=None, total=None, *, audit_id=None):
        if self.key is None:
            return
        now = monotonic()
        if phase == self.phase and processed != total and now - self.updated_at < MIN_UPDATE_INTERVAL:
            return
        self.phase = phase
        self.percentage = max(self.percentage, self._percentage(phase, processed, total))
        snapshot = self._snapshot()
        if audit_id and self.confirming and phase == "complete":
            snapshot["audit_id"] = str(audit_id)
        if processed is not None:
            snapshot.update(processed=processed, total=total)
        try:
            cache.set(self.key, snapshot, PROGRESS_TTL)
        except Exception:
            # A telemetry outage must never roll back or interrupt an import.
            self.key = None
            logger.warning("Compliance import progress cache unavailable.")
        self.updated_at = now

    def _percentage(self, phase, processed, total):
        if phase == "validating":
            return 15 + (30 if self.confirming else 70) * (processed or 0) // max(total or 0, 1)
        if phase == "saving":
            return 55 + 40 * (processed or 0) // max(total or 0, 1)
        return {
            "matching": 12,
            "checking": 50 if self.confirming else 90,
            "finalizing": 98,
            "complete": 100,
            "failed": self.percentage,
        }[phase]


def report_import_progress(request, phase, processed=None, total=None):
    progress = getattr(request, "import_progress", None)
    if progress is not None:
        progress(phase, processed, total)
