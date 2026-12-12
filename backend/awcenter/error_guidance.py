"""Safe recovery guidance for machine-readable AW Center errors."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ErrorGuidance:
    """Describe whether and how a failed operation should be retried."""

    retryable: bool
    recovery_hint: str

    def as_payload(self):
        """Return the public API representation."""

        return {"retryable": self.retryable, "recovery_hint": self.recovery_hint}


_EXACT_GUIDANCE = {
    "DOORS_OPEN_MODULE": ErrorGuidance(False, "Check the formal module path, the current DOORS database, and your read permission."),
    "DOORS_DXL_FAILED": ErrorGuidance(False, "Check the DOORS DXL output and client readiness, then submit again."),
    "RECONCILIATION_REQUIRED": ErrorGuidance(False, "Verify the external system before deciding whether to submit a new write."),
    "WORD_ANALYZER_EXECUTION_FAILED": ErrorGuidance(False, "Verify the local analyzer runtime and model health, then retry."),
    "WORD_ANALYZER_EMPTY": ErrorGuidance(False, "Upload a document containing readable paragraphs or table content."),
    "WORD_ANALYZER_UNIT_LIMIT": ErrorGuidance(False, "Split the document into smaller sections and analyze them separately."),
    "COVER_PAGE_COLUMNS_MISSING": ErrorGuidance(False, "Add every required workbook column and upload a corrected file."),
    "COVER_PAGE_ROWS_EMPTY": ErrorGuidance(False, "Provide at least one row with both cover-page number and issue."),
    "COVER_PAGE_ROW_LIMIT": ErrorGuidance(False, "Split the workbook into smaller batches and queue each batch separately."),
    "MEDIA_CONVERSION_FAILED": ErrorGuidance(False, "Verify that the selected output format is compatible with the source media."),
    "OUTLOOK_MESSAGE_INVALID": ErrorGuidance(False, "Export the message again as an Outlook MSG file and start a new job."),
    "OUTLOOK_WORD_ATTACHMENT_MISSING": ErrorGuidance(False, "Attach one DOCX document to the message, then start a new workflow."),
    "OUTLOOK_WORD_ATTACHMENT_AMBIGUOUS": ErrorGuidance(False, "Keep only the DOCX document to analyze in the message, then try again."),
    "OUTLOOK_ATTACHMENT_UNSUPPORTED": ErrorGuidance(False, "Save the attachment as a standard DOCX document and try again."),
    "OUTLOOK_ATTACHMENT_UNSAFE": ErrorGuidance(False, "Open and re-save the attachment as a clean DOCX document before retrying."),
    "OUTLOOK_ATTACHMENT_LIMIT": ErrorGuidance(False, "Remove unnecessary attachments or split them across smaller messages."),
    "DCC_PROJECT_INVALID": ErrorGuidance(False, "Create a new job after an administrator corrects the project registry mapping."),
    "DCC_SNAPSHOT_INVALID": ErrorGuidance(False, "Capture the JIRA task again to create a new immutable source snapshot."),
    "DCC_OUTPUT_INVALID": ErrorGuidance(False, "Ask an administrator to verify the project DOCX template before retrying."),
    "JIRA_SUBTASK_FIELDS_UNAVAILABLE": ErrorGuidance(True, "Check the parent issue and whether you can create subtasks in its project, then load the fields again."),
    "JIRA_SESSION_REQUIRED": ErrorGuidance(False, "Connect your Jira account in Integration Hub, then retry."),
    "JIRA_SESSION_INVALID": ErrorGuidance(False, "Reconnect your Jira account in Integration Hub, then retry."),
    "JIRA_SAVED_TOKEN_INVALID": ErrorGuidance(False, "Update the saved token in Integration Hub, then retry."),
    "JIRA_RECONNECT_REQUIRED": ErrorGuidance(False, "Reconnect JIRA, then use the feature-specific safe resume action."),
    "JIRA_SUBTASK_MARKER_LOOKUP_FAILED": ErrorGuidance(False, "Reconnect JIRA and resume the batch so AW Center can reconcile its markers."),
    "JIRA_SUBTASK_CREATE_REJECTED": ErrorGuidance(False, "Correct the rejected subtask values and start a new reviewed batch."),
    "WORKFLOW_ADVANCE_FAILED": ErrorGuidance(False, "Open the completed source step, verify its artifact, then start a new workflow or share the request ID with support."),
    "WORKFLOW_INITIALIZATION_FAILED": ErrorGuidance(False, "Start the workflow again; if initialization fails repeatedly, share the request ID with support."),
    "TEAMCENTER_WRITE_FORBIDDEN": ErrorGuidance(False, "Ask an administrator to review Teamcenter write access."),
    "AUTHENTICATION_FAILED": ErrorGuidance(
        False, "Verify your credentials and sign in again."
    ),
    "FORBIDDEN": ErrorGuidance(False, "Request the required permission from an administrator."),
    "NOT_FOUND": ErrorGuidance(False, "Refresh the page and verify that the resource still exists."),
    "PARSE_ERROR": ErrorGuidance(False, "Check the input format and submit a valid document."),
    "THROTTLED": ErrorGuidance(True, "Wait briefly before trying again."),
    "VALIDATION_ERROR": ErrorGuidance(False, "Correct the highlighted fields and submit again."),
    "UPLOAD_REQUIRED": ErrorGuidance(False, "Select a file before starting the operation."),
    "UPLOAD_EMPTY": ErrorGuidance(False, "Select a non-empty file and try again."),
    "UPLOAD_TOO_LARGE": ErrorGuidance(False, "Reduce the file size or split it into smaller inputs."),
    "UPLOAD_TYPE_UNSUPPORTED": ErrorGuidance(False, "Choose one of the supported file formats."),
    "UPLOAD_UNSAFE_NAME": ErrorGuidance(False, "Rename the file using a simple safe filename."),
    "COMPDOC_IMPORT_CONFIRMATION_REQUIRED": ErrorGuidance(
        False, "Review the detected mappings before confirming the import."
    ),
    "COMPDOC_IMPORT_COLUMNS_MISSING": ErrorGuidance(
        False, "Add the listed required columns and upload the workbook again."
    ),
    "COMPDOC_IMPORT_PREVIEW_EXPIRED": ErrorGuidance(
        False, "Review a new preview before confirming the import."
    ),
    "COMPDOC_IMPORT_PREVIEW_INVALID": ErrorGuidance(
        False, "Generate a new preview and review it before confirming.",
    ),
    "COMPDOC_IMPORT_PREVIEW_MISMATCH": ErrorGuidance(
        False, "Check the selected source and column mapping, then preview the import again."
    ),
    "VERSION_CONFLICT": ErrorGuidance(
        False, "Reload the resource, review the latest values, and reapply your changes."
    ),
    "COMPDOC_EXPORT_ROW_LIMIT": ErrorGuidance(
        False, "Narrow the register or ask an administrator to raise the bounded export limit."
    ),
    "COMPDOC_DELETE_COUNT_CONFLICT": ErrorGuidance(
        False, "Refresh the document list and review the new total before deleting."
    ),
    "COMPDOC_VERSION_REQUIRED": ErrorGuidance(
        False, "Reload the document before editing so the current version can be verified."
    ),
    "DOCPROOF_UNAVAILABLE": ErrorGuidance(
        True, "Check DocProof availability and retry the revision check."
    ),
    "JIRA_DOCUMENT_TEMPLATE_SCHEMA_UNAVAILABLE": ErrorGuidance(
        False, "Ask an administrator to apply the pending database migrations, then refresh the library."
    ),
    "COMPDOC_DOCPROOF_UNAVAILABLE": ErrorGuidance(
        True, "Check DocProof availability and retry the document check."
    ),
    "COMPDOC_MSG_DRAFT_UNAVAILABLE": ErrorGuidance(
        True, "Use a Windows server session with Outlook desktop available, then retry."
    ),
    "COMPDOC_MSG_DRAFT_RECIPIENT_INVALID": ErrorGuidance(
        False, "Correct the responsible email addresses in the organization panel."
    ),
    "COMPDOC_NOTIFICATION_NOT_APPLICABLE": ErrorGuidance(
        False, "Refresh the document and choose an alert that is currently applicable."
    ),
    "COMPDOC_TRACKING_REQUIRED": ErrorGuidance(
        False, "Save the document tracking preferences before creating a notification."
    ),
    "COMPDOC_POLICY_VERSION_CONFLICT": ErrorGuidance(
        False, "Reload the project policy, review the newer revision, and reapply your changes."
    ),
    "COMPDOC_POLICY_PERMISSION_DENIED": ErrorGuidance(
        False, "Request the CompDoc notification-policy manager permission."
    ),
    "PANEL_IN_USE": ErrorGuidance(
        False, "Reassign or remove the panel from its compliance documents, then try again."
    ),
    "IDEMPOTENCY_CONFLICT": ErrorGuidance(False, "Refresh the job list before submitting new data."),
    "NUMARATOR_TEMPORARY_FAILURE": ErrorGuidance(
        True, "Check Numarator availability, then retry this allocation."
    ),
    "NUMARATOR_NOT_CONFIGURED": ErrorGuidance(
        False, "Ask an administrator to configure Numarator for this project."
    ),
    "INVITATION_EXPIRED": ErrorGuidance(False, "Ask an administrator to create a new invitation."),
    "INVITATION_REVOKED": ErrorGuidance(False, "Ask an administrator for the newest invitation."),
    "INVITATION_USED": ErrorGuidance(False, "Sign in with the account created from this invitation."),
    "INVITATION_SESSION_ACTIVE": ErrorGuidance(False, "Sign out before accepting another invitation."),
    "JIRA_DRAFT_VERSION_CONFLICT": ErrorGuidance(
        False, "Refresh the draft and review the newest version before continuing."
    ),
    "JIRA_DRAFT_STATE_CONFLICT": ErrorGuidance(
        False, "Refresh the draft and review its current approval state."
    ),
    "JIRA_DRAFT_PUBLISH_FAILED": ErrorGuidance(
        True, "Verify the JIRA session and availability, then safely retry publication."
    ),
    "JIRA_DRAFT_PREFLIGHT_BLOCKED": ErrorGuidance(
        False, "Complete the listed JIRA fields, save the draft, and approve the new version."
    ),
    "JIRA_DRAFT_PREFLIGHT_UNAVAILABLE": ErrorGuidance(
        True, "Verify the temporary JIRA session and project access, then retry the check."
    ),
    "DCC_JIRA_UNAVAILABLE": ErrorGuidance(
        True, "Verify the temporary JIRA session and JIRA availability, then retry."
    ),
    "DCC_CAPTURE_FAILED": ErrorGuidance(
        True, "Retry once; use the request reference if JIRA capture still fails."
    ),
    "DCC_PREVIEW_EXPIRED": ErrorGuidance(
        False, "Capture and review the current JIRA source again before queueing the document."
    ),
    "DCC_PREVIEW_NOT_CONFIRMABLE": ErrorGuidance(
        False, "Create a new DCC preview and review its current state."
    ),
    "DCC_READINESS_ACK_REQUIRED": ErrorGuidance(
        False, "Review every readiness warning and enable the acknowledgement before confirming."
    ),
    "DCC_READINESS_ACK_INVALID": ErrorGuidance(
        False, "Refresh the DCC preview and acknowledge only its current warning list."
    ),
    "DCC_TEMPLATE_UNAVAILABLE": ErrorGuidance(
        False, "Ask an administrator to deploy the registered project DOCX template."
    ),
    "PROJECT_CONFIGURATION_UNAVAILABLE": ErrorGuidance(
        False, "Ask an administrator to validate the private project configuration and its access permissions."
    ),
    "DDF_POLICY_UNAVAILABLE": ErrorGuidance(
        False, "Ask an administrator to validate the private DDF assessment policy."
    ),
    "DCC_POLICY_UNAVAILABLE": ErrorGuidance(
        False, "Ask an administrator to validate the private DCC signatory policy and its access permissions."
    ),
    "DCC_RENDER_FAILED": ErrorGuidance(
        False, "Ask an administrator to validate the registered template placeholders."
    ),
    "DCC_COMPDOC_FORBIDDEN": ErrorGuidance(
        False, "Request view access for the selected project's compliance documents."
    ),
    "DCC_COMPDOC_PROJECT_MISMATCH": ErrorGuidance(
        False, "Select compliance documents from the same project as the JIRA task."
    ),
    "DCC_COMPDOC_NOT_FOUND": ErrorGuidance(
        False, "Return to Compliance Documents and select the current records again."
    ),
    "DCC_COMPDOC_LIMIT": ErrorGuidance(
        False, "Reduce the compliance document selection to 50 records."
    ),
    "DCC_COMPDOC_SELECTION_REQUIRED": ErrorGuidance(
        False, "Select at least one recommendation before creating an enriched preview."
    ),
    "DCC_COMPDOC_SELECTION_UNCHANGED": ErrorGuidance(
        False, "Select a recommendation that is not already linked to this preview."
    ),
    "DCC_PREVIEW_SUPERSEDED": ErrorGuidance(
        False, "Open the newer CompDoc-enriched preview from your recent DCC jobs."
    ),
    "DCC_COMPDOC_SNAPSHOT_INVALID": ErrorGuidance(
        False, "Create a new DCC preview from the current compliance document selection."
    ),
    "DCC_COMPDOC_SOURCE_CHANGED": ErrorGuidance(
        False, "Create a current-source preview and review it before confirmation."
    ),
    "DCC_COMPDOC_REFRESH_NOT_REQUIRED": ErrorGuidance(
        False, "Review the trace; its DCC-visible fields do not require regeneration."
    ),
    "DCC_COMPDOC_REFRESH_SOURCE_ACTIVE": ErrorGuidance(
        True, "Wait for the source DCC job to finish, then create the refreshed preview."
    ),
    "DCC_COMPDOC_REFRESH_SOURCE_ARCHIVED": ErrorGuidance(
        False, "Capture the JIRA task again because its private snapshot has expired."
    ),
    "DCC_COMPDOC_REFRESH_SOURCE_INVALID": ErrorGuidance(
        False, "Capture the JIRA task again because retained lineage could not be verified."
    ),
    "TEAMCENTER_NOT_CONFIGURED": ErrorGuidance(False, "Ask an administrator to configure Teamcenter."),
    "TEAMCENTER_AUTH_FAILED": ErrorGuidance(False, "Ask an administrator to verify Teamcenter credentials."),
    "DOORS_UNAVAILABLE": ErrorGuidance(False, "Start or configure the DOORS client, then retry."),
    "DOORS_CONFIG_INVALID": ErrorGuidance(False, "Correct the DOORS client settings and restart AW Center."),
    "DOORS_EXECUTABLE_UNAVAILABLE": ErrorGuidance(False, "Check DOORS_EXECUTABLE and the DOORS_OLE_PROG_ID registration."),
    "DOORS_COM_DEPENDENCY_UNAVAILABLE": ErrorGuidance(
        False, "Reinstall the locked Windows dependencies, including pywin32."
    ),
    "DOORS_PROCESS_INSPECTOR_UNAVAILABLE": ErrorGuidance(
        False, "Reinstall the locked Windows dependencies, including WMI."
    ),
    "DOORS_PROCESS_INSPECTION_FAILED": ErrorGuidance(
        True, "Check WMI access and that the worker runs in the interactive Windows session."
    ),
    "DOORS_CLIENT_NOT_RUNNING": ErrorGuidance(
        False, "Open and sign in to DOORS, or enable DOORS_AUTO_START_CLIENT."
    ),
    "DOORS_PLATFORM_UNSUPPORTED": ErrorGuidance(False, "Run the DOORS-capable worker on Windows."),
    "DOORS_STARTUP_TIMEOUT": ErrorGuidance(True, "Check DOORS login, database, license and desktop dialogs, then submit again."),
    "DOORS_OLE_UNAVAILABLE": ErrorGuidance(True, "Check the DOORS OLE registration and that DOORS and AW Center run in the same Windows session."),
    "DOORS_STARTUP_MEMORY_ERROR": ErrorGuidance(True, "Check the DOORS desktop error, restart DOORS and submit again."),
    "DOORS_MODULE_ALREADY_OPEN": ErrorGuidance(False, "Save and close the target module in DOORS before submitting the write again."),
    "WORD_MODEL_UNAVAILABLE": ErrorGuidance(False, "Ask an administrator to deploy the local AI model."),
    "WORD_ANALYZER_MODEL_UNAVAILABLE": ErrorGuidance(
        False, "Ask an administrator to deploy the analyzer models."
    ),
    "JOB_TIMEOUT": ErrorGuidance(True, "Retry once with a smaller input or a longer worker timeout."),
    "JOB_LEASE_EXPIRED": ErrorGuidance(True, "Retry the job after worker availability is restored."),
    "JOB_EXECUTION_FAILED": ErrorGuidance(True, "Retry once; use the reference if it fails again."),
    "JOB_INPUT_CORRUPT": ErrorGuidance(False, "Upload the original input again and create a new job."),
    "JOB_OUTPUT_TOO_LARGE": ErrorGuidance(False, "Reduce the requested output size and create a new job."),
}

_PREFIX_GUIDANCE = (
    ("COMPDOC_IMPORT_", ErrorGuidance(False, "Review the import audit and correct the workbook.")),
    ("PANEL_IMPORT_", ErrorGuidance(False, "Review the panel workbook and its import preview.")),
    ("UPLOAD_ARCHIVE_", ErrorGuidance(False, "Use a safe, unencrypted archive with fewer entries.")),
    ("UPLOAD_", ErrorGuidance(False, "Review the file requirements and choose another input.")),
    ("INVITATION_", ErrorGuidance(False, "Ask an administrator to review the invitation status.")),
    ("TEAMCENTER_", ErrorGuidance(True, "Check Teamcenter availability, then retry once.")),
    ("DOORS_", ErrorGuidance(True, "Check the DOORS client connection, then retry once.")),
    ("JIRA_", ErrorGuidance(True, "Check the JIRA session and attachment, then retry once.")),
    ("NUMARATOR_", ErrorGuidance(False, "Review the allocation and Numarator configuration.")),
    ("DCC_", ErrorGuidance(False, "Review the JIRA task, project mapping, and DCC fields.")),
    ("JOB_", ErrorGuidance(False, "Open Job Center and review the job details.")),
    ("WORD_", ErrorGuidance(False, "Review the document and local model configuration.")),
    ("COVER_PAGE_", ErrorGuidance(False, "Correct the spreadsheet rows and create a new job.")),
    ("SUBTASK_FIELDS_", ErrorGuidance(False, "Review the JIRA issue type and required fields.")),
)


def guidance_for(error_code, status_code):
    """Resolve safe guidance by exact code, domain prefix, or HTTP status."""

    normalized_code = str(error_code or "ERROR").upper()
    exact = _EXACT_GUIDANCE.get(normalized_code)
    if exact:
        return exact
    for prefix, guidance in _PREFIX_GUIDANCE:
        if normalized_code.startswith(prefix):
            return guidance
    return _status_guidance(status_code)


def _status_guidance(status_code):
    if status_code == 401:
        return _EXACT_GUIDANCE["AUTHENTICATION_FAILED"]
    if status_code == 403:
        return _EXACT_GUIDANCE["FORBIDDEN"]
    if status_code == 404:
        return _EXACT_GUIDANCE["NOT_FOUND"]
    if status_code == 429:
        return _EXACT_GUIDANCE["THROTTLED"]
    if status_code >= 500:
        return ErrorGuidance(True, "Retry once; use the support reference if it fails again.")
    if status_code == 409:
        return ErrorGuidance(False, "Refresh the current state before deciding the next action.")
    return ErrorGuidance(False, "Review the request and use the support reference if needed.")
