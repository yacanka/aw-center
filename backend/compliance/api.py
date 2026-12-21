"""Project-scoped compliance document CRUD, reference options and workbook export."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.conf import settings
from django.db.models import OuterRef, Q, Subquery
from django.http import HttpResponse
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.api_errors import error_response
from awcenter.pagination import StandardResultsSetPagination
from orgs.access_policy import require_project_role
from orgs.models import PanelAtaChapter, ProjectRoleAssignment

from .status_catalog import create_status, delete_status, status_options, status_payload
from .export_workbook import ExportCellLimitError, create_compliance_workbook
from .project_scope import ProjectComplianceMixin
from .models import ComplianceDocument, DocumentAtaChapter, WorkflowEvent
from .panel_assignments import with_document_panels
from .serializers import ComplianceDocumentSerializer, parse_expected_version
from .services import update_document
from .document_filters import document_list_queryset, field_capabilities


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
        queryset = document_list_queryset(self.project, request.query_params)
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
        expected_version = parse_expected_version(request.data)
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
                **field_capabilities(field.name, options),
            }
            for field in ComplianceDocument._meta.fields
            if field.name not in excluded
        ]
        fields.insert(1, {"key": "ata", "label": "ATA", "required": False, "read_only": False, **field_capabilities("ata", options)})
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


class ExportView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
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
        try:
            workbook = create_compliance_workbook(documents, self.project)
        except ExportCellLimitError as error:
            return error_response(str(error), "COMPDOC_EXPORT_CELL_LIMIT", response_status=422)
        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{self.project.slug}-compliance-documents.xlsx"'
        )
        workbook.save(response)
        return response
