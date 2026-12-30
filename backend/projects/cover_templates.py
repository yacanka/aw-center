"""Store and render passive project DOCX files without evaluating template expressions."""

from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError

from awcenter.file_security import MEBIBYTE
from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from integrations.jira.template_docx import inspect_docx, render_docx
from orgs.models import ProjectCoverTemplate

from .catalog import bump_version, record_change
from .configuration import domains

MAX_TEMPLATE_BYTES = 20 * MEBIBYTE


class CoverTemplateUnavailable(Exception):
    """A configured project template must never silently fall back to another cover."""


def _directory(project):
    return Path(settings.PRIVATE_MEDIA_ROOT).resolve() / "project-cover-templates" / str(project.pk)


def save_cover_template(project, version, upload, actor):
    if "certification" not in domains(project):
        raise ValidationError("Önce projede Sertifikasyon özelliğini etkinleştirin.")
    if upload.size > MAX_TEMPLATE_BYTES:
        raise ValidationError("DOCX en fazla 20 MiB olabilir.")
    content = upload.read()
    try:
        inspect_docx(content)
    except ValidationError as error:
        raise ValidationError("Geçerli, makrosuz ve dış bağlantı içermeyen bir Word şablonu seçin.") from error
    directory = _directory(project)
    if directory.resolve() != directory:
        raise ValidationError("Geçersiz depolama dizini.")
    replacement = ProjectCoverTemplate(project_id=project.pk, name=upload.name, sha256=sha256(content).hexdigest())
    previous = getattr(project, "cover_template", None)
    upload.seek(0)
    try:
        with transaction.atomic():
            bump_version(project.pk, version)
            project.version = version + 1
            replacement.source.save(f"{project.pk}/{uuid4().hex}.docx", upload, save=False)
            ProjectCoverTemplate.objects.update_or_create(project=project, defaults={
                "source": replacement.source.name, "name": replacement.name, "sha256": replacement.sha256,
            })
            record_change(project, actor, "cover_template", ["cover_template_name"])
            if previous and Path(previous.source.path).resolve().parent == directory:
                transaction.on_commit(lambda: previous.source.delete(save=False), robust=True)
    except Exception:
        if replacement.source:
            replacement.source.delete(save=False)
        raise


def render_project_cover(project, row):
    template = getattr(project, "cover_template", None)
    if template is None:
        return None
    try:
        path = Path(template.source.path)
        if path.resolve() != path or path.parent != _directory(project) or path.stat().st_size > MAX_TEMPLATE_BYTES:
            raise CoverTemplateUnavailable
        with open_verified_private_file(template.source, template.sha256) as source:
            content = source.read()
        # Leave unmapped fields visible until their Compliance Docs mappings are defined.
        names = (field["name"] for field in inspect_docx(content))
        return render_docx(content, {name: row.get(name, "{{ " + name + " }}") for name in names})
    except (OSError, ValueError, PrivateFileIntegrityError, ValidationError) as error:
        raise CoverTemplateUnavailable from error
