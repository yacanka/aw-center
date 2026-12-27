"""Document lifecycle transitions and activity."""

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from orgs.models import ProjectRoleAssignment

from .project_scope import ProjectComplianceMixin
from .services import transition_document


class TransitionInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    status = serializers.CharField(max_length=128)
    effective_date = serializers.DateField()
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
            reason=values["reason"],
            user=request.user,
        )
        return Response(
            {"document_id": document.pk, "version": document.version, "event_id": event.pk}
        )


class ActivityView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        from .activity import paginated_activity

        return paginated_activity(document, request)
