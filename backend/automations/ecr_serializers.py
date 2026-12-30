"""Owner-safe HTTP serializers for ECR workflows."""

import json

from rest_framework import serializers

from integrations.jira.contracts import normalize_project_key, validate_extra_fields
from jobs.models import JobStatus
from orgs.access_policy import enabled_for_module

from .ecr_access import OPERATOR, PUBLISHER, ecr_roles
from .ecr_contracts import ecr_parent_description
from .ecr_parser import MAX_CELL_CHARACTERS, SNAPSHOT_KEYS, normalize_cell
from .models import EcrWorkflow, EcrWorkflowEvent, EcrWorkflowStatus

MAX_ECR_PROJECTS = 1
MAX_ECR_SUBTASKS = 20


class EcrCreateSerializer(serializers.Serializer):
    project_slugs = serializers.ListField(
        child=serializers.SlugField(max_length=64),
        allow_empty=False,
        max_length=MAX_ECR_PROJECTS,
    )

    def validate_project_slugs(self, values):
        if len(set(values)) != len(values):
            raise serializers.ValidationError("Project slugs must be unique.")
        projects = list(
            enabled_for_module("jira").filter(slug__in=values).order_by("slug")
        )
        if {project.slug for project in projects} != set(values):
            raise serializers.ValidationError("Select only enabled projects supporting JIRA.")
        return projects


class EcrSubtaskSerializer(serializers.Serializer):
    summary = serializers.CharField(min_length=1, max_length=255, trim_whitespace=True)
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=5000,
        trim_whitespace=True,
    )
    assignee = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=255,
        trim_whitespace=True,
    )
    priority = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=50,
        trim_whitespace=True,
    )
    due_date = serializers.DateField(required=False, allow_null=True, default=None)


class EcrApprovalSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    project_key = serializers.CharField(max_length=20)
    extra_fields = serializers.JSONField(required=False, default=dict)
    corrections = serializers.JSONField(required=False, default=dict)
    subtasks = EcrSubtaskSerializer(
        many=True,
        required=False,
        default=list,
        allow_empty=True,
        max_length=MAX_ECR_SUBTASKS,
    )

    def validate_project_key(self, value):
        return normalize_project_key(value)

    def validate_corrections(self, value):
        """Accept only bounded ECR text, never project grants or JIRA fields."""

        if not isinstance(value, dict) or not value.keys() <= set(SNAPSHOT_KEYS):
            raise serializers.ValidationError("Corrections must use known ECR fields.")
        corrections = {}
        for key, text in value.items():
            limit = 255 if key == "title" else MAX_CELL_CHARACTERS
            if not isinstance(text, str) or len(text) > limit:
                raise serializers.ValidationError(f"{key} must be text of at most {limit} characters.")
            corrections[key] = normalize_cell(text)
            if key in {"title", "ecr_number"} and not corrections[key]:
                raise serializers.ValidationError("The ECR number and title are required.")
        # Never silently truncate a user edit at the JIRA description boundary.
        if corrections:
            snapshot = self.instance.snapshot if self.instance is not None else {}
            ecr_parent_description({**snapshot, **corrections}, require_complete=True)
        return corrections

    def validate_extra_fields(self, value):
        protected = {"project", "summary", "description", "issuetype", "labels"}
        normalized = validate_extra_fields(value)
        if protected.intersection(normalized):
            raise serializers.ValidationError(
                "Base JIRA fields are controlled by the ECR workflow."
            )
        return normalized


class EcrVersionSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)


class EcrWorkflowEventSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source="event_type")

    class Meta:
        model = EcrWorkflowEvent
        fields = ["type", "version", "code", "created_at"]


class EcrWorkflowSerializer(serializers.ModelSerializer):
    project_slugs = serializers.SlugRelatedField(
        source="projects",
        many=True,
        read_only=True,
        slug_field="slug",
    )
    approval = serializers.SerializerMethodField()
    publication = serializers.SerializerMethodField()
    allowed_actions = serializers.SerializerMethodField()

    class Meta:
        model = EcrWorkflow
        fields = [
            "id",
            "status",
            "version",
            "project_slugs",
            "snapshot",
            "approval",
            "publication",
            "allowed_actions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_approval(self, workflow):
        result = {
            "project_key": workflow.project_key,
            "extra_fields": workflow.extra_fields,
            "subtasks": normalized_public_subtasks(workflow.selected_subtasks),
            "approved_at": workflow.approved_at,
            "rejected_at": workflow.rejected_at,
        }
        corrections = (workflow.publication_state or {}).get("corrections")
        if corrections:
            result["corrections"] = corrections
        return result

    def get_publication(self, workflow):
        state = workflow.publication_state or {}
        job = workflow.publication_job
        subtask_keys = state.get("subtask_keys")
        confirmed = len(subtask_keys) if isinstance(subtask_keys, dict) else 0
        last_error = None
        if workflow.last_error_code:
            last_error = {
                "code": workflow.last_error_code,
                "detail": workflow.last_error_message,
            }
        return {
            "job_id": str(job.id) if job else None,
            "job_status": job.status if job else None,
            "jira_issue_key": workflow.jira_issue_key,
            "attachment_confirmed": bool(state.get("attachment_confirmed")),
            "subtasks_confirmed": confirmed,
            "subtasks_total": len(workflow.selected_subtasks or ()),
            "published_at": workflow.published_at,
            "last_error": last_error,
        }

    def get_allowed_actions(self, workflow):
        request = self.context.get("request")
        actor = getattr(request, "user", None)
        roles = ecr_roles(actor, workflow, grants=self.context.get("project_grants"))
        operator = OPERATOR in roles
        publisher = PUBLISHER in roles
        job = workflow.publication_job
        can_cancel = bool(
            publisher
            and workflow.status == EcrWorkflowStatus.PUBLISHING
            and job
            and job.status in {JobStatus.QUEUED, JobStatus.RUNNING}
        )
        return {
            "approve": operator and workflow.status == EcrWorkflowStatus.REVIEW,
            "reject": operator and workflow.status == EcrWorkflowStatus.REVIEW,
            "publish": publisher and workflow.status == EcrWorkflowStatus.APPROVED,
            "resume": publisher
            and workflow.status
            in {
                EcrWorkflowStatus.FAILED,
                EcrWorkflowStatus.CANCELLED,
                EcrWorkflowStatus.RECONCILIATION_REQUIRED,
            },
            "cancel": can_cancel,
        }


class EcrWorkflowDetailSerializer(EcrWorkflowSerializer):
    events = serializers.SerializerMethodField()

    class Meta(EcrWorkflowSerializer.Meta):
        fields = [*EcrWorkflowSerializer.Meta.fields, "events"]

    def get_events(self, workflow):
        events = list(workflow.events.order_by("-created_at", "-id")[:100])
        return EcrWorkflowEventSerializer(reversed(events), many=True).data


def normalized_public_subtasks(values):
    """Keep the stable public subtask shape even for empty optional values."""

    result = []
    for value in values or ():
        if not isinstance(value, dict):
            continue
        result.append(
            {
                "summary": str(value.get("summary") or ""),
                "description": str(value.get("description") or ""),
                "assignee": str(value.get("assignee") or ""),
                "priority": str(value.get("priority") or ""),
                "due_date": value.get("due_date") or None,
            }
        )
    return result


def parse_project_slugs(data) -> list[str]:
    """Accept a JSON array string and repeated multipart values."""

    getlist = getattr(data, "getlist", None)
    values = getlist("project_slugs") if getlist else [data.get("project_slugs")]
    values = [value for value in values if value not in (None, "")]
    if len(values) == 1 and isinstance(values[0], str):
        try:
            decoded = json.loads(values[0])
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, list):
            values = decoded
    return values
