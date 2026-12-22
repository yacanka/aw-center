"""Versioned, project-wide certification milestones, separate from document deadlines."""

from rest_framework import serializers

from .models import CertificationTargetRevision
from .services import VersionConflict
from .status_catalog import lock_status_project


class CertificationTargetsSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=0, max_value=2147483646)
    tc_date = serializers.DateField(allow_null=True)
    stc_date = serializers.DateField(allow_null=True)


def certification_targets(project):
    revision = CertificationTargetRevision.objects.filter(project=project).order_by("-version").first()
    if revision is None:
        return {"version": 0, "tc_date": None, "stc_date": None}
    return CertificationTargetsSerializer(revision).data


def update_certification_targets(project, actor, *, version, tc_date, stc_date):
    # Serialize the initial insert on SQLite too. A unique (project, version)
    # prevents competing writers from appending a second successor.
    with lock_status_project(project):
        current = certification_targets(project)
        if current["version"] != version:
            raise VersionConflict("Certification targets have changed. Reload the dates and try again.")
        revision = CertificationTargetRevision(
            project=project, actor=actor, actor_username=actor.get_username(),
            version=version + 1, tc_date=tc_date, stc_date=stc_date,
        )
        values = CertificationTargetsSerializer(revision).data
        if all(current[key] == values[key] for key in ("tc_date", "stc_date")):
            return current
        revision.save(force_insert=True)
        return values
