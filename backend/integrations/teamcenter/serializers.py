from rest_framework import serializers

from .search import MAX_OFFSET


class ModelReferenceSerializer(serializers.Serializer):
    """Validate a Teamcenter model reference."""

    uid = serializers.CharField(max_length=128, trim_whitespace=True)
    type = serializers.CharField(max_length=128, default="WorkspaceObject")


class DownloadDatasetSerializer(serializers.Serializer):
    dataset = ModelReferenceSerializer()
    file_uid = serializers.CharField(max_length=128, required=False)


class PageSerializer(serializers.Serializer):
    start = serializers.IntegerField(default=0, min_value=0, max_value=MAX_OFFSET)
    limit = serializers.IntegerField(default=25, min_value=1, max_value=100)


class DocumentIssueSerializer(serializers.Serializer):
    project_slug = serializers.SlugField(required=False)
    document_number = serializers.CharField(max_length=128)
    start = serializers.IntegerField(default=0, min_value=0, max_value=MAX_OFFSET)


class SearchSerializer(PageSerializer):
    text = serializers.CharField(max_length=512)


class RelatedObjectsSerializer(PageSerializer):
    object = ModelReferenceSerializer()
    relation = serializers.ChoiceField(choices=(
        "revision_list", "items_tag", "IMAN_specification", "IMAN_reference",
        "IMAN_Rendering", "contents", "ref_list", "release_status_list",
    ))


class ItemSerializer(serializers.Serializer):
    item_id = serializers.CharField(max_length=128)
    revision = serializers.CharField(max_length=128, allow_blank=True, default="")
    count = serializers.IntegerField(default=1, min_value=1, max_value=50)

    def validate(self, attrs):
        if attrs["revision"] and attrs["count"] != 1:
            raise serializers.ValidationError("Specify a revision or a revision count.")
        return attrs


class WhereUsedSerializer(serializers.Serializer):
    objects = ModelReferenceSerializer(many=True, min_length=1, max_length=25)
    levels = serializers.IntegerField(default=1, min_value=1, max_value=5)
    precise = serializers.BooleanField(default=False)
    rule_uid = serializers.CharField(max_length=128, required=False)


class ExecuteSavedQuerySerializer(serializers.Serializer):
    """Validate a saved-query execution request."""

    query_uid = serializers.CharField(max_length=128, trim_whitespace=True)
    entries = serializers.ListField(
        child=serializers.CharField(max_length=256), min_length=1, max_length=25
    )
    values = serializers.ListField(
        child=serializers.CharField(max_length=1000, allow_blank=True), min_length=1, max_length=25
    )
    maximum = serializers.IntegerField(default=100, min_value=1, max_value=1000)

    def validate(self, attributes):
        """Require one value for every query entry."""
        if len(attributes["entries"]) != len(attributes["values"]):
            raise serializers.ValidationError("Provide exactly one value for each Teamcenter query entry.")
        return attributes


class LoadObjectsSerializer(serializers.Serializer):
    """Validate a bounded object load request."""

    uids = serializers.ListField(
        child=serializers.CharField(max_length=128, trim_whitespace=True),
        min_length=1,
        max_length=250,
    )


class GetPropertiesSerializer(serializers.Serializer):
    """Validate a Teamcenter property read request."""

    objects = ModelReferenceSerializer(many=True)
    properties = serializers.ListField(
        child=serializers.CharField(max_length=128, trim_whitespace=True),
        min_length=1,
        max_length=100,
    )

    def validate_objects(self, objects):
        """Limit the number of objects in one property read."""
        if not 1 <= len(objects) <= 250:
            raise serializers.ValidationError("Between 1 and 250 objects are required.")
        return objects


class CompareObjectsSerializer(GetPropertiesSerializer):
    def validate_objects(self, objects):
        if len(objects) != 2 or objects[0]["uid"] == objects[1]["uid"]:
            raise serializers.ValidationError("Choose two different objects.")
        return objects


class PropertyUpdateSerializer(serializers.Serializer):
    """Validate one Teamcenter object property update."""

    object = ModelReferenceSerializer()
    properties = serializers.DictField(
        child=serializers.ListField(
            child=serializers.CharField(max_length=4000, allow_blank=True),
            min_length=1,
            max_length=100,
        ),
        allow_empty=False,
    )

    def validate_properties(self, properties):
        """Limit property names and update batch width."""
        if len(properties) > 50:
            raise serializers.ValidationError("At most 50 properties are supported per object.")
        if any(not name.strip() or len(name) > 128 for name in properties):
            raise serializers.ValidationError("Property names must have 1 to 128 characters.")
        return properties


class SetPropertiesSerializer(serializers.Serializer):
    """Validate a bounded Teamcenter property update batch."""

    updates = PropertyUpdateSerializer(many=True, allow_empty=False)

    def validate_updates(self, updates):
        """Limit mutation batch size."""
        if len(updates) > 50:
            raise serializers.ValidationError("At most 50 objects can be updated at once.")
        if len({update["object"]["uid"] for update in updates}) != len(updates):
            raise serializers.ValidationError("Combine updates to the same UID in one object.")
        return updates
