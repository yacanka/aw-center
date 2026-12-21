"""Document lifecycle, work, review, tracking and notification endpoints."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from requests.exceptions import RequestException
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.api_errors import error_response
from awcenter.pagination import StandardResultsSetPagination
from orgs.access_policy import has_project_role, require_project_role
from orgs.models import ProjectRoleAssignment

from .project_scope import ProjectComplianceMixin
from .models import NotificationPolicy, ReviewTask, TrackingProfile
from .serializers import (
    ReviewTaskSerializer,
    TrackingProfileSerializer,
    parse_expected_version,
    tracking_responsible_options,
)
from .services import (
    replace_notification_policy,
    decide_review,
    request_review,
    refresh_docproof_tracking,
    set_archive_state,
    transition_document,
    update_tracking_profile,
    update_work,
)


class TransitionInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    status = serializers.CharField(max_length=128)
    effective_date = serializers.DateField()
    next_action_due_date = serializers.DateField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class TransitionView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def post(self, request, project_slug, document_id):
        serializer = TransitionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        document, event = transition_document(
            project=self.project,
            document_id=document_id,
            expected_version=values["version"],
            new_status=values["status"],
            effective_date=values["effective_date"],
            next_action_due_date=values.get("next_action_due_date"),
            reason=values["reason"],
            user=request.user,
        )
        return Response(
            {"document_id": document.pk, "version": document.version, "event_id": event.pk}
        )


class WorkInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    owner = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True),
        allow_null=True,
        required=False,
    )
    owner_group = serializers.PrimaryKeyRelatedField(
        queryset=Group.objects.all(), allow_null=True, required=False
    )
    next_action_due_date = serializers.DateField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class WorkView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        return Response(_work_payload(document))

    def put(self, request, project_slug, document_id):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        serializer = WorkInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        updated = update_work(
            project=self.project,
            document_id=document_id,
            expected_version=values.pop("version"),
            values={
                key: values[key]
                for key in ("owner", "owner_group", "next_action_due_date")
                if key in values
            },
            reason=values.pop("reason"),
            user=request.user,
        )
        return Response(_work_payload(updated))


class ArchiveInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class ArchiveView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.MANAGER
    archived = True

    def post(self, request, project_slug, document_id):
        serializer = ArchiveInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        document = set_archive_state(
            project=self.project,
            document_id=document_id,
            expected_version=values["version"],
            archived=self.archived,
            reason=values["reason"],
            user=request.user,
        )
        return Response(
            {"id": document.pk, "is_archived": document.is_archived, "version": document.version}
        )


class RestoreView(ArchiveView):
    archived = False


class ActivityView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        from .activity import paginated_activity

        return paginated_activity(document, request)


class ReviewRequestInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    kind = serializers.ChoiceField(choices=ReviewTask.Kind.choices)
    assignee = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True)
    )
    due_date = serializers.DateField(required=False, allow_null=True)
    request_note = serializers.CharField(min_length=3, max_length=500)


class ReviewCollectionView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(
            document.review_tasks.select_related("document", "document__project"),
            request,
        )
        return paginator.get_paginated_response(
            ReviewTaskSerializer(
                page,
                many=True,
                context=self.review_context(),
            ).data
        )

    def post(self, request, project_slug, document_id):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        serializer = ReviewRequestInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        task = request_review(
            project=self.project,
            document_id=document_id,
            expected_version=values["version"],
            kind=values["kind"],
            assignee=values["assignee"],
            due_date=values.get("due_date"),
            request_note=values["request_note"],
            user=request.user,
        )
        return Response(
            ReviewTaskSerializer(task, context=self.review_context()).data,
            status=status.HTTP_201_CREATED,
        )


class ReviewDecisionInputSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=(
            ReviewTask.Status.APPROVED,
            ReviewTask.Status.CHANGES_REQUESTED,
            ReviewTask.Status.CANCELLED,
        )
    )
    decision_note = serializers.CharField(min_length=3, max_length=500)


class ReviewDecisionView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.VIEWER

    def post(self, request, project_slug, document_id, review_id):
        serializer = ReviewDecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = decide_review(
            project=self.project,
            document_id=document_id,
            review_id=review_id,
            decision=serializer.validated_data["status"],
            note=serializer.validated_data["decision_note"],
            user=request.user,
        )
        return Response(ReviewTaskSerializer(task, context=self.review_context()).data)


class TrackingView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        profile = TrackingProfile.objects.filter(document=document).first()
        if profile is None:
            return Response(_empty_tracking_payload(document))
        return Response(TrackingProfileSerializer(profile).data)

    def put(self, request, project_slug, document_id):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        profile = update_tracking_profile(
            project=self.project,
            document_id=document_id,
            expected_version=parse_expected_version(request.data, minimum=0),
            payload=request.data,
            user=request.user,
        )
        return Response(TrackingProfileSerializer(profile).data)


class DocProofRefreshInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=0)


class DocProofRefreshView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def post(self, request, project_slug, document_id):
        from integrations.connections.service import ConnectionsError

        serializer = DocProofRefreshInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            profile = refresh_docproof_tracking(
                project=self.project,
                document_id=document_id,
                expected_version=serializer.validated_data["version"],
                user=request.user,
            )
        except ConnectionsError as error:
            return error_response(error.detail, error.code, response_status=error.status)
        except RequestException:
            return error_response(
                "DocProof could not be reached.",
                code="DOCPROOF_UNAVAILABLE",
                response_status=503,
            )
        return Response(TrackingProfileSerializer(profile).data)

class NotificationPolicyInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=0)
    event_rules = serializers.DictField()
    change_note = serializers.CharField(min_length=3, max_length=255)

    def validate_event_rules(self, value):
        from .notifications import SUPPORTED_EVENTS

        unknown = set(value) - SUPPORTED_EVENTS
        if unknown:
            raise serializers.ValidationError("Rules contain unsupported events.")
        normalized = {}
        for event_type, rule in value.items():
            if not isinstance(rule, dict) or set(rule) - {"enabled"}:
                raise serializers.ValidationError(
                    "Each event rule may contain only an enabled boolean."
                )
            enabled = rule.get("enabled", True)
            if not isinstance(enabled, bool):
                raise serializers.ValidationError("Event enabled values must be booleans.")
            normalized[event_type] = {"enabled": enabled}
        return normalized


class NotificationPolicyView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        policy = NotificationPolicy.objects.filter(
            project=self.project,
            is_active=True,
        ).first()
        return Response(
            _notification_policy_payload(
                policy,
                can_manage=has_project_role(
                    request.user,
                    self.project,
                    ProjectRoleAssignment.Domain.COMPLIANCE,
                    ProjectRoleAssignment.Role.MANAGER,
                ),
            )
        )

    def put(self, request, project_slug):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.MANAGER,
        )
        serializer = NotificationPolicyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        policy = replace_notification_policy(
            project=self.project, actor=request.user, **serializer.validated_data,
        )
        return Response(_notification_policy_payload(policy, can_manage=True))


def _empty_tracking_payload(document):
    return {
        "responsible_mode": TrackingProfile.ResponsibleMode.AUTOMATIC,
        "responsible_person_ids": [],
        "responsible_options": tracking_responsible_options(document),
        "notification_enabled": False,
        "notification_events": [],
        "docproof_issue": "",
        "docproof_status": "never_checked",
        "docproof_checked_at": None,
        "notification_checked_at": None,
        "version": 0,
        "updated_at": None,
    }


def _work_payload(document):
    return {
        "owner": document.owner_id,
        "owner_username": getattr(document.owner, "username", ""),
        "owner_group": document.owner_group_id,
        "owner_group_name": getattr(document.owner_group, "name", ""),
        "next_action_due_date": document.next_action_due_date,
        "version": document.version,
    }


def _notification_policy_payload(policy, *, can_manage=False):
    if policy is None:
        return {
            "version": 0,
            "event_rules": {},
            "change_note": "",
            "updated_at": None,
            "allowed_actions": {"manage": can_manage},
        }
    return {
        "version": policy.version,
        "event_rules": policy.event_rules,
        "change_note": policy.change_note,
        "updated_by": policy.updated_by_username,
        "updated_at": policy.created_at,
        "allowed_actions": {"manage": can_manage},
    }
