"""Concrete serializers for the canonical compliance aggregate."""

import re

from django.db import transaction
from rest_framework import serializers

from orgs.access_policy import require_compliance_permission
from orgs.models import Panel

from .cover_changes import (
    CoverPageVersionConflict as CoverPageVersionConflict,
    decide_cover_change,
    version_shared_documents,
)
from .identity import identity_key, identity_value, panel_key
from .panel_assignments import (
    MAX_DOCUMENT_ATA_CHAPTERS, MAX_DOCUMENT_PANELS,
    document_panel_data, materialize_panel_data, store_panel_data, validate_panel_data,
)
from .models import (
    ComplianceDocument,
    DocumentStatus,
    CoverPage,
    ImportAudit,
    RevisionCheck,
    WorkflowEvent,
)


CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
LINE_BREAKS = re.compile(r"[\r\n]")
SINGLE_LINE_FIELDS = frozenset(
    {
        "document_name",
        "company",
        "document_no",
        "document_issue",
    }
)


def normalize_responsible(value):
    """Keep one contact per line in source order, preserving commas within names."""
    items = (item.strip(" \t") for item in re.split(r"[;\r\n]+", value))
    return "\n".join(dict.fromkeys(item for item in items if item))


def parse_expected_version(payload, *, minimum=1):
    """Validate a version from JSON or multipart input before an optimistic update."""
    value = payload.get("version") if isinstance(payload, dict) else None
    # Multipart values arrive as text. Never truncate JSON floats or coerce booleans.
    if isinstance(value, str):
        value = value.strip()
        if len(value) <= 19 and value.isascii() and value.isdecimal():
            value = int(value)
    if type(value) is not int or value < minimum:
        raise serializers.ValidationError(
            {"version": f"A current version of at least {minimum} is required."}
        )
    return value


class CoverPageSerializer(serializers.ModelSerializer):
    number = serializers.CharField(
        max_length=32,
        allow_blank=True,
        allow_null=True,
        required=False,
        trim_whitespace=True,
    )
    issue = serializers.CharField(
        max_length=255,
        allow_blank=True,
        allow_null=True,
        required=False,
    )
    version = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = CoverPage
        fields = ("id", "number", "issue", "version")
        read_only_fields = ("id",)

    def validate(self, attributes):
        invalid = [
            field
            for field in ("number", "issue")
            if isinstance(attributes.get(field), str)
            and (
                CONTROL_CHARACTERS.search(attributes[field])
                or LINE_BREAKS.search(attributes[field])
            )
        ]
        if invalid:
            raise serializers.ValidationError(
                {field: "Control characters are not allowed." for field in invalid}
            )
        return attributes


class DocumentPanelInput(serializers.Serializer):
    panel = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    name = serializers.CharField(max_length=255, required=False)
    ata_chapters = serializers.ListField(
        child=serializers.CharField(max_length=128), max_length=MAX_DOCUMENT_ATA_CHAPTERS, default=list,
    )


def validate_document_identity(project, attributes, instance=None):
    name = attributes.get("document_name", instance.document_name if instance else "")
    number = attributes.get("document_no", instance.document_no if instance else None)
    company = attributes.get("company", instance.company if instance else "")
    scope = instance.panel_key if instance else ""
    if "panel_assignments" in attributes:
        ids = [item["panel"] for item in attributes["panel_assignments"]]
        if None in ids:
            # A new panel cannot match an existing set. Recheck after materialization.
            return
        scope = panel_key(ids)
    kind, value, company_key, scope = identity_key(name, number, company, scope)
    own_id = instance.pk if instance else None
    candidates = ComplianceDocument.objects.filter(
        project=project, company_key=company_key, panel_key=scope,
    ).exclude(pk=own_id)
    if kind == "number":
        if candidates.filter(document_no_key=value).exists():
            raise serializers.ValidationError({
                "document_no": "This company already uses this number for the selected panels.",
            })
    elif candidates.filter(document_no_key="", document_name_key=value).exists():
        raise serializers.ValidationError({
            "document_name": "This company already has an unnumbered document with this name for the selected panels.",
        })


class ComplianceDocumentSerializer(serializers.ModelSerializer):
    status_label = serializers.SerializerMethodField()
    moc_values = serializers.ListField(
        child=serializers.ChoiceField(choices=tuple("0123456789")), max_length=10, required=False,
    )

    def get_status_label(self, document):
        if not hasattr(self, "_status_labels"):
            self._status_labels = dict(DocumentStatus.objects.filter(project=document.project_id).values_list("value", "label"))
        from .status_catalog import display_status_label
        label = self._status_labels.get(document.status, document.status.replace("_", " ").capitalize())
        label = display_status_label(document.status, label)
        if document.status == "to_be_issued" and label == "In Design" and not (document.revised_target_date or document.target_date):
            return "In Design (date missing)"
        return label

    project_slug = serializers.CharField(source="project.slug", read_only=True)
    panel_name = serializers.CharField(
        source="selected_panel_name", required=False, allow_null=True, allow_blank=True, max_length=255,
    )
    ata = serializers.CharField(
        source="selected_ata", required=False, allow_null=True, allow_blank=True, max_length=128,
    )
    cover_page = CoverPageSerializer(required=False, allow_null=True)
    panel_assignments = DocumentPanelInput(many=True, max_length=MAX_DOCUMENT_PANELS, required=False, write_only=True)
    unassigned_ata_chapters = serializers.ListField(
        child=serializers.CharField(max_length=128), max_length=MAX_DOCUMENT_ATA_CHAPTERS,
        required=False, write_only=True,
    )
    panel = serializers.PrimaryKeyRelatedField(
        queryset=Panel.objects.none(),
        allow_null=True,
        required=False,
    )
    change_reason = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        max_length=100,
    )

    class Meta:
        model = ComplianceDocument
        fields = (
            "id",
            "project_slug",
            "panel",
            "panel_name",
            "ata",
            "panel_assignments",
            "unassigned_ata_chapters",
            "cover_page",
            "document_name",
            "company",
            "signature_panel",
            "document_no",
            "document_issue",
            "responsible",
            "cat",
            "moc",
            "moc_values",
            "mom_no",
            "requirements",
            "status",
            "status_label",
            "target_date",
            "revised_target_date",
            "release_date",
            "notes",
            "version",
            "created_at",
            "updated_at",
            "change_reason",
        )
        read_only_fields = (
            "status",
            "version",
            "created_at",
            "updated_at",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project = self.context.get("project")
        if project is not None:
            self.fields["panel"].queryset = Panel.objects.filter(project=project)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        state = document_panel_data(instance)
        data.update(state)
        panels = state["panel_assignments"]
        data["panel_name"] = panels[0]["name"] if panels else None
        chapters = panels[0]["ata_chapters"] if panels else []
        data["ata"] = chapters[0] if chapters else None
        return data

    def validate_panel(self, panel):
        project = self.context.get("project")
        if panel is not None and (project is None or panel.project_id != project.pk):
            raise serializers.ValidationError("Panel must belong to the URL project.")
        return panel

    def validate_panel_name(self, name):
        if name and (CONTROL_CHARACTERS.search(name) or LINE_BREAKS.search(name)):
            raise serializers.ValidationError("Control characters are not allowed.")
        return name

    def _validate_panels(self, attributes, project):
        name = attributes.pop("selected_panel_name", None)
        legacy = "panel" in attributes or "selected_ata" in attributes or bool(name)
        panel = attributes.pop("panel", self.instance.panel if legacy and self.instance is not None else None)
        ata = attributes.pop("selected_ata", panel.ata if panel and legacy else None)
        if "panel_assignments" in attributes or "unassigned_ata_chapters" in attributes:
            prior = document_panel_data(self.instance)
            state = validate_panel_data(
                project, attributes.get("panel_assignments", prior["panel_assignments"]),
                attributes.get("unassigned_ata_chapters", prior["unassigned_ata_chapters"]),
            )
            attributes.update(state)
        elif legacy:
            if ata and panel is None:
                raise serializers.ValidationError({"ata": "Select an ATA assigned to the selected panel."})
            panels = [{
                "panel": panel.pk if panel else None, "name": panel.name if panel else name,
                "ata_chapters": [ata] if ata else [],
            }] if panel or name else []
            attributes.update(validate_panel_data(project, panels, []))

    def _normalize_moc(self, attributes):
        """Keep the numbering token and exact methods in sync, including scalar-only clients."""
        if "moc" not in attributes and "moc_values" not in attributes:
            return
        token = (attributes.get("moc") or "").upper()
        if token and token not in tuple("0123456789M"):
            raise serializers.ValidationError({"moc": "Use a digit from 0 to 9 or M."})
        if "moc_values" not in attributes:
            if token == "M" and (not self.instance or self.instance.moc == "M"):
                # Omit unknown details from legacy numbering drafts to preserve the target's list.
                attributes["moc"] = "M"
                return
            attributes["moc_values"] = [token] if token and token != "M" else []
        methods = sorted(set(attributes["moc_values"]))
        if methods:
            expected = methods[0] if len(methods) == 1 else "M"
            if "moc" in attributes and token != expected:
                raise serializers.ValidationError({"moc": "The MoC token conflicts with the selected methods."})
            token = expected
        elif token and token != "M":
            raise serializers.ValidationError({"moc_values": "Include the selected method."})
        attributes["moc"] = token or None
        attributes["moc_values"] = methods

    def validate(self, attributes):
        project = self.context.get("project")
        if project is None:
            raise serializers.ValidationError("Project context is required.")
        self._normalize_moc(attributes)
        self._validate_panels(attributes, project)
        old_number = self.instance.cover_page.number if self.instance else ""
        if "cover_page" in attributes:
            cover_page = attributes["cover_page"]
            attributes["cover_page"] = (
                {**cover_page, "number": cover_page.get("number", old_number) or ""}
                if cover_page is not None else {"number": ""}
            )
        # Numbering resolves the target document and idempotent replays after validating the form.
        if not self.context.get("numbering_draft") and not self.context.get("import_preview"):
            validate_document_identity(project, attributes, self.instance)
        attributes.pop("change_reason", None)
        self._normalize_lists(attributes)
        self._reject_control_characters(attributes)
        if attributes.get("responsible"):
            attributes["responsible"] = normalize_responsible(attributes["responsible"])
        notes = attributes.get("notes")
        if notes is not None and len(notes) > 5000:
            raise serializers.ValidationError({"notes": "Use at most 5000 characters."})
        return attributes

    @staticmethod
    def _normalize_lists(attributes):
        for field in ("requirements", "signature_panel"):
            if field not in attributes:
                continue
            values = attributes[field] or []
            if not isinstance(values, list) or len(values) > 100:
                raise serializers.ValidationError({field: "Use a list with at most 100 values."})
            cleaned = []
            for value in values:
                text = str(value).strip()
                if CONTROL_CHARACTERS.search(text) or LINE_BREAKS.search(text):
                    raise serializers.ValidationError(
                        {field: "Control characters are not allowed."}
                    )
                if len(text) > 256:
                    raise serializers.ValidationError(
                        {field: "Each value must contain at most 256 characters."}
                    )
                if text and text not in cleaned:
                    cleaned.append(text)
            attributes[field] = cleaned

    @staticmethod
    def _reject_control_characters(attributes):
        invalid_controls = [
            field
            for field, value in attributes.items()
            if isinstance(value, str) and CONTROL_CHARACTERS.search(value)
        ]
        invalid_lines = [
            field
            for field in SINGLE_LINE_FIELDS
            if isinstance(attributes.get(field), str)
            and LINE_BREAKS.search(attributes[field])
        ]
        invalid = set(invalid_controls + invalid_lines)
        if invalid:
            raise serializers.ValidationError(
                {field: "Control characters are not allowed." for field in invalid}
            )

    @staticmethod
    def _match_cover(covers, number):
        if not number:
            return None
        exact = covers.filter(number=number).first()
        if exact:
            return exact
        matches = list(covers.filter(number_key=identity_value(number))[:2])
        if len(matches) > 1:
            raise serializers.ValidationError({"cover_page": {"number": "Use the exact cover page number."}})
        return matches[0] if matches else None

    def _resolve_cover_page(self, data):
        project = self.context["project"]
        covers = CoverPage.objects.select_for_update().filter(project=project)
        current = covers.filter(pk=self.instance.cover_page_id).first() if self.instance else None
        data = {**data, "number": str(data.get("number", "")).strip()}
        matched = self._match_cover(covers, data["number"])
        shared_blank = (
            current is not None and not current.number and matched is None
            and current.compliance_documents.exclude(pk=self.instance.pk).exists()
        )
        change = decide_cover_change(
            data, creating=self.instance is None, current=current, matched=matched, shared_blank=shared_blank,
            confirmed_import=self.context.get("confirmed_import", False),
        )
        cover = change.target
        if cover is None:
            return CoverPage.objects.create(project=project, number=change.number, issue=change.issue)
        if change.revise:
            user = self.context["request"].user
            # Adding a document cannot silently revise an existing shared cover.
            if self.instance is None:
                require_compliance_permission(user, project, "edit")
            cover.number = change.number
            cover.issue = change.issue
            cover.version += 1
            cover._history_user = user
            cover.save(update_fields=["number", "issue", "version"])
            version_shared_documents(
                cover, user, editing_document_id=self.instance.pk if self.instance else None,
            )
        return cover

    @transaction.atomic
    def create(self, validated_data):
        from .status_catalog import ensure_status, lock_status_project
        with lock_status_project(self.context["project"]):
            ensure_status(self.context["project"], "unknown", "Unknown")
            cover_data = validated_data.pop("cover_page", {})
            state = self._take_panels(validated_data)
            validate_document_identity(self.context["project"], {**validated_data, **(state or {})})
            cover_page = self._resolve_cover_page(cover_data)
            document = ComplianceDocument(
                **validated_data,
                project=self.context["project"],
                cover_page=cover_page,
            )
            document.full_clean()
            document._history_user = self.context["request"].user
            document.save()
            if state is not None:
                store_panel_data(document, state)
            return document

    @transaction.atomic
    def update(self, instance, validated_data):
        technical_identity = (instance.document_no, instance.document_issue, instance.company_key, instance.panel_key)
        cover_id = instance.cover_page_id
        cover_page_data = validated_data.pop("cover_page", None)
        state = self._take_panels(validated_data, instance)
        validate_document_identity(self.context["project"], {**validated_data, **(state or {})}, instance)
        if cover_page_data is not None:
            instance.cover_page = self._resolve_cover_page(cover_page_data)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.full_clean()
        instance._history_user = self.context["request"].user
        instance._change_reason = str(self.initial_data.get("change_reason", "")).strip()[:100]
        instance.save()
        # Retire evidence on identity changes, even if a subsequent edit restores the old label.
        if technical_identity != (instance.document_no, instance.document_issue, instance.company_key, instance.panel_key):
            RevisionCheck.objects.filter(follow__document=instance, target=RevisionCheck.Target.DOCUMENT).delete()
        if cover_id != instance.cover_page_id:
            RevisionCheck.objects.filter(follow__document=instance, target=RevisionCheck.Target.COVER).delete()
        if state is not None:
            store_panel_data(instance, state)
        return instance

    def _take_panels(self, validated_data, instance=None):
        if "panel_assignments" not in validated_data:
            return None
        project = self.context["project"]
        panels = validated_data.pop("panel_assignments")
        unassigned = validated_data.pop("unassigned_ata_chapters")
        state = validate_panel_data(project, panels, unassigned, lock=True)
        if instance is not None and state == document_panel_data(instance):
            return None
        state = materialize_panel_data(project, state)
        validated_data["panel_snapshot"] = state
        validated_data["panel_id"] = state["panel_assignments"][0]["panel"] if state["panel_assignments"] else None
        return state


class WorkflowEventSerializer(serializers.ModelSerializer):
    actor = serializers.StringRelatedField()

    class Meta:
        model = WorkflowEvent
        fields = (
            "id",
            "sequence",
            "previous_status",
            "status",
            "effective_date",
            "reason",
            "source",
            "actor",
            "created_at",
        )


class ImportAuditSerializer(serializers.ModelSerializer):
    imported_by_username = serializers.SerializerMethodField()

    class Meta:
        model = ImportAudit
        fields = (
            "id",
            "project",
            "source_filename",
            "source_size",
            "source_sha256",
            "imported_by",
            "imported_by_username",
            "request_id",
            "header_row",
            "mapped_columns",
            "unmapped_columns",
            "missing_columns",
            "total_rows",
            "created_count",
            "updated_count",
            "unchanged_count",
            "skipped_count",
            "skipped_summary",
            "rejected_count",
            "error_summary",
            "warning_count",
            "warning_summary",
            "status",
            "started_at",
            "completed_at",
            "duration_ms",
        )
        read_only_fields = fields

    def get_imported_by_username(self, audit):
        return getattr(audit.imported_by, "username", "")
