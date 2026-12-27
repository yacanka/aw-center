import hashlib
import json

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers

from awcenter.database_errors import ContentConflict
from .models import DDF


def is_comment_row(row):
    """Keep all imported columns after the number, section and review text."""
    return isinstance(row, list) and len(row) >= 3 and all(isinstance(cell, str) for cell in row)


def is_comment_table(comments):
    return isinstance(comments, list) and all(is_comment_row(row) for row in comments)


class DDFAssessmentSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    comments = serializers.JSONField()

    def validate_comments(self, comments):
        if not isinstance(comments, list) or not comments:
            raise serializers.ValidationError("Add at least one comment to assess.")
        for number, row in enumerate(comments, start=1):
            if not is_comment_row(row):
                raise serializers.ValidationError(
                    f"Comment {number} needs text cells for the number, authority and review."
                )
            if not row[2].strip():
                raise serializers.ValidationError(f"Comment {number} is missing review text in the third cell.")
        return comments


class DDFSerializer(serializers.ModelSerializer):
    comments_revision = serializers.SerializerMethodField()

    class Meta:
        model = DDF
        fields = [
            "id", "project", "doc_name", "doc_no", "doc_issue", "date", "commentor",
            "comments", "comments_revision", "comment_types", "path",
        ]
        read_only_fields = ["comment_types"]

    def validate_comments(self, comments):
        # An older full form may echo legacy rows unchanged on a metadata edit.
        if self.instance is not None and comments == self.instance.comments:
            return comments
        if not is_comment_table(comments):
            raise serializers.ValidationError("Each comment must contain at least three text cells.")
        return comments

    def get_comments_revision(self, instance):
        """An editor can echo the revision to detect changes since the form opened."""
        source = json.dumps(instance.comments, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(source.encode()).hexdigest()

    @transaction.atomic
    def update(self, instance, validated_data):
        # The revision is optional for older clients. A concurrent assessment
        # changes only comment_types and must not invalidate an open editor.
        owner_record = DDF.objects.filter(pk=instance.pk, created_by_id=instance.created_by_id)
        target = owner_record
        has_revision = "comments_revision" in self.initial_data
        if (
            has_revision
            and self.initial_data["comments_revision"] != self.get_comments_revision(instance)
        ):
            raise ContentConflict("DDF_COMMENTS_CONFLICT")
        if has_revision or "comments" in validated_data:
            target = target.filter(comments=instance.comments)
        if "comments" in validated_data:
            if validated_data["comments"] == instance.comments:
                del validated_data["comments"]
            else:
                validated_data["comment_types"] = []

        # Match the observed source and invalidate derived data in one write,
        # including on SQLite. Never save unrelated fields from an old snapshot.
        if validated_data and not target.update(**validated_data):
            raise ContentConflict("DDF_COMMENTS_CONFLICT")
        return get_object_or_404(owner_record.select_for_update())

    def create(self, validated_data):
        user = self.context["request"].user
        validated_data["created_by"] = user
        return super().create(validated_data)
