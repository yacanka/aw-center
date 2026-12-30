"""Project-scoped dashboard, risks and downloads."""

from django.db import transaction
from django.db.models import F, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from awcenter.api_errors import error_response
from orgs.access_policy import has_project_role
from orgs.models import ResponsibleAssignment
from projects.tc_certificates import read_project_certificate
from users.dashboard_role import is_dashboard_user

from .certification_targets import (
    CertificationTargetsSerializer, certification_targets, update_certification_targets,
)
from .dashboard import _dashboard_records, build_dashboard, build_dashboard_risk_page
from .models import ComplianceDocument, DocumentStatus
from .presentation import presentation_snapshot
from .dashboard_analytics import parse_risk_page_query
from .executable_download import download_executable
from .project_scope import ProjectComplianceMixin


class CertificationTargetsView(ProjectComplianceMixin, APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not request.user.is_active or not request.user.is_superuser or is_dashboard_user(request.user):
            raise PermissionDenied()

    def get(self, request, project_slug):
        return Response(certification_targets(self.project))

    def put(self, request, project_slug):
        serializer = CertificationTargetsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(update_certification_targets(self.project, request.user, **serializer.validated_data))


class DashboardView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug):
        return Response(build_dashboard(self.project))


class DashboardPresentationView(ProjectComplianceMixin, APIView):
    required_feature = "office"

    @transaction.atomic
    def get(self, request, project_slug):
        project = self.project
        now = timezone.now()
        assignments = None
        if has_project_role(request.user, project, "organization", "viewer"):
            assignments = ResponsibleAssignment.objects.filter(
                Q(panel=None) | Q(panel__project=project),
                Q(ata_chapter=None) | Q(ata_chapter__project=project, ata_chapter__panel_id=F("panel_id")),
                project=project, responsibility_role="CVE",
            ).values_list("panel__name", "ata_chapter__ata", "person__name")
        snapshot = presentation_snapshot(
            project.slug, _dashboard_records(ComplianceDocument.objects.filter(project=project)),
            list(DocumentStatus.objects.filter(project=project).values("value", "label")),
            timezone.localdate(now), now, certification_targets(project), assignments,
        )
        return Response(snapshot, headers={"Cache-Control": "private, no-store"})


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
        contents = read_project_certificate(self.project)
        if contents is None:
            return error_response(
                "TC sertifikası şu anda kullanılamıyor.", "TC_CERTIFICATE_UNAVAILABLE", response_status=404,
            )
        return HttpResponse(contents, content_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{self.project.slug}-tc-certificate.pdf"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })
