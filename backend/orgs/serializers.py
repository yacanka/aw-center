"""Organization API serializers with project scope supplied by the URL."""

from django.core.exceptions import ObjectDoesNotExist, ValidationError as ModelValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError, RestrictedError
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import APIException

from .models import Panel, PanelAtaChapter, Person, ResponsibleAssignment, normalize_panel_name
from .contact_access import access_admin, check_version
from .ata import is_single_line, normalize_ata_chapter


class OrganizationModelSerializer(serializers.ModelSerializer):
    """Apply partial edits to a fresh row while holding the database write lock."""

    @transaction.atomic
    def update(self, instance, validated_data):
        # DRF reads the instance before save; even an atomic save can otherwise
        # restore unrelated values from that stale snapshot during a PATCH.
        locked = get_object_or_404(
            self.Meta.model.objects.select_for_update(), pk=instance.pk,
        )
        if hasattr(locked, "version"):
            request = self.context.get("request")
            if request and "version" in request.data:
                check_version(locked.version, request.data["version"])
            elif request:
                check_version(locked.version, instance.version)
            locked.version += 1
        return super().update(locked, validated_data)


class ChapterInUse(APIException):
    status_code = 409
    default_code = "PANEL_CHAPTER_IN_USE"
    default_detail = "This ATA chapter is used by a document, responsible assignment or pending number allocation."


class AtaField(serializers.CharField):
    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not value and self.allow_blank:
            return ""
        if not is_single_line(value):
            raise serializers.ValidationError("Use a single-line ATA chapter.")
        try:
            return normalize_ata_chapter(value)
        except ValueError as error:
            raise serializers.ValidationError("Use an ATA chapter such as 27-00 or digit-free text.") from error


class PanelChapterSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    ata = AtaField(max_length=128)
    discipline = serializers.CharField(max_length=255, required=False, allow_blank=True)


class PanelSerializer(OrganizationModelSerializer):
    ata = AtaField(max_length=128, allow_blank=True, required=False)
    ata_chapters = PanelChapterSerializer(many=True, required=False)

    def validate_name(self, name):
        if not is_single_line(name):
            raise serializers.ValidationError("Use a single-line panel name.")
        return name

    def validate(self, attributes):
        project = self.context.get("project") or (self.instance.project if self.instance else None)
        name = attributes.get("name", self.instance.name if self.instance else "")
        chapters = attributes.get("ata_chapters")
        if chapters is not None and "ata" in attributes:
            raise serializers.ValidationError({"ata": "Supply either ata or ata_chapters."})
        codes = [row["ata"] for row in chapters] if chapters is not None else []
        if attributes.get("ata"):
            codes.append(attributes["ata"])
        if len(codes) != len(set(codes)):
            raise serializers.ValidationError({"ata_chapters": "ATA chapters must be unique."})
        if project is not None:
            duplicate = Panel.objects.filter(project=project, name_key=normalize_panel_name(name))
            occupied = PanelAtaChapter.objects.filter(project=project, ata__in=codes)
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
                occupied = occupied.exclude(panel=self.instance)
            if duplicate.exists():
                raise serializers.ValidationError({"name": "This panel already exists in the project."})
            if occupied.exists():
                raise serializers.ValidationError({"ata_chapters": "An ATA chapter belongs to another panel."})
        return attributes

    def create(self, validated_data):
        return self._write_panel(None, validated_data)

    def update(self, instance, validated_data):
        return self._write_panel(instance, validated_data)

    def _write_panel(self, instance, attributes):
        try:
            with transaction.atomic():
                if instance is not None:
                    instance = get_object_or_404(Panel.objects.select_for_update(), pk=instance.pk)
                chapters = attributes.pop("ata_chapters", None)
                if "ata" in attributes:
                    scalar = attributes.pop("ata")
                    if instance and instance.ata_chapters.count() > 1:
                        if scalar != instance.ata:
                            raise serializers.ValidationError({"ata": "Edit this panel using ata_chapters."})
                    else:
                        chapters = [{"ata": scalar}] if scalar else []
                panel = (super().create(attributes) if instance is None else
                         serializers.ModelSerializer.update(self, instance, attributes))
                if chapters is not None:
                    existing = {row.ata: row for row in panel.ata_chapters.select_for_update()}
                    for row in chapters:
                        chapter = existing.pop(row["ata"], None)
                        if chapter is None:
                            PanelAtaChapter.objects.create(
                                project_id=panel.project_id, panel=panel, ata=row["ata"],
                                discipline=row.get("discipline", panel.discipline),
                            )
                        elif "discipline" in row and chapter.discipline != row["discipline"]:
                            chapter.discipline = row["discipline"]
                            chapter.save(update_fields=["discipline"])
                    for chapter in existing.values():
                        chapter.delete()
                    panel.refresh_from_db()
                return panel
        except (ProtectedError, RestrictedError) as error:
            raise ChapterInUse() from error
        except IntegrityError as error:
            raise serializers.ValidationError({"panel": "The panel name or chapter is already in use."}) from error

    project_slug = serializers.CharField(source="project.slug", read_only=True)

    class Meta:
        model = Panel
        fields = ("id", "project_slug", "name", "discipline", "ata", "ata_chapters")
        validators = []


class ResponsibleAssignmentSerializer(OrganizationModelSerializer):
    panel = serializers.PrimaryKeyRelatedField(queryset=Panel.objects.none(), allow_null=True, required=False)
    panel_name = serializers.CharField(source="panel.name", read_only=True, default="")
    panel_ata = serializers.CharField(source="ata_chapter.ata", read_only=True, default="")
    ata_chapter = serializers.PrimaryKeyRelatedField(queryset=PanelAtaChapter.objects.none(), required=False, allow_null=True)
    person_id = serializers.SlugRelatedField(
        source="person",
        slug_field="person_id",
        queryset=Person.objects.all(),
    )
    name = serializers.CharField(source="person.name", read_only=True)
    email = serializers.EmailField(source="person.email", read_only=True)

    class Meta:
        model = ResponsibleAssignment
        fields = (
            "id",
            "panel",
            "panel_name",
            "panel_ata",
            "ata_chapter",
            "person_id",
            "name",
            "email",
            "responsibility_role", "version",
        )
        validators = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project = self.context.get("project")
        if project is not None:
            self.fields["panel"].queryset = Panel.objects.filter(project=project)
            self.fields["ata_chapter"].queryset = PanelAtaChapter.objects.filter(project=project)

    def validate(self, attrs):
        current = self.instance
        panel = attrs.get("panel", current.panel if current else None)
        chapter = attrs.get("ata_chapter", current.ata_chapter if current else None)
        if chapter and (not panel or chapter.panel_id != panel.pk):
            raise serializers.ValidationError({"ata_chapter": "Select an ATA chapter belonging to this panel."})
        existing = ResponsibleAssignment.objects.filter(
            project=self.context["project"], panel=panel, ata_chapter=chapter, person=attrs.get("person", current.person if current else None),
            responsibility_role=attrs.get("responsibility_role", current.responsibility_role if current else None),
        )
        if existing.exclude(pk=current.pk if current else None).exists():
            raise serializers.ValidationError({"person_id": "This assignment already exists."})
        return attrs

    def validate_panel(self, panel):
        if panel is None:
            return None
        project = self.context.get("project")
        if project is None or panel.project_id != project.pk:
            raise serializers.ValidationError("Panel must belong to the URL project.")
        return panel

    def save(self, **kwargs):
        try:
            with transaction.atomic():
                return super().save(**kwargs)
        except (ModelValidationError, ObjectDoesNotExist, IntegrityError) as error:
            raise serializers.ValidationError(
                {"panel": "This assignment already exists or its panel or chapter has changed."}
            ) from error


class PersonSerializer(OrganizationModelSerializer):
    user_id = serializers.IntegerField(read_only=True, allow_null=True)
    username = serializers.CharField(source="user.username", read_only=True, default="")

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if not request or not access_admin(request.user):
            fields.pop("user_id")
            fields.pop("username")
        return fields

    class Meta:
        model = Person
        fields = ("id", "person_id", "name", "email", "user_id", "username", "version")

    def create(self, validated_data):
        person, _ = Person.objects.get_or_create(
            person_id=validated_data["person_id"],
            defaults={
                "name": validated_data["name"],
                "email": validated_data["email"],
            },
        )
        return person
