"""Common project lookup, authorization and document scope for Compliance views."""

from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated

from orgs.access_policy import enabled_for_module, has_project_role, require_project_role
from orgs.models import ProjectRoleAssignment

from .models import ComplianceDocument


class ProjectComplianceMixin:
    permission_classes = [IsAuthenticated]
    minimum_role = ProjectRoleAssignment.Role.VIEWER
    project = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.project = get_object_or_404(
            enabled_for_module(ProjectRoleAssignment.Domain.COMPLIANCE),
            slug=kwargs["project_slug"],
        )
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            self.minimum_role,
        )

    def review_context(self):
        return {**self.serializer_context(), "is_review_manager": has_project_role(
            self.request.user, self.project, ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.MANAGER,
        )}

    def serializer_context(self):
        return {"request": self.request, "project": self.project}

    def document(self, document_id, *, include_archived=True):
        queryset = ComplianceDocument.objects.filter(project=self.project)
        if not include_archived:
            queryset = queryset.filter(is_archived=False)
        return get_object_or_404(
            queryset.select_related("project", "panel", "cover_page", "owner", "owner_group"),
            pk=document_id,
        )
