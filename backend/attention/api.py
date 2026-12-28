"""Authenticated HTTP contract for the permission-aware Action Center."""

from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.job_links import visible_owned_jobs
from jobs.models import Job

from .decisions import record_attention_decision
from .job_attention import job_changes
from .service import available_items, build_action_center


class AttentionDecisionSerializer(serializers.Serializer):
    """Validate bounded attention item decisions."""

    # Match the exact authorized identifier produced by the source in the view.
    item_id = serializers.CharField(max_length=100, trim_whitespace=False)
    action = serializers.ChoiceField(choices=("snooze", "dismiss"))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def action_center(request):
    """Return the current user's bounded cross-workflow attention queue."""

    return Response(build_action_center(request.user, include_codes=request.query_params.get("include_codes") == "true"))


class JobChangeQuery(serializers.Serializer):
    after = serializers.IntegerField(min_value=0, max_value=2**53 - 1, required=False)
    elapsed_ms = serializers.IntegerField(min_value=0, max_value=2**53 - 1, required=False)
    since = serializers.DateTimeField(required=False)

    def validate(self, attrs):
        if "elapsed_ms" in attrs and len(attrs) > 1:
            raise serializers.ValidationError("Use an initial position or a continuation cursor.")
        return attrs


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def attention_job_changes(request):
    """Return a bounded set of owner-visible failure transitions, never private job inputs."""
    query = JobChangeQuery(data=request.query_params)
    query.is_valid(raise_exception=True)
    owned = visible_owned_jobs(request.user, Job.objects)
    result = job_changes(request.user, owned, **query.validated_data)
    return Response({"account": request.user.pk, **result}, headers={"Cache-Control": "private, no-store"})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def action_center_decision(request):
    """Snooze or dismiss one currently authorized attention item."""

    serializer = AttentionDecisionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    item_id = serializer.validated_data["item_id"]
    if item_id not in {item["id"] for item in available_items(request.user, requested_id=item_id)}:
        raise serializers.ValidationError(
            {"item_id": "This attention item is unavailable."},
            code="ATTENTION_ITEM_UNAVAILABLE",
        )
    record_attention_decision(request.user, item_id, serializer.validated_data["action"])
    return Response(status=status.HTTP_204_NO_CONTENT)
