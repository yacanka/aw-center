"""Bind an explicit project approval to a recent, owned worker verification."""

import json
from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from jobs.models import Job, JobStatus
from orgs.models import DoorsExportTarget


VERIFICATION_LIFETIME = timedelta(minutes=10)


def verification_scope(slug, version):
    return {"doors_target_slug": slug, "doors_target_version": version}


def _invalid_verification():
    return ValidationError({"doors_export_approval": [
        "Doğrulama geçersiz veya süresi dolmuş. DOORS modülünü yeniden doğrulayın."
    ]})


def verified_database(actor, approval, data, version):
    """Never accept a database identity or a folder supplied by the browser."""
    if (not isinstance(approval, dict) or set(approval) != {"job_id", "confirmed"}
            or approval["confirmed"] is not True or not data["doors_module_path"]
            or not {"certification", "doors"}.issubset(data["capabilities"])):
        raise _invalid_verification()
    job_id = serializers.UUIDField().run_validation(approval["job_id"])
    job = Job.objects.filter(
        pk=job_id, owner=actor, kind="doors.run_dxl", status=JobStatus.SUCCEEDED,
        completed_at__gte=timezone.now() - VERIFICATION_LIFETIME,
    ).first()
    if (not job or not job.output_file or not job.output_sha256
            or job.parameters != verification_scope(data["slug"], version)):
        raise _invalid_verification()
    try:
        with open_verified_private_file(job.output_file, job.output_sha256) as stream:
            result = json.loads(stream.read(16384))
    except (OSError, PrivateFileIntegrityError, ValueError, RecursionError):
        raise _invalid_verification() from None
    if (not isinstance(result, dict) or result.get("type") != "doors_export_target"
            or result.get("module_path") != data["doors_module_path"]):
        raise _invalid_verification()
    identity = result.get("database_id")
    if (not isinstance(identity, str) or not identity or len(identity) > 128
            or not identity.isprintable() or identity.strip() != identity):
        raise _invalid_verification()
    return identity


def sync_export_target(project, path, database_id):
    """Replace only the grant managed by this editor. Preserve manual grants."""
    managed = project.doors_export_targets.filter(managed_by_project=True)
    if database_id is None:
        return bool(managed.delete()[0])
    folder = path.rsplit("/", 1)[0]
    others = DoorsExportTarget.objects.filter(database_id=database_id).exclude(project=project)
    for existing in others.values_list("folder_path", flat=True):
        if (folder == existing or folder.startswith(existing + "/") or existing.startswith(folder + "/")):
            raise ValidationError({"doors_export_approval": [
                "Hedef klasör başka bir projenin DOORS yazma alanıyla çakışıyor."
            ]})
    if project.doors_export_targets.filter(
        managed_by_project=False, database_id=database_id, folder_path=folder,
    ).exists():
        managed.delete()
    else:
        managed.update_or_create(project=project, managed_by_project=True,
                                 defaults={"database_id": database_id, "folder_path": folder})
    return True
