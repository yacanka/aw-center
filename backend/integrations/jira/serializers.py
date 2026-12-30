from rest_framework import serializers

from orgs.access_policy import enabled_for_module

from .client import validated_personal_access_token


class JiraSessionConnectSerializer(serializers.Serializer):
    """Accept an opaque JIRA credential only at the canonical session resource."""

    JSESSIONID = serializers.CharField(
        required=False,
        write_only=True,
        min_length=8,
        max_length=4096,
        trim_whitespace=True,
    )
    personal_access_token = serializers.CharField(
        required=False,
        write_only=True,
        min_length=8,
        max_length=4096,
        trim_whitespace=True,
    )

    def validate(self, attrs):
        if ("JSESSIONID" in attrs) == ("personal_access_token" in attrs):
            raise serializers.ValidationError("Provide exactly one JIRA credential.")
        return attrs

    def validate_personal_access_token(self, value):
        try:
            return validated_personal_access_token(value)
        except ValueError:
            raise serializers.ValidationError("Enter a valid JIRA personal access token.") from None

    def validate_JSESSIONID(self, value):
        if any(character.isspace() for character in value):
            raise serializers.ValidationError("Enter a valid JIRA session credential.")
        return value


def validate_jira_project_slug(value):
    if not enabled_for_module("jira").filter(slug=value).exists():
        raise serializers.ValidationError("Select an enabled project supporting JIRA.")


class JiraProjectSlugs(serializers.ListField):
    """Keep the list contract while requiring exactly one JIRA project."""

    child = serializers.SlugField(max_length=50)

    def __init__(self, *, required=True):
        super().__init__(source="projects", allow_empty=False, max_length=1, required=required)

    def to_internal_value(self, data):
        slugs = super().to_internal_value(data)
        if len(set(slugs)) != len(slugs):
            raise serializers.ValidationError("Project slugs must be unique.")
        projects = enabled_for_module("jira").in_bulk(slugs, field_name="slug")
        if len(projects) != len(slugs):
            raise serializers.ValidationError("Select only enabled projects supporting JIRA.")
        return [projects[slug] for slug in slugs]
