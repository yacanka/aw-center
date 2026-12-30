"""Personal document follows for users with Action Center access."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.pagination import StandardResultsSetPagination
from orgs.access_policy import authorized_compliance_project_ids
from projects.configuration import issue_check_providers
from users.dashboard_role import is_dashboard_user

from .follows import active_follows
from .models import ComplianceDocument, DocumentFollow, RevisionCheck
from .project_scope import ProjectComplianceMixin
from .revisions import check_revision


class FollowView(ProjectComplianceMixin, APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if is_dashboard_user(request.user):
            raise PermissionDenied("Personal follows require Action Center access.")

    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        following = DocumentFollow.objects.filter(user=request.user, document=document).exists()
        return Response({"following": following})

    @transaction.atomic
    def put(self, request, project_slug, document_id):
        document = get_object_or_404(
            ComplianceDocument.objects.select_for_update(),
            pk=document_id, project=self.project,
        )
        DocumentFollow.objects.get_or_create(user=request.user, document=document)
        return Response({"following": True})

    def delete(self, request, project_slug, document_id):
        document = self.document(document_id)
        DocumentFollow.objects.filter(user=request.user, document=document).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FollowListView(APIView):
    def get(self, request):
        paginator = StandardResultsSetPagination()
        follows = active_follows(request.user).prefetch_related("document__project__module_links").order_by("pk")
        page = paginator.paginate_queryset(follows, request)
        allowed = set(authorized_compliance_project_ids(request.user, "integrate"))
        return paginator.get_paginated_response([
            {
                "id": follow.pk, "document_id": follow.document_id, "project": follow.document.project.slug,
                "can_integrate": follow.document.project_id in allowed,
                "issue_check_providers": (
                    issue_check_providers(follow.document.project) if follow.document.project_id in allowed else []
                ),
                "document_no": (follow.document.document_no or "").strip(),
                "cover_page_no": follow.document.cover_page.number.strip(),
            }
            for follow in page
        ])


class RevisionCheckInput(serializers.Serializer):
    follow_id = serializers.UUIDField()
    target = serializers.ChoiceField(choices=RevisionCheck.Target.choices)
    provider = serializers.ChoiceField(choices=RevisionCheck.Provider.choices)
    number = serializers.CharField(max_length=64)
    manual = serializers.BooleanField(default=False)


class RevisionCheckView(APIView):
    def post(self, request):
        serializer = RevisionCheckInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = check_revision(user=request.user, **serializer.validated_data)
        return Response(result, headers={"Cache-Control": "no-store"})
