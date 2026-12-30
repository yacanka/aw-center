"""Project-scoped workbook and DOORS import endpoints and audit history."""

from django.core.cache import cache
from django.db.models import Q
from django.db.models.fields.json import KeyTextTransform
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.file_security import OOXML_WORKBOOK_POLICY, validate_request_upload
from awcenter.pagination import StandardResultsSetPagination
from jobs.models import Job, JobStatus
from orgs.access_policy import has_compliance_permission, require_compliance_permission
from projects.configuration import doors_defaults
from users.dashboard_role import is_dashboard_user

from .dashboard_access import DASHBOARD_DOORS_MODULE_KEY, require_write_integration
from .doors_imports import (
    create_doors_confirmation,
    default_mapping,
    describe_columns,
    execute_doors_plan,
    load_doors_source,
    prepare_doors_plan,
    require_import_path,
    load_mapped_source,
    verify_doors_confirmation,
)
from .imports import (
    ImportPlan,
    import_target_fields,
    create_confirmation,
    execute_plan,
    prepare_plan,
    parse_excel_mapping,
    verify_confirmation,
)
from .import_progress import ImportProgress, progress_key
from .models import DoorsImportMapping, ImportAudit
from .project_scope import ProjectComplianceMixin
from .serializers import ImportAuditSerializer


def _plan_summary(plan: ImportPlan):
    return {
        **plan.counts,
        "total_rows": plan.total_rows,
        "panel_changes": list(plan.panel_changes),
        "status_changes": list(plan.status_changes),
        "unknown_status_rows": list(plan.unknown_status_rows),
        "invalid_documents": list(plan.errors),
        "skipped_summary": list(plan.skipped),
        "warnings": list(plan.warnings),
        "warning_count": len(plan.warnings),
    }


def _completed_import(audit, plan, *, detail, code):
    return Response(
        {
            "detail": detail,
            "code": code,
            "audit_id": audit.pk,
            "status": audit.status,
            **_plan_summary(plan),
        },
        status=status.HTTP_201_CREATED,
    )


class ImportProgressView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, progress_id):
        if not has_compliance_permission(request.user, self.project, "add"):
            require_compliance_permission(request.user, self.project, "integrate")
        progress = cache.get(progress_key(self.project, request.user, progress_id))
        payload = {"progress": progress}
        if request.query_params.get("receipt") == "1" and progress and progress.get("audit_id"):
            # The cache contains a pointer, never the workbook, user data or the signed approval.
            audit = ImportAudit.objects.filter(
                project=self.project, imported_by=request.user, pk=progress["audit_id"],
                completed_at__isnull=False,
            ).first()
            if audit:
                payload["receipt"] = {
                    "audit_id": audit.pk, "status": audit.status, "total_rows": audit.total_rows,
                    "created_count": audit.created_count, "updated_count": audit.updated_count,
                    "unchanged_count": audit.unchanged_count, "skipped_count": audit.skipped_count,
                    "rejected_count": audit.rejected_count, "warning_count": audit.warning_count,
                    "invalid_documents": audit.error_summary, "warnings": audit.warning_summary,
                    "skipped_summary": audit.skipped_summary,
                }
        return Response(payload, headers={"Cache-Control": "private, no-store"})


class TrackedImportView(ProjectComplianceMixin, APIView):
    required_permission = "add"
    confirming = False

    def post(self, request, project_slug):
        request.import_progress = ImportProgress(request, self.project, confirming=self.confirming)
        try:
            response = self.import_documents(request)
        except Exception:
            request.import_progress("failed")
            raise
        request.import_progress("complete", audit_id=response.data.get("audit_id"))
        return response


class ImportPreviewView(TrackedImportView):
    required_feature = "office"

    def import_documents(self, request):
        uploaded_file = validate_request_upload(request, "file", OOXML_WORKBOOK_POLICY)
        column_mapping = parse_excel_mapping(request)
        plan = prepare_plan(uploaded_file, self.project, request, column_mapping=column_mapping)
        token = ""
        if not plan.mapping["missing_columns"]:
            token = create_confirmation(uploaded_file, request.user, self.project, plan, column_mapping)
        return Response({
            **plan.mapping,
            **_plan_summary(plan),
            "confirmation_token": token,
            "database_state_protected": True,
        })


class ImportConfirmView(TrackedImportView):
    required_feature = "office"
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
        return _completed_import(
            audit, plan, detail="Import completed.", code="COMPLIANCE_IMPORT_COMPLETED",
        )


class DoorsImportInputSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    mapping = serializers.DictField(
        child=serializers.CharField(max_length=64),
        allow_empty=False,
    )
    confirmation_token = serializers.CharField(required=False, allow_blank=True)


class DoorsImportSettingsView(ProjectComplianceMixin, APIView):
    """Offer the configured default and the last successfully imported module separately."""
    required_feature = "doors"
    required_permission = "integrate"

    def get(self, request, project_slug):
        saved = DoorsImportMapping.objects.filter(project=self.project).first()
        last_path = saved.module_path if saved else ""
        defaults = doors_defaults(self.project)
        # Dashboard-only sessions can only submit an already mapped module.
        if defaults and is_dashboard_user(request.user) and defaults["default_module_path"] != last_path:
            if defaults.get("module_path_editable") is False:
                if not DoorsImportMapping.objects.filter(
                    project=self.project, module_path=defaults["default_module_path"],
                ).exists():
                    defaults = {"module_path_editable": False}
            else:
                defaults = {}
        if defaults.get("module_path_editable") is False:
            last_path = ""
        return Response(
            {"module_path": last_path, **defaults},
            headers={"Cache-Control": "private, no-store"},
        )


class DoorsImportSourceView(ProjectComplianceMixin, APIView):
    required_feature = "doors"
    required_permission = "integrate"

    def get(self, request, project_slug, job_id):
        job = _doors_import_job(request, self.project, job_id)
        source = load_doors_source(job)
        require_import_path(self.project, source["module_path"])
        mapping = default_mapping(self.project, source)
        return Response(
            {
                "job_id": job.pk,
                "module_path": source["module_path"],
                "row_count": len(source["rows"]),
                "columns": source["columns"],
                "column_summaries": describe_columns(source),
                "default_mapping": mapping,
                "target_fields": import_target_fields(),
            }
        )


def _doors_import_job(request, project, job_id):
    require_write_integration(request.user, project)
    jobs = Job.objects.filter(owner=request.user, kind="doors.run_dxl")
    if is_dashboard_user(request.user):
        mapped_modules = DoorsImportMapping.objects.filter(project=project).values("module_path")
        jobs = jobs.alias(dashboard_module=KeyTextTransform(DASHBOARD_DOORS_MODULE_KEY, "parameters")).filter(
            dashboard_module__in=mapped_modules,
        )
    job = get_object_or_404(jobs, pk=job_id)
    if job.parameters.get("project_slug") != project.slug:
        raise NotFound()
    if job.status != JobStatus.SUCCEEDED:
        raise serializers.ValidationError(
            {"job_id": "The DOORS export job has not completed successfully."},
            code="DOORS_IMPORT_JOB_NOT_READY",
        )
    return job


def _doors_import_input(request, project):
    serializer = DoorsImportInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    values = serializer.validated_data
    job = _doors_import_job(request, project, values["job_id"])
    return load_mapped_source(job, values["mapping"]), values.get("confirmation_token")


class DoorsImportPreviewView(TrackedImportView):
    required_feature = "doors"
    required_permission = "integrate"

    def import_documents(self, request):
        source, _ = _doors_import_input(request, self.project)
        plan = prepare_doors_plan(source, self.project, request)
        return Response({
            **plan.mapping,
            **_plan_summary(plan),
            "job_id": source.job.pk,
            "module_path": source.module_path,
            "confirmation_token": create_doors_confirmation(source, request.user, self.project, plan),
            "database_state_protected": True,
        })


class DoorsImportConfirmView(TrackedImportView):
    required_feature = "doors"
    required_permission = "integrate"

    confirming = True

    def import_documents(self, request):
        source, token = _doors_import_input(request, self.project)
        fingerprint = verify_doors_confirmation(token, source, request.user, self.project)
        audit, plan = execute_doors_plan(source, self.project, request, fingerprint)
        return _completed_import(
            audit, plan, detail="DOORS import completed.", code="COMPLIANCE_DOORS_IMPORT_COMPLETED",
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
