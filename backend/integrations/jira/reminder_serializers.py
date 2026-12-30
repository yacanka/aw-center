"""Validated input for a Watcher reminder draft."""

from rest_framework import serializers


class ReminderDraftSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    ccb_no = serializers.IntegerField(min_value=1, max_value=999999)
    due_date = serializers.DateField()
