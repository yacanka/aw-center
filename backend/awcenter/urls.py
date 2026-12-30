"""AW Center composition root and canonical first-production API surface."""

from django.contrib import admin
from django.urls import include, path

from compliance.dashboard_export import DashboardExportView, DashboardHtmlExportView, WebDashboardExportView
from compliance.developer import DeveloperResetView
from compliance.follow_views import FollowListView, RevisionCheckView

from attention.api import action_center, action_center_decision, attention_job_changes
from users.session_api import SessionView

from .views import health_live, health_ready, redirect_to_app


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/live/", health_live, name="health-live"),
    path("health/ready/", health_ready, name="health-ready"),
    path("api/developer/compliance-organization-reset/", DeveloperResetView.as_view(), name="developer-compliance-organization-reset"),
    path("api/session/", SessionView.as_view(), name="session"),
    path("api/management-reports/", include("management_reports.urls")),
    path("api/organization/", include("orgs.directory_urls")),
    path("api/projects/", include("projects.urls")),
    path("api/compliance/follows/", FollowListView.as_view(), name="compliance-follows"),
    path("api/compliance/follows/check/", RevisionCheckView.as_view(), name="compliance-follow-check"),
    path("api/compliance/dashboard/export/", DashboardExportView.as_view(), name="compliance-dashboard-export"),
    path("api/compliance/dashboard/html-export/", DashboardHtmlExportView.as_view(), name="compliance-dashboard-html-export"),
    path("api/compliance/dashboard/web-export/", WebDashboardExportView.as_view(), name="compliance-dashboard-web-export"),
    path(
        "api/projects/<slug:project_slug>/organization/",
        include("orgs.urls"),
    ),
    path(
        "api/projects/<slug:project_slug>/compliance-documents/",
        include("compliance.urls"),
    ),
    path("api/attention/", action_center, name="attention"),
    path("api/attention/jobs/changes/", attention_job_changes, name="attention-job-changes"),
    path("api/attention/decisions/", action_center_decision, name="attention-decision"),
    path("api/integrations/", include("integrations.urls")),
    path("api/integrations/doors/", include("integrations.doors.urls")),
    path("api/integrations/teamcenter/", include("integrations.teamcenter.urls")),
    path("api/integrations/docproof/", include("integrations.docproof_urls")),
    path("api/users/", include("users.urls")),
    path("api/jobs/", include("jobs.urls")),
    path("api/workflows/ecr/", include("automations.ecr_urls")),
    path("api/releases/", include("releases.urls")),
    path("api/tools/ddf/", include("ddf.urls")),
    path("api/tools/excel/", include("excel.urls")),
    path("api/tools/compare/", include("comparison.urls")),
    path("api/tools/word/", include("word.urls")),
    path("api/tools/pdf/", include("pdf.urls")),
    path("api/tools/outlook/", include("outlook.urls")),
    path("api/tools/presentations/", include("pptxgallery.urls")),
    path("api/tools/media/", include("media_tools.urls")),
    path("app/", include("awcenter.spa_urls")),
    path("", redirect_to_app),
]
