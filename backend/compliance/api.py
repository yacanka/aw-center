"""Project-scoped HTTP API for canonical compliance documents."""

import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.conf import settings
from django.core.cache import cache
from django.db.models import Case, Exists, F, Min, OuterRef, Q, Subquery, When
from django.db.models.functions import Coalesce
from django.db.models.fields.json import KeyTextTransform
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from requests.exceptions import RequestException

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.file_security import OOXML_WORKBOOK_POLICY, validate_request_upload
from awcenter.api_errors import error_response
from awcenter.pagination import StandardResultsSetPagination
from awcenter.private_configuration import private_path_allowed
from awcenter.spreadsheet_security import FORMULA_PREFIXES
from jobs.models import Job, JobStatus
from orgs.access_policy import has_project_role, require_project_role
from orgs.models import PanelAtaChapter, Project, ProjectRoleAssignment
from projects.configuration import load_tc_certificate_configuration
from projects.registry import PROJECT_DEFINITIONS
from projects.tc_certificates import read_tc_certificate
from users.dashboard_role import is_dashboard_user

from .status_catalog import create_status, delete_status, status_options, status_payload
from .compdoc_import import REQUIRED_IMPORT_FIELDS
from .dashboard import UNISSUED_BUCKETS, build_dashboard, build_dashboard_risk_page, filter_dashboard_slice
from .dashboard_analytics import QUALITY_KEYS, parse_risk_page_query
from .risk import LEVEL_KEYS
from .executable_download import download_executable
from .dashboard_access import DASHBOARD_DOORS_MODULE_KEY
from .doors_imports import (
    create_doors_confirmation,
    default_mapping,
    describe_columns,
    execute_doors_plan,
    load_doors_source,
    prepare_doors_plan,
    validate_mapping,
    verify_doors_confirmation,
)
from .imports import (
    IMPORT_FIELDS,
    create_confirmation,
    execute_plan,
    prepare_plan,
    parse_excel_mapping,
    verify_confirmation,
)
from .import_progress import ImportProgress, progress_key
from .models import (
    ComplianceDocument,
    CoverPageNumberAllocation,
    DocumentAtaChapter,
    DocumentPanel,
    ImportAudit,
    DoorsImportMapping,
    NotificationPolicy,
    ReviewTask,
    TrackingProfile,
    WorkflowEvent,
)
from .panel_assignments import document_panel_data, with_document_panels
from .numbering import (
    CoverPageAllocationRequestSerializer,
    allocation_payload,
    create_allocation,
    resume_allocation,
)
from .numbering_formats import create_numbering_format_job
from jobs.serializers import JobSerializer
from .serializers import (
    ComplianceDocumentSerializer,
    ImportAuditSerializer,
    ReviewTaskSerializer,
    TrackingProfileSerializer,
    tracking_responsible_options,
)
from .services import (
    replace_notification_policy,
    decide_review,
    request_review,
    refresh_docproof_tracking,
    set_archive_state,
    transition_document,
    update_document,
    update_tracking_profile,
    update_work,
)


TEXT_FILTER_FIELDS = frozenset(
    {
        "document_name",
        "cover_page_no",
        "cover_page_issue",
        "document_no",
        "document_issue",
        "responsible",
        "moc",
        "cat",
        "mom_no",
    }
)
SELECT_FILTER_FIELDS = frozenset({"panel", "panel_name", "ata", "status"})
DATE_FILTER_FIELDS = frozenset(
    {"target_date", "revised_target_date", "release_date", "next_action_due_date", "created_at", "updated_at"}
)
FILTER_FIELD_LOOKUPS = {
    "cover_page_no": "cover_page__number",
    "cover_page_issue": "cover_page__issue",
    "ata": "panel__ata",
    "panel_name": "panel__name",
}
DATE_FILTER_FIELD_LOOKUPS = {
    "created_at": "created_at__date",
    "updated_at": "updated_at__date",
}
ORDERING_FIELDS = {
    **{field: FILTER_FIELD_LOOKUPS.get(field, field) for field in TEXT_FILTER_FIELDS},
    **{field: FILTER_FIELD_LOOKUPS.get(field, field) for field in SELECT_FILTER_FIELDS | DATE_FILTER_FIELDS},
    "ata": "panel__ata",
    "is_archived": "is_archived",
}
DATE_FILTER_SUFFIXES = {"": "", "__not": "", "__gt": "__gt", "__gte": "__gte", "__lt": "__lt", "__lte": "__lte"}


class ProjectComplianceMixin:
    permission_classes = [IsAuthenticated]
    minimum_role = ProjectRoleAssignment.Role.VIEWER
    project = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.project = get_object_or_404(
            Project,
            slug=kwargs["project_slug"],
            enabled=True,
        )
        definition = PROJECT_DEFINITIONS.get(self.project.slug)
        if definition is None or "compliance" not in definition.capabilities:
            raise Http404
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


class StatusCollectionView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        return Response(status_options(self.project))

    def post(self, request, project_slug):
        require_project_role(request.user, self.project, ProjectRoleAssignment.Domain.COMPLIANCE,
                             ProjectRoleAssignment.Role.MANAGER)
        item = create_status(self.project, request.data.get("label"))
        return Response(status_payload(item), status=status.HTTP_201_CREATED)


class StatusDetailView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.MANAGER

    def delete(self, request, project_slug, status_id):
        delete_status(self.project, status_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentCollectionView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        queryset = with_document_panels(ComplianceDocument.objects.filter(project=self.project).select_related(
            "project", "panel", "cover_page", "owner", "owner_group"
        ))
        archived = request.query_params.get("archived")
        if archived not in (None, "", "false", "true", "all"):
            raise serializers.ValidationError(
                {"archived": "Use false, true, or all."}
            )
        if archived == "true":
            queryset = queryset.filter(is_archived=True)
        elif archived != "all":
            queryset = queryset.filter(is_archived=False)
        missing_cover_page = request.query_params.get("missing_cover_page")
        if missing_cover_page not in (None, "", "true", "false"):
            raise serializers.ValidationError(
                {"missing_cover_page": "Use true or false."}
            )
        if missing_cover_page == "true":
            queryset = queryset.filter(cover_page__number="")
        elif missing_cover_page == "false":
            queryset = queryset.exclude(cover_page__number="")
        search = request.query_params.get("search", "").strip()[:200]
        if search:
            queryset = queryset.filter(
                Q(document_name__icontains=search)
                | Q(cover_page__number__icontains=search)
                | Q(document_no__icontains=search)
            )
        queryset = _apply_document_filters(queryset, request.query_params)
        queryset = _apply_dashboard_slice(queryset, request.query_params)
        queryset = _apply_document_ordering(queryset, request.query_params.get("ordering"))
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(queryset, request)
        serializer = ComplianceDocumentSerializer(
            page,
            many=True,
            context=self.serializer_context(),
        )
        return paginator.get_paginated_response(serializer.data)

    def post(self, request, project_slug):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        serializer = ComplianceDocumentSerializer(
            data=request.data,
            context=self.serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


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


class DocumentDetailView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        return Response(
            ComplianceDocumentSerializer(
                self.document(document_id),
                context=self.serializer_context(),
            ).data
        )

    def put(self, request, project_slug, document_id):
        return self._update(request, document_id, partial=False)

    def patch(self, request, project_slug, document_id):
        return self._update(request, document_id, partial=True)

    def _update(self, request, document_id, partial):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        expected_version = _expected_version(request.data)
        instance = self.document(document_id, include_archived=False)
        serializer = ComplianceDocumentSerializer(
            instance,
            data=request.data,
            partial=partial,
            context=self.serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        updated = update_document(
            project=self.project,
            document_id=document_id,
            expected_version=expected_version,
            serializer=serializer,
            user=request.user,
        )
        return Response(
            ComplianceDocumentSerializer(updated, context=self.serializer_context()).data
        )


class DocumentHistoryView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        queryset = document.history.select_related("history_user").order_by(
            "-history_date",
            "-history_id",
        )
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(queryset, request)
        results = [
            {
                "history_id": row.history_id,
                "version": row.version,
                "history_date": row.history_date,
                "history_type": row.get_history_type_display(),
                "history_user": str(row.history_user or ""),
                "history_change_reason": row.history_change_reason or "",
            }
            for row in page
        ]
        return paginator.get_paginated_response(results)


class DocumentFieldsView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        options = status_options(self.project)
        excluded = {"project", "history", "version", "document_name_key", "document_no_key", "panel_snapshot"}
        fields = [
            {
                "key": field.name,
                "label": str(field.verbose_name).replace("_", " ").title(),
                "required": field.name == "document_name",
                "read_only": not field.editable,
                **_field_capabilities(field.name, options),
            }
            for field in ComplianceDocument._meta.fields
            if field.name not in excluded
        ]
        fields.insert(1, {"key": "ata", "label": "ATA", "required": False, "read_only": False, **_field_capabilities("ata", options)})
        return Response(
            {"schema_version": 5, "project": self.project.slug, "fields": fields}
        )


class ReferenceOptionCollectionView(ProjectComplianceMixin, APIView):
    """Expose project-scoped selectors without requiring organization access."""

    def get(self, request, project_slug):
        kind = serializers.ChoiceField(choices=("panel", "ata", "user", "group")).run_validation(
            request.query_params.get("kind")
        )
        if kind in {"user", "group"}:
            require_project_role(
                request.user,
                self.project,
                ProjectRoleAssignment.Domain.COMPLIANCE,
                ProjectRoleAssignment.Role.EDITOR,
            )
        queryset = self._queryset(kind)
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(queryset, request)
        return paginator.get_paginated_response(
            [self._option(kind, subject) for subject in page]
        )

    def _queryset(self, kind):
        valid_roles = ProjectRoleAssignment.VALID_ROLES[
            ProjectRoleAssignment.Domain.COMPLIANCE
        ]
        if kind == "panel":
            return self.project.panels.prefetch_related("ata_chapters").order_by("name", "id")
        if kind == "ata":
            return PanelAtaChapter.objects.filter(project=self.project).order_by().values_list("ata", flat=True).union(
                DocumentAtaChapter.objects.filter(document__project=self.project).order_by().values_list("ata", flat=True),
            ).order_by("ata")
        if kind == "group":
            return Group.objects.filter(
                project_role_assignments__project=self.project,
                project_role_assignments__domain=ProjectRoleAssignment.Domain.COMPLIANCE,
                project_role_assignments__role__in=valid_roles,
            ).order_by("name", "id")
        return (
            get_user_model()
            .objects.filter(is_active=True)
            .filter(
                Q(is_superuser=True)
                | Q(
                    project_role_assignments__project=self.project,
                    project_role_assignments__domain=ProjectRoleAssignment.Domain.COMPLIANCE,
                    project_role_assignments__role__in=valid_roles,
                )
                | Q(
                    groups__project_role_assignments__project=self.project,
                    groups__project_role_assignments__domain=ProjectRoleAssignment.Domain.COMPLIANCE,
                    groups__project_role_assignments__role__in=valid_roles,
                )
            )
            .distinct()
            .order_by("username", "id")
        )

    @staticmethod
    def _option(kind, subject):
        if kind == "panel":
            return {
                "id": subject.pk,
                "label": f"{subject.ata or 'ATA not specified'} · {subject.name}",
                "name": subject.name,
                "ata": subject.ata,
                "ata_chapters": [
                    {"id": chapter.pk, "ata": chapter.ata, "discipline": chapter.discipline}
                    for chapter in subject.ata_chapters.all()
                ],
            }
        if kind == "ata":
            return {"label": subject, "value": subject}
        if kind == "user":
            name = subject.get_full_name().strip()
            return {
                "id": subject.pk,
                "label": f"{name} ({subject.username})" if name else subject.username,
                "username": subject.username,
            }
        return {"id": subject.pk, "label": subject.name, "name": subject.name}


class DashboardView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        return Response(build_dashboard(self.project))


class DashboardRiskPageView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        try:
            query = parse_risk_page_query(request.query_params)
        except ValueError as error:
            return error_response(str(error), "INVALID_RISK_PAGE_QUERY")
        return Response(build_dashboard_risk_page(self.project, query))


class DashboardExecutableView(ProjectComplianceMixin, APIView):
    def post(self, request, project_slug):
        return download_executable(request)


class DashboardTcCertificateView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        path = load_tc_certificate_configuration().get(self.project.slug)
        contents = read_tc_certificate(path, path_allowed=private_path_allowed)
        if contents is None:
            return error_response(
                "TC sertifikası şu anda kullanılamıyor.", "TC_CERTIFICATE_UNAVAILABLE", response_status=404,
            )
        return HttpResponse(contents, content_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{self.project.slug}-tc-certificate.pdf"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })


class TransitionInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    status = serializers.CharField(max_length=128)
    effective_date = serializers.DateField()
    next_action_due_date = serializers.DateField(required=False, allow_null=True)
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
            next_action_due_date=values.get("next_action_due_date"),
            reason=values["reason"],
            user=request.user,
        )
        return Response(
            {"document_id": document.pk, "version": document.version, "event_id": event.pk}
        )


class WorkInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    owner = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True),
        allow_null=True,
        required=False,
    )
    owner_group = serializers.PrimaryKeyRelatedField(
        queryset=Group.objects.all(), allow_null=True, required=False
    )
    next_action_due_date = serializers.DateField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class WorkView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        return Response(_work_payload(document))

    def put(self, request, project_slug, document_id):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        serializer = WorkInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        updated = update_work(
            project=self.project,
            document_id=document_id,
            expected_version=values.pop("version"),
            values={
                key: values[key]
                for key in ("owner", "owner_group", "next_action_due_date")
                if key in values
            },
            reason=values.pop("reason"),
            user=request.user,
        )
        return Response(_work_payload(updated))


class ArchiveInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class ArchiveView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.MANAGER
    archived = True

    def post(self, request, project_slug, document_id):
        serializer = ArchiveInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        document = set_archive_state(
            project=self.project,
            document_id=document_id,
            expected_version=values["version"],
            archived=self.archived,
            reason=values["reason"],
            user=request.user,
        )
        return Response(
            {"id": document.pk, "is_archived": document.is_archived, "version": document.version}
        )


class RestoreView(ArchiveView):
    archived = False


class ActivityView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        from .activity import paginated_activity

        return paginated_activity(document, request)


class ReviewRequestInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    kind = serializers.ChoiceField(choices=ReviewTask.Kind.choices)
    assignee = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True)
    )
    due_date = serializers.DateField(required=False, allow_null=True)
    request_note = serializers.CharField(min_length=3, max_length=500)


class ReviewCollectionView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(
            document.review_tasks.select_related("document", "document__project"),
            request,
        )
        return paginator.get_paginated_response(
            ReviewTaskSerializer(
                page,
                many=True,
                context=self.review_context(),
            ).data
        )

    def post(self, request, project_slug, document_id):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        serializer = ReviewRequestInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        task = request_review(
            project=self.project,
            document_id=document_id,
            expected_version=values["version"],
            kind=values["kind"],
            assignee=values["assignee"],
            due_date=values.get("due_date"),
            request_note=values["request_note"],
            user=request.user,
        )
        return Response(
            ReviewTaskSerializer(task, context=self.review_context()).data,
            status=status.HTTP_201_CREATED,
        )


class ReviewDecisionInputSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=(
            ReviewTask.Status.APPROVED,
            ReviewTask.Status.CHANGES_REQUESTED,
            ReviewTask.Status.CANCELLED,
        )
    )
    decision_note = serializers.CharField(min_length=3, max_length=500)


class ReviewDecisionView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.VIEWER

    def post(self, request, project_slug, document_id, review_id):
        serializer = ReviewDecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = decide_review(
            project=self.project,
            document_id=document_id,
            review_id=review_id,
            decision=serializer.validated_data["status"],
            note=serializer.validated_data["decision_note"],
            user=request.user,
        )
        return Response(ReviewTaskSerializer(task, context=self.review_context()).data)


class TrackingView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        document = self.document(document_id)
        profile = TrackingProfile.objects.filter(document=document).first()
        if profile is None:
            return Response(_empty_tracking_payload(document))
        return Response(TrackingProfileSerializer(profile).data)

    def put(self, request, project_slug, document_id):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.EDITOR,
        )
        profile = update_tracking_profile(
            project=self.project,
            document_id=document_id,
            expected_version=_expected_version(request.data, minimum=0),
            payload=request.data,
            user=request.user,
        )
        return Response(TrackingProfileSerializer(profile).data)


class DocProofRefreshInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=0)


class DocProofRefreshView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def post(self, request, project_slug, document_id):
        from integrations.connections.service import ConnectionsError

        serializer = DocProofRefreshInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            profile = refresh_docproof_tracking(
                project=self.project,
                document_id=document_id,
                expected_version=serializer.validated_data["version"],
                user=request.user,
            )
        except ConnectionsError as error:
            return error_response(error.detail, error.code, response_status=error.status)
        except RequestException:
            return error_response(
                "DocProof could not be reached.",
                code="DOCPROOF_UNAVAILABLE",
                response_status=503,
            )
        return Response(TrackingProfileSerializer(profile).data)

class NotificationPolicyInputSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=0)
    event_rules = serializers.DictField()
    change_note = serializers.CharField(min_length=3, max_length=255)

    def validate_event_rules(self, value):
        from .notifications import SUPPORTED_EVENTS

        unknown = set(value) - SUPPORTED_EVENTS
        if unknown:
            raise serializers.ValidationError("Rules contain unsupported events.")
        normalized = {}
        for event_type, rule in value.items():
            if not isinstance(rule, dict) or set(rule) - {"enabled"}:
                raise serializers.ValidationError(
                    "Each event rule may contain only an enabled boolean."
                )
            enabled = rule.get("enabled", True)
            if not isinstance(enabled, bool):
                raise serializers.ValidationError("Event enabled values must be booleans.")
            normalized[event_type] = {"enabled": enabled}
        return normalized


class NotificationPolicyView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        policy = NotificationPolicy.objects.filter(
            project=self.project,
            is_active=True,
        ).first()
        return Response(
            _notification_policy_payload(
                policy,
                can_manage=has_project_role(
                    request.user,
                    self.project,
                    ProjectRoleAssignment.Domain.COMPLIANCE,
                    ProjectRoleAssignment.Role.MANAGER,
                ),
            )
        )

    def put(self, request, project_slug):
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.COMPLIANCE,
            ProjectRoleAssignment.Role.MANAGER,
        )
        serializer = NotificationPolicyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        policy = replace_notification_policy(
            project=self.project, actor=request.user, **serializer.validated_data,
        )
        return Response(_notification_policy_payload(policy, can_manage=True))


class ImportProgressView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def get(self, request, project_slug, progress_id):
        progress = cache.get(progress_key(self.project, request.user, progress_id))
        return Response({"progress": progress}, headers={"Cache-Control": "private, no-store"})


class TrackedImportView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR
    confirming = False

    def post(self, request, project_slug):
        request.import_progress = ImportProgress(request, self.project, confirming=self.confirming)
        try:
            response = self.import_documents(request)
        except Exception:
            request.import_progress("failed")
            raise
        request.import_progress("complete")
        return response


class ImportPreviewView(TrackedImportView):
    def import_documents(self, request):
        uploaded_file = validate_request_upload(request, "file", OOXML_WORKBOOK_POLICY)
        column_mapping = parse_excel_mapping(request)
        plan = prepare_plan(uploaded_file, self.project, request, column_mapping=column_mapping)
        return Response(
            {
                **plan.mapping,
                **plan.counts,
                "total_rows": plan.total_rows,
                "panel_changes": list(plan.panel_changes),
                "status_changes": list(plan.status_changes),
                "unknown_status_rows": list(plan.unknown_status_rows),
                "invalid_documents": list(plan.errors),
                "warnings": list(plan.warnings),
                "warning_count": len(plan.warnings),
                "confirmation_token": create_confirmation(
                    uploaded_file,
                    request.user,
                    self.project,
                    plan,
                    column_mapping,
                ) if not plan.mapping["missing_columns"] else "",
                "database_state_protected": True,
            }
        )


class ImportConfirmView(TrackedImportView):
    confirming = True

    def import_documents(self, request):
        uploaded_file = validate_request_upload(request, "file", OOXML_WORKBOOK_POLICY)
        column_mapping = parse_excel_mapping(request)
        fingerprint = verify_confirmation(
            request.data.get("confirmation_token"),
            uploaded_file,
            request.user,
            self.project,
            column_mapping,
        )
        audit, plan = execute_plan(
            uploaded_file, self.project, request, fingerprint, column_mapping
        )
        return Response(
            {
                "detail": "Import completed.",
                "code": "COMPLIANCE_IMPORT_COMPLETED",
                "audit_id": audit.pk,
                "status": audit.status,
                **plan.counts,
                "total_rows": plan.total_rows,
                "panel_changes": list(plan.panel_changes),
                "status_changes": list(plan.status_changes),
                "unknown_status_rows": list(plan.unknown_status_rows),
                "invalid_documents": list(plan.errors),
                "warnings": list(plan.warnings),
                "warning_count": len(plan.warnings),
            },
            status=status.HTTP_201_CREATED,
        )


class DoorsImportInputSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    mapping = serializers.DictField(
        child=serializers.CharField(max_length=64),
        allow_empty=False,
    )
    confirmation_token = serializers.CharField(required=False, allow_blank=True)


class DoorsImportSettingsView(ProjectComplianceMixin, APIView):
    """Restore the module used in the latest successful import for this project."""

    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def get(self, request, project_slug):
        saved = DoorsImportMapping.objects.filter(project=self.project).first()
        return Response({"module_path": saved.module_path if saved else ""})


class DoorsImportSourceView(ProjectComplianceMixin, APIView):
    minimum_role = ProjectRoleAssignment.Role.EDITOR

    def get(self, request, project_slug, job_id):
        job = _doors_import_job(request, self.project, job_id)
        source = load_doors_source(job)
        mapping = default_mapping(self.project, source)
        return Response(
            {
                "job_id": job.pk,
                "module_path": source["module_path"],
                "row_count": len(source["rows"]),
                "columns": source["columns"],
                "column_summaries": describe_columns(source),
                "default_mapping": mapping,
                "target_fields": [
                    {
                        "key": field,
                        "label": field.replace("_", " ").title(),
                        "required": field in REQUIRED_IMPORT_FIELDS,
                    }
                    for field in sorted(IMPORT_FIELDS)
                ],
            }
        )


class DoorsImportPreviewView(TrackedImportView):
    def import_documents(self, request):
        serializer = DoorsImportInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        job = _doors_import_job(request, self.project, values["job_id"])
        source = load_doors_source(job)
        mapping = validate_mapping(values["mapping"], source["columns"])
        plan = prepare_doors_plan(job, self.project, request, mapping)
        return Response(
            {
                **plan.mapping,
                **plan.counts,
                "total_rows": plan.total_rows,
                "panel_changes": list(plan.panel_changes),
                "status_changes": list(plan.status_changes),
                "unknown_status_rows": list(plan.unknown_status_rows),
                "job_id": job.pk,
                "module_path": source["module_path"],
                "invalid_documents": list(plan.errors),
                "warnings": list(plan.warnings),
                "warning_count": len(plan.warnings),
                "confirmation_token": create_doors_confirmation(
                    job,
                    mapping,
                    request.user,
                    self.project,
                    plan,
                ),
                "database_state_protected": True,
            }
        )


class DoorsImportConfirmView(TrackedImportView):
    confirming = True

    def import_documents(self, request):
        serializer = DoorsImportInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        job = _doors_import_job(request, self.project, values["job_id"])
        source = load_doors_source(job)
        mapping = validate_mapping(values["mapping"], source["columns"])
        fingerprint = verify_doors_confirmation(
            values.get("confirmation_token"),
            job,
            mapping,
            request.user,
            self.project,
        )
        audit, plan = execute_doors_plan(
            job,
            mapping,
            self.project,
            request,
            fingerprint,
        )
        return Response(
            {
                "detail": "DOORS import completed.",
                "code": "COMPLIANCE_DOORS_IMPORT_COMPLETED",
                "audit_id": audit.pk,
                "status": audit.status,
                **plan.counts,
                "total_rows": plan.total_rows,
                "panel_changes": list(plan.panel_changes),
                "status_changes": list(plan.status_changes),
                "unknown_status_rows": list(plan.unknown_status_rows),
                "invalid_documents": list(plan.errors),
                "warnings": list(plan.warnings),
                "warning_count": len(plan.warnings),
            },
            status=status.HTTP_201_CREATED,
        )


class ImportAuditCollectionView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        queryset = ImportAudit.objects.filter(project=self.project).select_related(
            "imported_by"
        )
        search = request.query_params.get("search", "").strip()[:200]
        if search:
            queryset = queryset.filter(
                Q(source_filename__icontains=search)
                | Q(imported_by__username__icontains=search)
            )
        audit_status = request.query_params.get("status", "").strip()
        if audit_status:
            allowed_statuses = {choice for choice, _label in ImportAudit.Status.choices}
            if audit_status not in allowed_statuses:
                raise serializers.ValidationError(
                    {"status": "Select a supported import-audit status."}
                )
            queryset = queryset.filter(status=audit_status)
        queryset = queryset.order_by("-started_at")
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(queryset, request)
        return paginator.get_paginated_response(ImportAuditSerializer(page, many=True).data)


class ImportAuditDetailView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, audit_id):
        audit = get_object_or_404(ImportAudit, project=self.project, pk=audit_id)
        return Response(ImportAuditSerializer(audit).data)


class ExportView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        from datetime import date
        from openpyxl import Workbook

        queryset = ComplianceDocument.objects.filter(
            project=self.project,
            is_archived=False,
        )
        export_limit = max(1, int(settings.AWCENTER_MAX_COMPDOC_EXPORT_ROWS))
        if queryset.order_by().values("pk")[: export_limit + 1].count() > export_limit:
            return error_response(
                "The compliance-document export exceeds the configured row limit.",
                "COMPDOC_EXPORT_ROW_LIMIT",
                response_status=413,
            )
        latest_effective_date = WorkflowEvent.objects.filter(
            document_id=OuterRef("pk"),
        ).order_by("-sequence").values("effective_date")[:1]
        documents = with_document_panels(queryset.select_related("panel", "cover_page").annotate(
            current_effective_date=Subquery(latest_effective_date)
        ))
        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{self.project.slug}-compliance-documents.xlsx"'
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Compliance Documents"
        for index, document in enumerate(documents):
            record = _export_document_row(document)
            if index == 0:
                sheet.append(list(record))
            for column, (field, value) in enumerate(record.items(), 1):
                if isinstance(value, str) and len(value) > 32767:
                    return error_response(
                        f"The {field} field of document {document.pk} exceeds the Excel cell limit.",
                        "COMPDOC_EXPORT_CELL_LIMIT", response_status=422,
                    )
                cell = sheet.cell(index + 2, column, value)
                if isinstance(cell.value, str):
                    # Explicit OOXML text also preserves literal Excel error strings.
                    cell.data_type = "s"
                    if cell.value.lstrip()[:1] in FORMULA_PREFIXES:
                        cell.quotePrefix = True
                elif isinstance(cell.value, date):
                    cell.number_format = "DD.MM.YYYY"
        workbook.save(response)
        return response


def _export_list(items):
    if any(any(char in value for char in ";,\n") or value.startswith("[") for value in items or ()):
        return json.dumps(items, ensure_ascii=False)
    return "; ".join(items or ())


def _export_document_row(document):
    state = document_panel_data(document)
    assignments = state["panel_assignments"]
    chapters = {code for item in assignments for code in item["ata_chapters"]}
    chapters.update(state["unassigned_ata_chapters"])
    exported_state = {
        **state,
        "panel_assignments": [
            {"name": item["name"], "ata_chapters": item["ata_chapters"]} for item in assignments
        ],
    }
    return {
        "id": str(document.pk),
        "record_version": document.version,
        "document_name": document.document_name,
        "panel": "\n".join(item["name"] for item in assignments),
        "ata": "\n".join(sorted(chapters)),
        "panel_assignments": json.dumps(exported_state, ensure_ascii=False, separators=(",", ":")),
        "signature_panel": _export_list(document.signature_panel),
        "cover_page_no": document.cover_page.number,
        "cover_page_issue": document.cover_page.issue,
        "document_no": document.document_no,
        "document_issue": document.document_issue,
        "responsible": document.responsible,
        "cat": document.cat,
        "moc": document.moc,
        "mom_no": document.mom_no,
        "requirements": _export_list(document.requirements),
        "status": document.status,
        "effective_date": document.current_effective_date,
        "target_date": document.target_date,
        "revised_target_date": document.revised_target_date,
        "release_date": document.release_date,
        "notes": document.notes,
    }


def _expected_version(payload, *, minimum=1):
    try:
        value = int(payload.get("version"))
    except (TypeError, ValueError) as error:
        raise serializers.ValidationError(
            {"version": f"A current version of at least {minimum} is required."}
        ) from error
    if value < minimum:
        raise serializers.ValidationError(
            {"version": f"A current version of at least {minimum} is required."}
        )
    return value


def _apply_document_filters(queryset, query_params):
    for field in TEXT_FILTER_FIELDS:
        value = str(query_params.get(field, "")).strip()
        if value:
            queryset = queryset.filter(
                **{f"{FILTER_FIELD_LOOKUPS.get(field, field)}__icontains": value[:200]}
            )
    for field in SELECT_FILTER_FIELDS:
        values = [str(value).strip() for value in query_params.getlist(field) if str(value).strip()]
        if values:
            validator = (
                serializers.IntegerField(min_value=1)
                if field == "panel"
                else serializers.CharField(max_length=255 if field == "panel_name" else 128)
            )
            validated = [validator.run_validation(value) for value in values[:100]]
            if field == "ata":
                links = DocumentAtaChapter.objects.filter(document_id=OuterRef("pk"))
                queryset = queryset.filter(
                    Q(Exists(links.filter(ata__in=validated)))
                    | Q(panel_snapshot={}, panel__ata__in=validated),
                )
            elif field in {"panel", "panel_name"}:
                links = DocumentPanel.objects.filter(document_id=OuterRef("pk"))
                lookup = "panel_id__in" if field == "panel" else "panel__name__in"
                queryset = queryset.filter(
                    Q(Exists(links.filter(**{lookup: validated})))
                    | Q(panel_snapshot={}, **{lookup: validated}),
                )
            else:
                queryset = queryset.filter(**{f"{FILTER_FIELD_LOOKUPS.get(field, field)}__in": validated})
    archived_filter = query_params.get("is_archived")
    if archived_filter is not None:
        queryset = queryset.filter(is_archived=_parse_query_boolean(archived_filter, "is_archived"))
    date_field = serializers.DateField()
    for field in DATE_FILTER_FIELDS:
        for suffix, lookup_suffix in DATE_FILTER_SUFFIXES.items():
            key = f"{field}{suffix}"
            raw_value = query_params.get(key)
            if raw_value in (None, ""):
                continue
            value = date_field.run_validation(raw_value)
            lookup = f"{DATE_FILTER_FIELD_LOOKUPS.get(field, field)}{lookup_suffix}"
            if suffix == "__not":
                queryset = queryset.exclude(**{lookup: value})
            else:
                queryset = queryset.filter(**{lookup: value})
    return queryset


def _apply_dashboard_slice(queryset, query_params):
    """Read a dashboard delivery or exact CAT slice and its optional panel scope.

    Delivery accepts issued:<status> or an unissued bucket. An empty CAT selects
    the unspecified category. The panel scope is a group name or a panel ID.
    """
    delivery = query_params.get("dashboard_delivery")
    cat = query_params.get("dashboard_cat")
    risk = query_params.get("dashboard_risk")
    quality = query_params.get("dashboard_quality")
    if risk is not None:
        serializers.ChoiceField(choices=LEVEL_KEYS).run_validation(risk)
    if quality is not None:
        serializers.ChoiceField(choices=QUALITY_KEYS).run_validation(quality)
    if delivery is None and cat is None and risk is None and quality is None:
        return queryset
    if delivery is not None:
        issued_status = delivery.removeprefix("issued:")
        if delivery not in UNISSUED_BUCKETS and not (
            delivery.startswith("issued:") and 0 < len(issued_status) <= 128
        ):
            raise serializers.ValidationError({"dashboard_delivery": "Invalid delivery bucket."})
        serializers.CharField(max_length=135, trim_whitespace=False).run_validation(delivery)
    if cat is not None:
        cat = serializers.CharField(
            max_length=12, allow_blank=True, trim_whitespace=False,
        ).run_validation(cat)
    panel = query_params.get("dashboard_panel")
    if panel is not None:
        panel = serializers.CharField(max_length=255, trim_whitespace=False).run_validation(panel)
    panel_id = query_params.get("dashboard_panel_id")
    if panel_id is not None and panel_id != "unassigned":
        panel_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(panel_id)
    ata = query_params.get("dashboard_ata")
    if ata is not None:
        if panel_id in (None, "unassigned"):
            raise serializers.ValidationError({"dashboard_ata": "Select a panel for this ATA chapter."})
        ata = serializers.CharField(max_length=128, trim_whitespace=False).run_validation(ata)
    return filter_dashboard_slice(
        queryset, delivery=delivery, cat=cat, panel=panel, panel_id=panel_id, ata=ata, risk=risk, quality=quality,
    )


def _apply_document_ordering(queryset, raw_ordering):
    if not raw_ordering:
        return queryset
    descending = str(raw_ordering).startswith("-")
    field = str(raw_ordering)[1:] if descending else str(raw_ordering)
    lookup = ORDERING_FIELDS.get(field)
    if lookup is None:
        raise serializers.ValidationError({"ordering": "Select a supported ordering field."})
    if field in {"ata", "panel_name"}:
        membership = "ata_links__ata" if field == "ata" else "panel_links__panel__name"
        queryset = queryset.alias(membership_order=Coalesce(
            Min(membership), Case(When(panel_snapshot={}, then=F(lookup))),
        ))
        lookup = "membership_order"
    prefix = "-" if descending else ""
    return queryset.order_by(f"{prefix}{lookup}", "id")


def _parse_query_boolean(value, field):
    normalized = str(value).strip().casefold()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise serializers.ValidationError({field: "Use true or false."})


def _doors_import_job(request, project, job_id):
    jobs = Job.objects.filter(owner=request.user, kind="doors.run_dxl")
    if is_dashboard_user(request.user):
        mapped_modules = DoorsImportMapping.objects.filter(project=project).values("module_path")
        jobs = jobs.alias(dashboard_module=KeyTextTransform(DASHBOARD_DOORS_MODULE_KEY, "parameters")).filter(
            dashboard_module__in=mapped_modules,
        )
    job = get_object_or_404(jobs, pk=job_id)
    if job.status != JobStatus.SUCCEEDED:
        raise serializers.ValidationError(
            {"job_id": "The DOORS export job has not completed successfully."},
            code="DOORS_IMPORT_JOB_NOT_READY",
        )
    return job


def _field_capabilities(field, statuses=()):
    public_field = "cover_page_no" if field == "cover_page" else field
    if public_field in DATE_FILTER_FIELDS:
        filter_kind = "date"
    elif public_field in SELECT_FILTER_FIELDS:
        filter_kind = "select"
    elif public_field == "is_archived":
        filter_kind = "boolean"
    elif public_field in TEXT_FILTER_FIELDS:
        filter_kind = "text"
    else:
        filter_kind = "none"
    choices = []
    option_source = {"panel": "panels", "ata": "atas"}.get(field)
    if field == "status":
        choices = [{"value": item["value"], "label": item["label"]} for item in statuses]
    return {
        "filter_kind": filter_kind,
        "sortable": public_field in ORDERING_FIELDS,
        "choices": choices,
        "option_source": option_source,
    }


def _empty_tracking_payload(document):
    return {
        "responsible_mode": TrackingProfile.ResponsibleMode.AUTOMATIC,
        "responsible_person_ids": [],
        "responsible_options": tracking_responsible_options(document),
        "notification_enabled": False,
        "notification_events": [],
        "docproof_issue": "",
        "docproof_status": "never_checked",
        "docproof_checked_at": None,
        "notification_checked_at": None,
        "version": 0,
        "updated_at": None,
    }


def _work_payload(document):
    return {
        "owner": document.owner_id,
        "owner_username": getattr(document.owner, "username", ""),
        "owner_group": document.owner_group_id,
        "owner_group_name": getattr(document.owner_group, "name", ""),
        "next_action_due_date": document.next_action_due_date,
        "version": document.version,
    }


def _notification_policy_payload(policy, *, can_manage=False):
    if policy is None:
        return {
            "version": 0,
            "event_rules": {},
            "change_note": "",
            "updated_at": None,
            "allowed_actions": {"manage": can_manage},
        }
    return {
        "version": policy.version,
        "event_rules": policy.event_rules,
        "change_note": policy.change_note,
        "updated_by": policy.updated_by_username,
        "updated_at": policy.created_at,
        "allowed_actions": {"manage": can_manage},
    }
