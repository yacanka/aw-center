from django.urls import path

from .follow_views import FollowView
from .document_cover import DocumentCoverView
from .quality_views import QualityView
from .mail_draft import DocumentMailDraftView
from .doors_export_views import DoorsExportApplyView, DoorsExportAvailabilityView, DoorsExportPreviewView
from .api import (
    DocumentCollectionView,
    DocumentDetailView,
    DocumentFieldsView,
    DocumentHistoryView,
    ExportView,
    ReferenceOptionCollectionView,
    StatusCollectionView,
    StatusDetailView,
)
from .numbering_views import (
    CoverPageAllocationCollectionView,
    CoverPageAllocationDetailView,
    CoverPageAllocationResumeView,
    NumberingOptionsView,
)
from .dashboard_views import (
    CertificationTargetsView,
    DashboardExecutableView,
    DashboardRiskPageView,
    DashboardPresentationView,
    DashboardTcCertificateView,
    DashboardView,
)
from .lifecycle_views import ActivityView, TransitionView
from .import_views import (
    DoorsImportConfirmView,
    DoorsImportPreviewView,
    DoorsImportSourceView,
    DoorsImportSettingsView,
    ImportAuditCollectionView,
    ImportAuditDetailView,
    ImportConfirmView,
    ImportPreviewView,
    ImportProgressView,
)


urlpatterns = [
    path("certification-targets/", CertificationTargetsView.as_view(), name="compliance-certification-targets"),
    path("statuses/", StatusCollectionView.as_view(), name="compliance-status-list"),
    path("statuses/<uuid:status_id>/", StatusDetailView.as_view(), name="compliance-status-detail"),
    path("", DocumentCollectionView.as_view(), name="compliance-document-list"),
    path("fields/", DocumentFieldsView.as_view(), name="compliance-document-fields"),
    path("options/", ReferenceOptionCollectionView.as_view(), name="compliance-document-options"),
    path("quality/check/", QualityView.as_view(), name="compliance-quality-check"),
    path("quality/export/", QualityView.as_view(export=True), name="compliance-quality-export"),
    path("dashboard/", DashboardView.as_view(), name="compliance-dashboard"),
    path("dashboard/presentation/", DashboardPresentationView.as_view(), name="compliance-dashboard-presentation"),
    path("dashboard/risks/", DashboardRiskPageView.as_view(), name="compliance-dashboard-risks"),
    path("dashboard/executable/", DashboardExecutableView.as_view(), name="compliance-dashboard-executable"),
    path("dashboard/tc-certificate/", DashboardTcCertificateView.as_view(), name="compliance-dashboard-tc-certificate"),
    path("numbering-options/", NumberingOptionsView.as_view(), name="compliance-numbering-options"),
    path(
        "number-allocations/",
        CoverPageAllocationCollectionView.as_view(),
        name="compliance-cover-page-allocation-list",
    ),
    path(
        "number-allocations/<uuid:allocation_id>/",
        CoverPageAllocationDetailView.as_view(),
        name="compliance-cover-page-allocation-detail",
    ),
    path(
        "number-allocations/<uuid:allocation_id>/resume/",
        CoverPageAllocationResumeView.as_view(),
        name="compliance-cover-page-allocation-resume",
    ),
    path("export/", ExportView.as_view(), name="compliance-export"),
    path("exports/doors/availability/", DoorsExportAvailabilityView.as_view(), name="compliance-doors-export-availability"),
    path("exports/doors/preview/", DoorsExportPreviewView.as_view(), name="compliance-doors-export-preview"),
    path("exports/doors/apply/", DoorsExportApplyView.as_view(), name="compliance-doors-export-apply"),
    path("imports/doors/settings/", DoorsImportSettingsView.as_view(), name="compliance-doors-import-settings"),
    path("imports/preview/", ImportPreviewView.as_view(), name="compliance-import-preview"),
    path("imports/confirm/", ImportConfirmView.as_view(), name="compliance-import-confirm"),
    path("imports/progress/<uuid:progress_id>/", ImportProgressView.as_view(), name="compliance-import-progress"),
    path(
        "imports/doors/sources/<uuid:job_id>/",
        DoorsImportSourceView.as_view(),
        name="compliance-doors-import-source",
    ),
    path(
        "imports/doors/preview/",
        DoorsImportPreviewView.as_view(),
        name="compliance-doors-import-preview",
    ),
    path(
        "imports/doors/confirm/",
        DoorsImportConfirmView.as_view(),
        name="compliance-doors-import-confirm",
    ),
    path("import-audits/", ImportAuditCollectionView.as_view(), name="compliance-import-audits"),
    path("import-audits/<uuid:audit_id>/", ImportAuditDetailView.as_view(), name="compliance-import-audit"),
    path("<uuid:document_id>/", DocumentDetailView.as_view(), name="compliance-document-detail"),
    path("<uuid:document_id>/history/", DocumentHistoryView.as_view(), name="compliance-document-history"),
    path("<uuid:document_id>/activity/", ActivityView.as_view(), name="compliance-document-activity"),
    path("<uuid:document_id>/transitions/", TransitionView.as_view(), name="compliance-document-transition"),
    path("<uuid:document_id>/follow/", FollowView.as_view(), name="compliance-document-follow"),
    path("<uuid:document_id>/cover-page/", DocumentCoverView.as_view(), name="compliance-document-cover"),
    path("<uuid:document_id>/mail-draft/", DocumentMailDraftView.as_view(), name="compliance-document-mail-draft"),
]
