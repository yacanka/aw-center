"""Canonical DCC record serializers."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from .workflow_models import JiraTrackedIssue
from .serializers import JiraProjectSlugs, validate_jira_project_slug
from .services.jira_links import build_jira_issue_url


class WatcherStatusBatchSerializer(serializers.Serializer):
    record_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=25)

    def validate_record_ids(self, values):
        if len(values) != len(set(values)):
            raise serializers.ValidationError("Select each tracked issue once.")
        return values


class JiraTrackedIssueFilterSerializer(serializers.Serializer):
    issue = serializers.CharField(required=False, max_length=64)
    title = serializers.CharField(required=False, max_length=255)
    project_slug = serializers.SlugField(max_length=50, validators=[validate_jira_project_slug], required=False)


class JiraTrackedIssueSerializer(serializers.ModelSerializer):
    jira_issue_url = serializers.SerializerMethodField()
    project_slugs = serializers.SlugRelatedField(
        source="projects",
        many=True,
        read_only=True,
        slug_field="slug",
    )

    class Meta:
        model = JiraTrackedIssue
        fields = [
            "id",
            "issue",
            "jira_issue_url",
            "title",
            "components",
            "owner",
            "assigned_users",
            "project_slugs",
            "version",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_jira_issue_url(self, instance):
        return build_jira_issue_url(instance.issue)


class JiraTrackedIssueMutationSerializer(serializers.Serializer):
    issue = serializers.RegexField(
        r"^[A-Z][A-Z0-9_]{1,19}-[1-9][0-9]*$",
        max_length=64,
    )
    title = serializers.CharField(min_length=1, max_length=255, trim_whitespace=True)
    assigned_users = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(),
        many=True,
        required=False,
        default=list,
    )
    project_slugs = JiraProjectSlugs()


class JiraTrackedIssueUpdateSerializer(serializers.Serializer):
    issue = serializers.RegexField(
        r"^[A-Z][A-Z0-9_]{1,19}-[1-9][0-9]*$",
        max_length=64,
        required=False,
    )
    assigned_users = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(),
        many=True,
        required=False,
    )
    project_slugs = JiraProjectSlugs(required=False)
    version = serializers.IntegerField(min_value=1)

    def validate(self, values):
        if "title" in self.initial_data or "active" in self.initial_data:
            raise serializers.ValidationError("The title is supplied by JIRA; tracking is always enabled.")
        return values


class JiraTrackedIssueDeleteSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
