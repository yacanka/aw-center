from django.urls import path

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
    DashboardTcCertificateView,
    DashboardView,
)
from .lifecycle_views import (
    ActivityView,
    ArchiveView,
    DocProofRefreshView,
    NotificationPolicyView,
    RestoreView,
    ReviewCollectionView,
    ReviewDecisionView,
    TrackingView,
    TransitionView,
    WorkView,
)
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
    path("dashboard/", DashboardView.as_view(), name="compliance-dashboard"),
    path("dashboard/risks/", DashboardRiskPageView.as_view(), name="compliance-dashboard-risks"),
    path("dashboard/executable/", DashboardExecutableView.as_view(), name="compliance-dashboard-executable"),
    path("dashboard/tc-certificate/", DashboardTcCertificateView.as_view(), name="compliance-dashboard-tc-certificate"),
    path("notification-policy/", NotificationPolicyView.as_view(), name="compliance-notification-policy"),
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
    path("<uuid:document_id>/work/", WorkView.as_view(), name="compliance-document-work"),
    path("<uuid:document_id>/archive/", ArchiveView.as_view(), name="compliance-document-archive"),
    path("<uuid:document_id>/restore/", RestoreView.as_view(), name="compliance-document-restore"),
    path("<uuid:document_id>/tracking/", TrackingView.as_view(), name="compliance-document-tracking"),
    path(
        "<uuid:document_id>/tracking/docproof/",
        DocProofRefreshView.as_view(),
        name="compliance-document-docproof-refresh",
    ),
    path("<uuid:document_id>/reviews/", ReviewCollectionView.as_view(), name="compliance-document-reviews"),
    path("<uuid:document_id>/reviews/<uuid:review_id>/decision/", ReviewDecisionView.as_view(), name="compliance-review-decision"),
]
