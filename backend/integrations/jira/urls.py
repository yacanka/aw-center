from django.urls import path

from .issue_draft_views import (
    issue_draft_approve,
    issue_draft_create,
    issue_draft_detail,
    issue_draft_preflight,
    issue_draft_publish,
)
from .job_views import confirm_dcc_document_job, preview_dcc_document_job
from .reminder_views import reminder_draft
from .subtask_views import (
    create_subtask_job,
    inspect_subtask_fields,
    inspect_subtask_workbook,
    resume_subtask_job,
)
from .record_views import JiraTrackedIssueCollectionView, JiraTrackedIssueDetailView
from .watcher_views import import_watcher_issue, watcher_status, watcher_status_batch
from .watcher_assessment import assess_watcher_pdf
from .watcher_preferences import watcher_preferences

from . import meeting_views, template_views
from .views import JiraSessionView, project_options
from .user_content_views import saved_lists

urlpatterns = [
    path("projects/", project_options),
    path("meeting-minutes/jobs/", meeting_views.read_minutes),
    path("meeting-minutes/<uuid:draft_id>/actions/", meeting_views.meeting_actions),
    path("document-templates/", template_views.document_templates),
    path("document-templates/inspect/", template_views.inspect_document_template),
    path("document-templates/<uuid:template_id>/", template_views.document_template),
    path("document-templates/<uuid:template_id>/source/", template_views.document_template_source),
    path("document-generation/resolve/", template_views.resolve_document_issue),
    path("document-generation/jobs/", template_views.document_generation_job),
    path("subtasks/saved-lists/", saved_lists, name="jira-saved-lists"),
    path("session/", JiraSessionView.as_view(), name="jira-session"),
    path("watcher/preferences/", watcher_preferences, name="dcc-watcher-preferences"),
    path("records/import/", import_watcher_issue, name="dcc-watcher-import"),
    path("records/status/", watcher_status_batch, name="dcc-watcher-status-batch"),
    path("records/<uuid:record_id>/status/", watcher_status, name="dcc-watcher-status"),
    path("assessments/", assess_watcher_pdf, name="dcc-watcher-assessment"),
    path("records/", JiraTrackedIssueCollectionView.as_view(), name="dcc-records"),
    path(
        "records/<uuid:record_id>/",
        JiraTrackedIssueDetailView.as_view(),
        name="dcc-record-detail",
    ),
    path(
        "records/<uuid:record_id>/reminder-draft/",
        reminder_draft,
        name="dcc-record-reminder-draft",
    ),
    path("subtasks/fields/", inspect_subtask_fields, name="dcc-subtask-fields"),
    path(
        "subtasks/workbook/",
        inspect_subtask_workbook,
        name="dcc-subtask-workbook",
    ),
    path("subtasks/jobs/", create_subtask_job, name="dcc-subtask-jobs"),
    path(
        "subtasks/jobs/<uuid:job_id>/resume/",
        resume_subtask_job,
        name="dcc-subtask-job-resume",
    ),
    path(
        "jobs/create-document/preview/",
        preview_dcc_document_job,
        name="preview_dcc_document_job",
    ),
    path(
        "jobs/create-document/<uuid:job_id>/confirm/",
        confirm_dcc_document_job,
        name="confirm_dcc_document_job",
    ),
    path("issue-drafts/", issue_draft_create, name="issue_draft_create"),
    path("issue-drafts/<uuid:draft_id>/", issue_draft_detail, name="issue_draft_detail"),
    path(
        "issue-drafts/<uuid:draft_id>/approve/",
        issue_draft_approve,
        name="issue_draft_approve",
    ),
    path(
        "issue-drafts/<uuid:draft_id>/preflight/",
        issue_draft_preflight,
        name="issue_draft_preflight",
    ),
    path(
        "issue-drafts/<uuid:draft_id>/publish/",
        issue_draft_publish,
        name="issue_draft_publish",
    ),
]
