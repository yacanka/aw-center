"""Project-scoped numbering provider options and resumable cover allocations."""

from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.pagination import StandardResultsSetPagination
from orgs.access_policy import has_project_role, require_project_role
from orgs.models import ProjectRoleAssignment
from jobs.serializers import JobSerializer

from .project_scope import ProjectComplianceMixin
from .models import CoverPageNumberAllocation
from .numbering import (
    CoverPageAllocationRequestSerializer,
    allocation_payload,
    create_allocation,
    resume_allocation,
)
from .numbering_formats import create_numbering_format_job


class NumberingOptionsView(ProjectComplianceMixin, APIView):
    def post(self, request, project_slug):
        require_project_role(
            request.user, self.project, ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        operation_id = serializers.UUIDField().run_validation(request.data.get("client_operation_id"))
        format_code = serializers.CharField(max_length=100).run_validation(request.data.get("format_code"))
        job = create_numbering_format_job(
            project=self.project, actor=request.user, format_code=format_code,
            operation_id=operation_id, request_id=getattr(request, "request_id", ""),
        )
        return Response(JobSerializer(job).data, status=status.HTTP_202_ACCEPTED)

    def get(self, request, project_slug):
        from integrations.connections.service import connection_status
        from integrations.numarator.client import is_configured, project_format_codes

        configured = (
            is_configured(self.project.slug)
            and has_project_role(
                request.user, self.project, ProjectRoleAssignment.Domain.COMPLIANCE,
                ProjectRoleAssignment.Role.EDITOR,
            )
        )
        available = configured and connection_status(request.user, "numarator")["state"] == "connected"
        return Response(
            {
                "provider": "numarator",
                "configured": configured,
                "available": available,
                "supports": ["create_document", "assign_existing_document"],
                "formats": project_format_codes(self.project.slug) if available else [],
            }
        )


class CoverPageAllocationCollectionView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def get(self, request, project_slug):
        unfinished = _visible_allocations(self.project, request.user).exclude(
            status=CoverPageNumberAllocation.Status.COMPLETED,
        )
        if "document_id" in request.query_params:
            document_id = serializers.UUIDField().run_validation(request.query_params["document_id"])
            allocation = unfinished.filter(document_id=document_id).first()
            return Response({"allocation": allocation_payload(allocation, request) if allocation else None})
        if "status" in request.query_params:
            selected = serializers.ChoiceField(choices=CoverPageNumberAllocation.Status.values).run_validation(
                request.query_params["status"]
            )
            unfinished = unfinished.filter(status=selected)
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(unfinished.order_by("-updated_at", "id"), request)
        return paginator.get_paginated_response([{
            "id": str(item.pk), "version": item.version, "status": item.status,
            "document_name": item.document_snapshot.get("document_name", ""),
            "company": item.document_snapshot.get("company", ""),
            "number": item.remote_number, "updated_at": item.updated_at,
            "job_status": item.current_job.status if item.current_job_id else None,
        } for item in page])

    def post(self, request, project_slug):
        serializer = CoverPageAllocationRequestSerializer(
            data=request.data,
            context=self.serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        allocation = create_allocation(
            project=self.project,
            actor=request.user,
            request_id=getattr(request, "request_id", ""),
            **serializer.validated_data,
        )
        allocation = _allocation_queryset().get(pk=allocation.pk)
        response_status = (
            status.HTTP_200_OK
            if allocation.status == CoverPageNumberAllocation.Status.COMPLETED
            else status.HTTP_202_ACCEPTED
        )
        return Response(
            allocation_payload(allocation, request),
            status=response_status,
        )


class CoverPageAllocationDetailView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, allocation_id):
        allocation = self._allocation(request, allocation_id)
        return Response(allocation_payload(allocation, request))

    def _allocation(self, request, allocation_id):
        return get_object_or_404(
            _visible_allocations(self.project, request.user), pk=allocation_id
        )


class CoverPageAllocationResumeView(CoverPageAllocationDetailView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def post(self, request, project_slug, allocation_id):
        allocation = self._allocation(request, allocation_id)
        expected_version = serializers.IntegerField(min_value=1).run_validation(
            request.data.get("version")
        )
        allocation = resume_allocation(
            allocation=allocation,
            actor=request.user,
            expected_version=expected_version,
            request_id=getattr(request, "request_id", ""),
        )
        allocation = _allocation_queryset().get(pk=allocation.pk)
        return Response(allocation_payload(allocation, request), status=status.HTTP_202_ACCEPTED)


def _allocation_queryset():
    return CoverPageNumberAllocation.objects.select_related(
        "project", "actor", "current_job", "document", "document__cover_page", "document__panel"
    )


def _visible_allocations(project, actor):
    queryset = _allocation_queryset().filter(project=project)
    if not has_project_role(
        actor, project, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.MANAGER,
    ):
        queryset = queryset.filter(actor=actor)
    return queryset
