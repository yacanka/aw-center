"""Session-only administration for the project catalog."""

from functools import wraps
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, OperationalError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.cache import patch_cache_control
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.file_security import PDF_POLICY, calculate_upload_sha256, validate_request_upload
from compliance.executable_config import validate_database_path
from orgs.models import CatalogSettings, Project, ProjectCertificate, ProjectChange
from users.dashboard_role import is_dashboard_user

from . import artwork
from .catalog import (
    Conflict, StrictSerializer, Text, bump_version, management_data, project_data, record_change,
    save_project, validate_data,
)
from .configuration import catalog_queryset, shared_settings
from .tc_certificates import MAX_CERTIFICATE_BYTES
from .transfers import confirm_import, preview_import


def administration(*methods):
    """Guard every request, including previews and downloads."""
    def decorate(handler):
        @api_view(list(methods))
        @permission_classes([IsAuthenticated])
        @wraps(handler)
        def view(request, *args, **kwargs):
            if not request.user.is_active or not request.user.is_superuser or is_dashboard_user(request.user):
                raise PermissionDenied()
            try:
                response = handler(request, *args, **kwargs)
            except IntegrityError as error:
                raise Conflict() from error
            except OperationalError as error:
                if "locked" not in str(error).lower():
                    raise
                raise Conflict() from error
            patch_cache_control(response, private=True, no_store=True)
            return response
        return view
    return decorate


@administration("GET", "POST")
def manage_projects(request):
    if request.method == "GET":
        return Response([management_data(p) for p in catalog_queryset().order_by("order", "slug")])
    data = validate_data(request.data)
    return Response(management_data(save_project(data, request.user)), status=201)


@administration("GET", "POST")
def images(request):
    if request.method == "POST":
        return Response(artwork.upload_artwork(request), status=201)
    return Response(artwork.catalog())


@administration("GET")
def preview_image(request, key):
    return artwork.image_response(key)


@administration("POST")
@transaction.atomic
def reorder(request):
    """Accept a complete permutation of the versioned catalog or write nothing."""
    rows = request.data
    if not isinstance(rows, list) or not rows or any(
        not isinstance(row, dict) or set(row) != {"slug", "version"}
        or not isinstance(row["slug"], str) or type(row["version"]) is not int for row in rows
    ):
        raise ValidationError("Proje kodu ve sürüm listesi gerekli.")
    projects = {p.slug: p for p in Project.objects.select_for_update().order_by("pk")}
    if len(rows) != len(projects) or {row["slug"] for row in rows} != projects.keys():
        raise Conflict()
    for index, row in enumerate(rows):
        project = projects[row["slug"]]
        if project.version != row["version"]:
            raise Conflict()
        if project.order != index:
            bump_version(project.pk, project.version, order=index)
            project.version += 1
            record_change(project, request.user, "update", ["order"])
    return Response(status=204)


@administration("GET", "PATCH")
def manage_item(request, slug):
    project = get_object_or_404(catalog_queryset(), slug=slug)
    if request.method == "PATCH":
        if not isinstance(request.data, dict):
            raise ValidationError("Proje bilgileri gerekli.")
        updates = request.data.copy()
        version = updates.pop("version", None)
        data = validate_data({**project_data(project), **updates})
        project = save_project(data, request.user, current=project, version=version)
    return Response(management_data(project))


@administration("GET")
def history(request, slug):
    project = get_object_or_404(catalog_queryset(), slug=slug)
    return Response(list(project.changes.order_by("-version").values(
        "version", "created_at", "actor_id", "action", "fields", "import_id",
    )))


class CoverRule(StrictSerializer):
    match_text = Text(allow_blank=True, max_length=255)
    match_label = Text(allow_blank=True, max_length=255)
    default_label = Text(allow_blank=True, max_length=255)

    def validate(self, attrs):
        if any(attrs.values()) and not all(attrs.values()):
            raise ValidationError("Üç kapak alanını birlikte doldurun.")
        return attrs


class SettingsInput(StrictSerializer):
    version = serializers.IntegerField(min_value=0)
    cover_pages = CoverRule()
    dashboard_shares = serializers.ListField(child=Text(max_length=255), max_length=100)

    def validate_dashboard_shares(self, entries):
        roots = []
        for value in entries:
            root = value.rstrip("\\")
            if not root.startswith("\\\\") or root.count("\\") != 3:
                raise ValidationError("Sunucu ve paylaşım kökü gerekli.")
            try:
                validate_database_path(root + r"\catalog.sqlite3")
            except ValueError:
                raise ValidationError("Geçersiz ağ paylaşımı.") from None
            if root.lower() not in {s.lower() for s in roots}:
                roots.append(root)
        return roots


def settings_data(obj):
    return {"version": obj.version, "dashboard_shares": obj.dashboard_shares,
            "cover_pages": {k: getattr(obj, k) for k in ("match_text", "match_label", "default_label")}}


@administration("GET", "PATCH")
def manage_settings(request):
    current = shared_settings()
    if request.method == "GET":
        return Response(settings_data(current))
    serializer = SettingsInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    version = data["version"]
    updates = dict(data["cover_pages"], dashboard_shares=data["dashboard_shares"])
    with transaction.atomic():
        if version == 0:
            current = CatalogSettings.objects.create(pk=1, version=1, **updates)
        else:
            written = CatalogSettings.objects.filter(pk=1, version=version).update(version=version + 1, **updates)
            if not written:
                raise Conflict()
            current.refresh_from_db()
        ProjectChange.objects.create(actor=request.user, action="settings",
                                     version=current.version, fields=sorted(updates))
    return Response(settings_data(current))


@administration("POST")
def certificate(request, slug):
    project = get_object_or_404(catalog_queryset(), slug=slug)
    upload = validate_request_upload(request, "file", PDF_POLICY)
    if upload.size > MAX_CERTIFICATE_BYTES:
        raise ValidationError("PDF en fazla 20 MiB olabilir.")
    try:
        version = int(request.data.get("version", ""))
    except (TypeError, ValueError):
        raise ValidationError("Sürüm gerekli.") from None
    checksum = calculate_upload_sha256(upload)
    root = Path(settings.PRIVATE_MEDIA_ROOT).resolve()
    directory = root / "project-certificates" / str(project.pk)
    if directory.resolve() != directory:
        raise ValidationError("Geçersiz depolama dizini.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / (uuid4().hex + ".pdf")
    created = False
    try:
        with path.open("xb") as stream:
            created = True
            for chunk in upload.chunks():
                stream.write(chunk)
        with transaction.atomic():
            bump_version(project.pk, version)
            project.version = version + 1
            ProjectCertificate.objects.update_or_create(project=project, defaults={
                "storage_key": path.relative_to(root).as_posix(), "size": upload.size,
                "sha256": checksum, "version": project.version,
            })
            record_change(project, request.user, "certificate", ["certificate"])
    except Exception:
        if created:
            path.unlink(missing_ok=True)
        raise
    return Response(management_data(catalog_queryset().get(pk=project.pk)))


@administration("POST")
def preview(request):
    return Response(preview_import(request))


@administration("POST")
def confirm(request):
    return Response(confirm_import(request))


@administration("GET")
def export(request):
    rows = [project_data(p) for p in catalog_queryset().order_by("order", "slug")]
    response = JsonResponse({"schema_version": 1, "projects": rows},
                            json_dumps_params={"ensure_ascii": False, "indent": 2})
    response["Content-Disposition"] = 'attachment; filename="aw-center-projects.v1.json"'
    return response
