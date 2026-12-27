"""Common project lookup, authorization and document scope for Compliance views."""

from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated

from orgs.access_policy import enabled_for_module, require_project_role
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

    def serializer_context(self):
        return {"request": self.request, "project": self.project}

    def document(self, document_id):
        queryset = ComplianceDocument.objects.filter(project=self.project)
        return get_object_or_404(
            queryset.select_related("project", "panel", "cover_page"),
            pk=document_id,
        )
