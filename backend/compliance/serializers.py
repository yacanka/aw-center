"""Concrete serializers for the canonical compliance aggregate."""

import re

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import APIException

from orgs.models import Panel, Person
from integrations.docproof import normalize_document_number

from .notifications import SUPPORTED_EVENTS
from .identity import identity_key, identity_value
from .panel_assignments import (
    MAX_DOCUMENT_ATA_CHAPTERS, MAX_DOCUMENT_PANELS,
    document_panel_data, eligible_responsibles, materialize_panel_data, store_panel_data, validate_panel_data,
)
from .review_invalidation import invalidate_shared_cover_reviews

from .models import (
    ComplianceDocument,
    DocumentStatus,
    CoverPage,
    ImportAudit,
    ReviewTask,
    TrackingProfile,
    WorkflowEvent,
)


CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
LINE_BREAKS = re.compile(r"[\r\n]")
SINGLE_LINE_FIELDS = frozenset(
    {
        "document_name",
        "document_no",
        "document_issue",
        "responsible",
    }
)


def tracking_responsible_options(document):
    people = eligible_responsibles(document).order_by("name", "person_id")
    return [
        {
            "id": person.pk,
            "name": person.name,
            "email": person.email,
        }
        for person in people
    ]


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


class CoverPageVersionConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "COVER_PAGE_VERSION_CONFLICT"
    default_detail = "This cover page changed after you opened it."


class DocumentPanelInput(serializers.Serializer):
    panel = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    name = serializers.CharField(max_length=255, required=False)
    ata_chapters = serializers.ListField(
        child=serializers.CharField(max_length=128), max_length=MAX_DOCUMENT_ATA_CHAPTERS, default=list,
    )


def validate_document_identity(project, attributes, instance=None, identity_ids=None):
    name = attributes.get("document_name", instance.document_name if instance else "")
    number = attributes.get("document_no", instance.document_no if instance else None)
    key = identity_key(name, number)
    own_id = instance.pk if instance else None
    if identity_ids is None:
        candidates = ComplianceDocument.objects.filter(project=project).exclude(pk=own_id)
        if key[0] == "number":
            duplicate = candidates.exclude(document_no_key="").filter(document_no_key=key[1]).exists()
        else:
            duplicate = candidates.filter(document_no_key="", document_name_key=key[1]).exists()
    else:
        duplicate = bool(identity_ids.get(key, set()) - {own_id})
    if duplicate:
        if key[0] == "number":
            raise serializers.ValidationError({"document_no": "This document number already exists in the project."})
        raise serializers.ValidationError({"document_name": "An unnumbered document with this name already exists in the project."})


class ComplianceDocumentSerializer(serializers.ModelSerializer):
    status_label = serializers.SerializerMethodField()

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
            "signature_panel",
            "document_no",
            "document_issue",
            "responsible",
            "cat",
            "moc",
            "mom_no",
            "requirements",
            "status",
            "status_label",
            "target_date",
            "revised_target_date",
            "release_date",
            "notes",
            "owner",
            "owner_group",
            "next_action_due_date",
            "is_archived",
            "archived_at",
            "archived_by",
            "archive_reason",
            "version",
            "created_at",
            "updated_at",
            "change_reason",
        )
        read_only_fields = (
            "status",
            "owner",
            "owner_group",
            "next_action_due_date",
            "is_archived",
            "archived_at",
            "archived_by",
            "archive_reason",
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

    def validate(self, attributes):
        project = self.context.get("project")
        if project is None:
            raise serializers.ValidationError("Project context is required.")
        self._validate_panels(attributes, project)
        old_number = self.instance.cover_page.number if self.instance else ""
        if "cover_page" in attributes:
            cover_page = attributes["cover_page"]
            attributes["cover_page"] = (
                {**cover_page, "number": cover_page.get("number", old_number) or ""}
                if cover_page is not None else {"number": ""}
            )
        # Numbering resolves the target document and idempotent replays after validating the form.
        if not self.context.get("numbering_draft"):
            validate_document_identity(project, attributes, self.instance, self.context.get("import_identity_ids"))
        attributes.pop("change_reason", None)
        self._normalize_lists(attributes)
        self._reject_control_characters(attributes)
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

    def _resolve_cover_page(self, data):
        number = str(data.get("number", "")).strip()
        issue_provided = "issue" in data
        issue = data.get("issue")
        expected_version = data.get("version")
        covers = CoverPage.objects.select_for_update().filter(project=self.context["project"])
        current = covers.filter(pk=self.instance.cover_page_id).first() if self.instance else None
        cover_page = covers.filter(number=number).first() if number else None
        if number and cover_page is None:
            matches = list(covers.filter(number_key=identity_value(number))[:2])
            if len(matches) > 1:
                raise serializers.ValidationError({"cover_page": {"number": "Use the exact cover page number."}})
            if matches:
                cover_page = matches[0]
                number = cover_page.number
        if current and not current.number and cover_page is None:
            shared = current.compliance_documents.exclude(pk=self.instance.pk).exists()
            if not shared or (not number and (not issue_provided or (issue or "") == (current.issue or ""))):
                cover_page = current
                if not shared and expected_version is None:
                    expected_version = current.version
        if cover_page is None:
            if current and not issue_provided and (
                not current.number or (number and not self.context.get("confirmed_import"))
            ):
                issue = current.issue
            return CoverPage.objects.create(
                project=self.context["project"], number=number, issue=issue,
            )
        if self.instance is None and expected_version is None and issue in (None, ""):
            return cover_page
        if cover_page.number != number or (issue_provided and (cover_page.issue or "") != (issue or "")):
            # A document carries its original cover's version. Only a confirmed
            # import has checked both the target identity and its revision.
            if current and current.pk != cover_page.pk and not self.context.get("confirmed_import"):
                raise CoverPageVersionConflict()
            if expected_version != cover_page.version:
                raise CoverPageVersionConflict()
            cover_page.number = number
            if issue_provided:
                cover_page.issue = issue
            cover_page.version += 1
            cover_page._history_user = self.context["request"].user
            cover_page.save(update_fields=["number", "issue", "version"])
            invalidate_shared_cover_reviews(
                cover_page,
                self.context["request"].user,
                editing_document_id=self.instance.pk if self.instance else None,
            )
        return cover_page

    @transaction.atomic
    def create(self, validated_data):
        from .status_catalog import ensure_status, lock_status_project
        with lock_status_project(self.context["project"]):
            ensure_status(self.context["project"], "unknown", "Unknown")
            cover_data = validated_data.pop("cover_page", {})
            validate_document_identity(self.context["project"], validated_data)
            state = self._take_panels(validated_data)
            cover_page = self._resolve_cover_page(cover_data)
            document = ComplianceDocument(
                **validated_data,
                project=self.context["project"],
                cover_page=cover_page,
                owner=self.context["request"].user,
            )
            document.full_clean()
            document._history_user = self.context["request"].user
            document.save()
            if state is not None:
                store_panel_data(document, state)
            return document

    @transaction.atomic
    def update(self, instance, validated_data):
        previous_number, previous_issue = instance.document_no, instance.document_issue
        cover_page_data = validated_data.pop("cover_page", None)
        validate_document_identity(self.context["project"], validated_data, instance)
        state = self._take_panels(validated_data, instance)
        if cover_page_data is not None:
            instance.cover_page = self._resolve_cover_page(cover_page_data)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.full_clean()
        instance._history_user = self.context["request"].user
        instance._change_reason = str(self.initial_data.get("change_reason", "")).strip()[:100]
        instance.save()
        if state is not None:
            store_panel_data(instance, state)
        self._reconcile_docproof_evidence(instance, previous_number, previous_issue)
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

    def _reconcile_docproof_evidence(self, document, previous_number, previous_issue):
        """Keep cached vendor evidence bound to the edited technical identity."""

        number_changed = (
            normalize_document_number(previous_number or "")
            != normalize_document_number(document.document_no or "")
        )
        issue_changed = str(previous_issue or "").strip() != str(document.document_issue or "").strip()
        if not number_changed and not issue_changed:
            return
        profile = TrackingProfile.objects.select_for_update().filter(document=document).first()
        if profile is None:
            return
        if number_changed:
            profile.docproof_issue = ""
            profile.docproof_status = "never_checked"
            profile.docproof_checked_at = None
        elif (
            profile.docproof_status in {"current", "revision_available"}
            and profile.docproof_checked_at
        ):
            profile.docproof_status = (
                "current" if profile.docproof_issue == str(document.document_issue or "").strip()
                else "revision_available"
            )
        # Advance the same fence used by preference writes and in-flight checks.
        profile.version += 1
        profile.updated_by = self.context["request"].user
        profile.updated_at = timezone.now()
        profile.save(update_fields=[
            "docproof_issue", "docproof_status", "docproof_checked_at",
            "version", "updated_by", "updated_at",
        ])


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
            "next_action_due_date",
            "reason",
            "source",
            "actor",
            "created_at",
        )


class ReviewTaskSerializer(serializers.ModelSerializer):
    allowed_actions = serializers.SerializerMethodField()

    class Meta:
        model = ReviewTask
        fields = (
            "id",
            "kind",
            "status",
            "assignee",
            "assignee_username",
            "requested_by_username",
            "decided_by_username",
            "due_date",
            "request_note",
            "decision_note",
            "source_version",
            "created_at",
            "decided_at",
            "allowed_actions",
        )
        read_only_fields = fields

    def get_allowed_actions(self, task):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or task.status != ReviewTask.Status.PENDING:
            return {"approve": False, "request_changes": False, "cancel": False}
        is_current = not task.document.is_archived and task.source_version == task.document.version
        is_manager = self.context.get("is_review_manager", False)
        can_decide = is_current and (task.assignee_id == user.pk or is_manager)
        return {
            "approve": can_decide,
            "request_changes": can_decide,
            "cancel": is_current and is_manager,
        }


class TrackingProfileSerializer(serializers.ModelSerializer):
    responsible_person_ids = serializers.PrimaryKeyRelatedField(
        source="responsible_people",
        queryset=Person.objects.all(),
        many=True,
        required=False,
    )
    responsible_options = serializers.SerializerMethodField()

    class Meta:
        model = TrackingProfile
        fields = (
            "responsible_mode",
            "responsible_person_ids",
            "responsible_options",
            "notification_enabled",
            "notification_events",
            "docproof_issue",
            "docproof_status",
            "docproof_checked_at",
            "notification_checked_at",
            "version",
            "updated_at",
        )
        read_only_fields = (
            "docproof_issue",
            "docproof_status",
            "docproof_checked_at",
            "notification_checked_at",
            "version",
            "updated_at",
            "responsible_options",
        )

    def get_responsible_options(self, profile):
        document = profile.document if profile else self.context.get("document")
        return tracking_responsible_options(document)

    def validate_notification_events(self, values):
        events = list(dict.fromkeys(values or []))
        if len(events) > len(SUPPORTED_EVENTS) or not set(events).issubset(
            SUPPORTED_EVENTS
        ):
            raise serializers.ValidationError("Select only supported notification events.")
        return events

    def validate_responsible_person_ids(self, values):
        if len(values) > 100:
            raise serializers.ValidationError("Use a list with at most 100 person IDs.")
        return list({person.pk: person for person in values}.values())

    def validate(self, attributes):
        profile = self.instance
        document = profile.document if profile else self.context.get("document")
        mode = attributes.get(
            "responsible_mode",
            getattr(profile, "responsible_mode", TrackingProfile.ResponsibleMode.AUTOMATIC),
        )
        responsible_people = attributes.get("responsible_people")
        if responsible_people is None:
            responsible_people = (
                list(profile.responsible_people.all())
                if profile is not None and profile.pk
                else []
            )
        person_ids = {person.pk for person in responsible_people}
        enabled = attributes.get(
            "notification_enabled",
            getattr(profile, "notification_enabled", False),
        )
        events = attributes.get(
            "notification_events",
            getattr(profile, "notification_events", []),
        )
        if document is None:
            raise serializers.ValidationError("Document context is required.")
        allowed_ids = set(eligible_responsibles(document).values_list("pk", flat=True))
        if mode == TrackingProfile.ResponsibleMode.CUSTOM and not person_ids.issubset(allowed_ids):
            raise serializers.ValidationError(
                {"responsible_person_ids": "Select people assigned to the document panel."}
            )
        if enabled:
            has_recipients = (
                bool(allowed_ids)
                if mode == TrackingProfile.ResponsibleMode.AUTOMATIC
                else bool(person_ids)
            )
            if not has_recipients:
                raise serializers.ValidationError(
                    {"responsible_person_ids": "Assign at least one panel responsible before enabling notifications."}
                )
            if not events:
                raise serializers.ValidationError(
                    {"notification_events": "Select at least one notification event."}
                )
        return attributes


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
