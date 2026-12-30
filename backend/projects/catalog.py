"""One validation and write path for management, imports and setup probes."""

import re

from django.db import transaction
from django.db.models import F
from rest_framework import serializers
from rest_framework.exceptions import APIException, ValidationError

from orgs.doors_paths import MAX_DOORS_PATH_LENGTH, validate_doors_module_path
from orgs.models import (
    Project, ProjectCapability, ProjectChange, ProjectComponent, ProjectConfiguration, ProjectGroup,
)
from orgs.project_catalog import ARTWORK_KEY, PROJECT_FEATURES
from .artwork import validate_artwork

from .configuration import (
    CONFIGURATION_FIELDS, catalog_queryset, domains, integration_values, normalize_component,
)
from .doors_targets import sync_export_target
from .tc_certificates import has_project_certificate


class Conflict(APIException):
    status_code = 409
    default_code = "PROJECT_CONFLICT"
    default_detail = "Katalog değişti. Güncel veriyi kontrol edip tekrar deneyin."


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise ValidationError({"detail": "Geçersiz veya bilinmeyen alan."})
        return super().to_internal_value(data)


class Text(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str) or not data.isprintable():
            self.fail("invalid")
        return super().to_internal_value(data)


class Code(Text):
    def __init__(self):
        super().__init__(max_length=50)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if data != value or not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", value):
            raise ValidationError("Küçük harf, rakam ve tekli - veya _ ayırıcı kullanın.")
        return value


class GroupInput(StrictSerializer):
    key = Code()
    label = Text(max_length=255)


class ProjectInput(StrictSerializer):
    slug = Code()
    name = Text(max_length=255)
    enabled = serializers.BooleanField(default=True)
    capabilities = serializers.ListField(
        child=serializers.ChoiceField(choices=PROJECT_FEATURES), max_length=len(PROJECT_FEATURES),
    )
    order = serializers.IntegerField(min_value=0, max_value=2147483647, default=0)
    label = Text(max_length=255, allow_blank=True, default="")
    group = GroupInput(allow_null=True, default=None)
    artwork = Text(max_length=32, allow_blank=True, default="", validators=[validate_artwork])
    jira_component = Text(max_length=255, allow_blank=True, default="")
    aliases = serializers.ListField(child=Text(max_length=255), max_length=20, default=list)
    dcc_label = Text(max_length=255, allow_blank=True, default="")
    dcc_template_name = Text(max_length=255, allow_blank=True, default="")
    mail_template_name = serializers.RegexField(r"^[A-Za-z0-9_-]{1,255}\Z", allow_blank=True, default="")
    doors_module_path = Text(
        max_length=MAX_DOORS_PATH_LENGTH, allow_blank=True, default="", trim_whitespace=False,
        validators=[validate_doors_module_path],
    )
    doors_module_path_editable = serializers.BooleanField(default=True)
    numarator_formats = serializers.ListField(
        child=serializers.RegexField(r"^[A-Za-z0-9._-]{1,100}\Z"), max_length=100, default=list,
    )
    dcc_controller = serializers.ChoiceField(
        choices=("flight_manuals_dcc", "gokbey_dcc", "gokbey_variant_dcc", "hurkus_dcc"),
        allow_blank=True, default="",
    )

    def validate_mail_template_name(self, value):
        if not isinstance(self.initial_data.get("mail_template_name", ""), str):
            raise ValidationError("Metin bekleniyor.")
        return value

    def validate_numarator_formats(self, values):
        if any(not isinstance(v, str) for v in self.initial_data.get("numarator_formats", [])):
            raise ValidationError("Metin listesi bekleniyor.")
        return values

    def validate_dcc_template_name(self, value):
        if value and (not value.lower().endswith(".docx") or any(c in value for c in "/\\:")):
            raise ValidationError("Yalnızca bir DOCX dosya adı girin.")
        return value

    def validate(self, attrs):
        if type(self.initial_data.get("doors_module_path_editable", True)) is not bool:
            raise ValidationError({"doors_module_path_editable": "Boolean bekleniyor."})
        if type(self.initial_data.get("enabled", True)) is not bool:
            raise ValidationError({"enabled": "Boolean bekleniyor."})
        if type(self.initial_data.get("order", 0)) is not int:
            raise ValidationError({"order": "Tam sayı bekleniyor."})
        for key in ("capabilities", "numarator_formats"):
            if len(attrs[key]) != len(set(attrs[key])):
                raise ValidationError({key: "Yinelenen kayıt."})
        attrs["capabilities"] = [key for key in PROJECT_FEATURES if key in attrs["capabilities"]]
        names = component_keys(attrs)
        if "" in names or len(names) != len(set(names)):
            raise ValidationError({"aliases": "Bileşen ve takma adlar benzersiz olmalıdır."})
        return attrs


def component_keys(data):
    return [normalize_component(value) for value in [data["jira_component"], *data["aliases"]] if value]


def project_data(project):
    return {
        "slug": project.slug, "name": project.name, "enabled": project.enabled,
        "capabilities": list(domains(project)), "order": project.order, "label": project.label,
        "group": {"key": project.group.key, "label": project.group.label} if project.group else None,
        "artwork": project.artwork if ARTWORK_KEY.fullmatch(project.artwork) else "",
        **integration_values(project),
    }


def management_data(project):
    managed = next((t for t in project.doors_export_targets.all() if t.managed_by_project), None)
    return {**project_data(project), "version": project.version,
            "cover_template_name": getattr(getattr(project, "cover_template", None), "name", ""),
            "doors_export_target": ({"database_id": managed.database_id, "folder_path": managed.folder_path}
                                    if managed else None),
            "has_tc_certificate": has_project_certificate(project)}


def validate_data(raw):
    serializer = ProjectInput(data=raw)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def record_change(project, actor, action, fields, import_id=""):
    ProjectChange.objects.create(
        project=project, actor=actor, action=action, version=project.version,
        fields=sorted(fields), import_id=import_id,
    )


def bump_version(pk, version, **values):
    if type(version) is not int or not Project.objects.filter(pk=pk, version=version).update(
        **values, version=F("version") + 1,
    ):
        raise Conflict()


def _group(data, current, actor, importing):
    if not data:
        return None
    group, _ = ProjectGroup.objects.get_or_create(key=data["key"], defaults={"label": data["label"]})
    if group.label == data["label"]:
        return group
    # A group rename is an explicit edit of one of its members, never an import side effect.
    if importing or not current or current.group_id != group.pk:
        raise ValidationError({"group": "Grup başlığını mevcut bir grup üyesinden düzenleyin."})
    if not ProjectGroup.objects.filter(pk=group.pk, label=group.label).update(label=data["label"]):
        raise Conflict()
    for member in Project.objects.filter(group=group).exclude(pk=current.pk).order_by("pk"):
        bump_version(member.pk, member.version)
        member.version += 1
        record_change(member, actor, "group", ["group"])
    return group


def _save_modules(project, domains):
    links = project.module_links
    links.exclude(domain__in=domains).delete()
    existing = set(links.values_list("domain", flat=True))
    ProjectCapability.objects.bulk_create([
        ProjectCapability(project=project, domain=domain) for domain in domains if domain not in existing
    ])


def _save_components(project, data):
    names = [data["jira_component"], *data["aliases"]]
    if ProjectComponent.objects.filter(normalized__in=component_keys(data)).exclude(project=project).exists():
        raise ValidationError({"jira_component": "Bu bileşen başka bir projede kullanılıyor."})
    project.component_names.all().delete()
    ProjectComponent.objects.bulk_create([
        ProjectComponent(project=project, position=pos, name=name, normalized=normalize_component(name))
        for pos, name in enumerate(names) if name
    ])


@transaction.atomic
def save_project(data, actor, *, current=None, version=None, import_id="", verified_database_id=None):
    """Persist validated values. The version update fences all related changes."""
    before = project_data(current) if current else {}
    if current:
        # Include retired bundled keys in the audit when an edit clears them.
        before["artwork"] = current.artwork
    changed = {k for k in data if before.get(k) != data[k]}
    attrs = {key: data[key] for key in ("name", "enabled", "order", "label", "artwork")}
    attrs["group"] = _group(data["group"], current, actor, bool(import_id))
    if current:
        if current.slug != data["slug"]:
            raise ValidationError({"slug": "Proje kodu değiştirilemez."})
        bump_version(current.pk, version, **attrs)
        project = Project.objects.get(pk=current.pk)
    else:
        project = Project.objects.create(slug=data["slug"], **attrs)
    if "capabilities" in changed:
        _save_modules(project, data["capabilities"])
    if changed.intersection(CONFIGURATION_FIELDS):
        ProjectConfiguration.objects.update_or_create(
            project=project, defaults={name: data[name] for name in CONFIGURATION_FIELDS},
        )
    if changed.intersection(("jira_component", "aliases")):
        _save_components(project, data)
    if verified_database_id is not None or (current and "doors_module_path" in changed):
        if sync_export_target(project, data["doors_module_path"], verified_database_id):
            changed.add("doors_export_target")
    action = "import" if import_id else ("update" if current else "create")
    record_change(project, actor, action, changed, import_id)
    return catalog_queryset().get(pk=project.pk)
