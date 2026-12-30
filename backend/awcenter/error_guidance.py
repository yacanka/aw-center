"""Safe recovery guidance for machine-readable AW Center errors."""

from dataclasses import dataclass

CSRF_DETAIL = "AW Center could not verify this form against your current session."


@dataclass(frozen=True, slots=True)
class ErrorGuidance:
    """Describe whether and how a failed operation should be retried."""

    retryable: bool
    recovery_hint: str

    def as_payload(self):
        """Return the public API representation."""

        return {"retryable": self.retryable, "recovery_hint": self.recovery_hint}


_REVIEW_CHANGES = ErrorGuidance(
    False, "Keep a copy of your edits. Reload the latest version, compare the changes and save only the edits that still apply."
)
_CHECK_EXTERNAL_WRITE = ErrorGuidance(
    False, "Check the target system for the change first. Do not submit it again until you know whether it was applied."
)
_FILE_FORMAT = ErrorGuidance(
    False, "Export the original file in a supported format and upload the new copy. Changing the filename extension alone will not convert it."
)
_NEW_INVITATION = "Open the most recent link from your administrator. If that link also fails, ask for a new invitation."

_EXACT_GUIDANCE = {
    "DATABASE_OPERATION_FAILED": ErrorGuidance(False, "Keep your edits. Ask an administrator to check the database, then reload the record to see which changes were saved."),
    "DATA_CONFLICT": _REVIEW_CHANGES,
    "RECORD_IN_USE": ErrorGuidance(False, "Review the records linked to this item. Reassign them before deleting it, or keep the item for its history."),
    "SERVER_STORAGE_FULL": ErrorGuidance(False, "Ask an administrator to free space on the server. Check for an existing result before starting the operation again."),
    "SERVER_MEMORY_LIMIT": ErrorGuidance(False, "Try fewer items or a smaller file. If a single item still fails, ask an administrator to check server memory."),
    "SERVER_ACCESS_DENIED": ErrorGuidance(False, "Ask an administrator to check the server account's access to the files and services used by this action."),
    "SERVER_FILE_MISSING": ErrorGuidance(False, "Ask an administrator to check the required files and templates. For a download, check whether the result has expired."),
    "TOO_MANY_FILES": ErrorGuidance(False, "Select fewer files and send them in separate batches."),
    "TOO_MANY_FIELDS": ErrorGuidance(False, "Reduce the number of selected entries and submit each group separately."),
    "OPERATION_TIMEOUT": ErrorGuidance(True, "Refresh the list and check whether the operation completed before trying again. For large inputs, use smaller batches."),
    "DEPENDENCY_CONNECTION_FAILED": ErrorGuidance(True, "Check whether the service is available and whether it already applied the change before submitting again."),
    "METHOD_NOT_ALLOWED": ErrorGuidance(False, "Reopen the item from its list. Use the actions available for its current state."),
    "UNSUPPORTED_MEDIA_TYPE": _FILE_FORMAT,
    "TEAMCENTER_RESPONSE_TOO_LARGE": ErrorGuidance(False, "Narrow the Teamcenter search by item or revision and load fewer results at a time."),
    "TEAMCENTER_SERVICE_REJECTED": ErrorGuidance(False, "Verify the requested objects and revisions in Teamcenter and check the connected account's permissions."),
    "TEAMCENTER_ENDPOINT_NOT_FOUND": ErrorGuidance(False, "Ask an administrator to check the Teamcenter service address configured for AW Center."),
    "JIRA_ACCESS_DENIED": ErrorGuidance(False, "Check which JIRA account is connected. Ask the project administrator for permission to perform this action."),
    "JIRA_RESOURCE_NOT_FOUND": ErrorGuidance(False, "Open the issue or project in JIRA. Verify its key and the connected account's access."),
    "JIRA_APPLICATION_REQUIRED": ErrorGuidance(False, "Ask an administrator to check JIRA application access in Users."),
    "DOORS_OPEN_MODULE": ErrorGuidance(False, "Check the formal module path, the current DOORS database, and your read permission."),
    "DOORS_DXL_FAILED": ErrorGuidance(False, "Check the DOORS DXL output and client readiness, then submit again."),
    "RECONCILIATION_REQUIRED": _CHECK_EXTERNAL_WRITE,
    "COVER_PAGE_COLUMNS_MISSING": ErrorGuidance(False, "Add every required workbook column and upload a corrected file."),
    "COVER_PAGE_ROWS_EMPTY": ErrorGuidance(False, "Provide at least one row with both cover-page number and issue."),
    "DASHBOARD_TEMPLATE_UNAVAILABLE": ErrorGuidance(
        False, "Ask an administrator to rebuild the AW Center frontend and verify the dashboard HTML template."
    ),
    "COVER_TEMPLATE_UNAVAILABLE": ErrorGuidance(False, "Ask a superuser to check the Word template under Project features > Certification."),
    "COVER_PAGE_ROW_LIMIT": ErrorGuidance(False, "Split the workbook into smaller batches and queue each batch separately."),
    "MEDIA_CONVERSION_FAILED": ErrorGuidance(False, "Verify that the selected output format is compatible with the source media."),
    "OUTLOOK_MESSAGE_INVALID": ErrorGuidance(False, "Export the message again as an Outlook MSG file and start a new job."),
    "OUTLOOK_WORD_ATTACHMENT_MISSING": ErrorGuidance(False, "Attach one DOCX document to the message, then try again."),
    "OUTLOOK_WORD_ATTACHMENT_AMBIGUOUS": ErrorGuidance(False, "Keep only the DOCX document to extract in the message, then try again."),
    "OUTLOOK_ATTACHMENT_UNSUPPORTED": ErrorGuidance(False, "Save the attachment as a standard DOCX document and try again."),
    "OUTLOOK_ATTACHMENT_UNSAFE": ErrorGuidance(False, "Ask the sender for a fresh DOCX export. Leave the blocked attachment unopened."),
    "OUTLOOK_ATTACHMENT_LIMIT": ErrorGuidance(False, "Remove unnecessary attachments or split them across smaller messages."),
    "DCC_PROJECT_INVALID": ErrorGuidance(False, "Create a new job after an administrator corrects the project registry mapping."),
    "DCC_SNAPSHOT_INVALID": ErrorGuidance(False, "Capture the JIRA task again to create a new immutable source snapshot."),
    "DCC_OUTPUT_INVALID": ErrorGuidance(False, "Ask an administrator to verify the project DOCX template before retrying."),
    "JIRA_SUBTASK_FIELDS_UNAVAILABLE": ErrorGuidance(True, "Check the parent issue and whether you can create subtasks in its project, then load the fields again."),
    "JIRA_WORKBOOK_ROWS_INVALID": ErrorGuidance(False, "Correct the indicated cells in the first worksheet, then select the corrected workbook."),
    "JIRA_SESSION_REQUIRED": ErrorGuidance(False, "Choose Connect to JIRA. Sign in with the account that has access to this project."),
    "JIRA_SESSION_INVALID": ErrorGuidance(False, "Sign in to JIRA again. Reconnect JIRA with your current session or personal access token."),
    "JIRA_SAVED_TOKEN_INVALID": ErrorGuidance(False, "Create a new personal access token in JIRA. Choose Connect to JIRA and enter the new value."),
    "JIRA_RECONNECT_REQUIRED": ErrorGuidance(False, "Reconnect JIRA. Resume the existing draft or batch to avoid duplicates."),
    "JIRA_SUBTASK_MARKER_LOOKUP_FAILED": ErrorGuidance(False, "Reconnect JIRA and choose Resume previous batch. This checks which subtasks already exist before creating more."),
    "JIRA_SUBTASK_CREATE_REJECTED": ErrorGuidance(False, "Correct the rejected subtask values and start a new reviewed batch."),
    "TEAMCENTER_WRITE_FORBIDDEN": ErrorGuidance(False, "Ask an administrator to review Teamcenter write access."),
    "AUTHENTICATION_FAILED": ErrorGuidance(
        False, "Check your registration number (one letter and five digits) and Caps Lock. If sign-in still fails, use the reset link below the login fields."
    ),
    "FORBIDDEN": ErrorGuidance(False, "Check that you selected the right project and account. If access is still blocked, tell an administrator which action you need."),
    "NOT_FOUND": ErrorGuidance(False, "Go back to the list, refresh it and search for the item by name or number. If it is missing, check the project and your access."),
    "PARSE_ERROR": ErrorGuidance(False, "Check the format of the submitted data. If you used a form, copy your entries, reload the page and submit again."),
    "THROTTLED": ErrorGuidance(True, "Wait for the time shown in the message, or a minute if no time is shown. Then try once without repeating the request."),
    "VALIDATION_ERROR": ErrorGuidance(False, "Correct the fields named in the message. Fill in missing required values and use the format shown beside each field."),
    "UPLOAD_REQUIRED": ErrorGuidance(False, "Select a file before starting the operation."),
    "UPLOAD_EMPTY": ErrorGuidance(False, "Select a non-empty file and try again."),
    "UPLOAD_TOO_LARGE": ErrorGuidance(False, "Reduce the file size or split it into smaller inputs."),
    "UPLOAD_TYPE_UNSUPPORTED": ErrorGuidance(False, "Choose one of the supported file formats."),
    "UPLOAD_UNSAFE_NAME": ErrorGuidance(False, "Rename the file using letters, numbers and hyphens. Keep its original extension and select the renamed file."),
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
    "VERSION_CONFLICT": _REVIEW_CHANGES,
    "COMPDOC_EXPORT_ROW_LIMIT": ErrorGuidance(
        False, "Narrow the register or ask an administrator to raise the bounded export limit."
    ),
    "COMPDOC_DOORS_INPUT": ErrorGuidance(False, "Enter the full DOORS module path and generate a new export preview."),
    "COMPDOC_DOORS_INVALID_VALUE": ErrorGuidance(False, "Review the compliance field values and their DOORS attribute types before previewing again."),
    "COMPDOC_DOORS_LIMIT": ErrorGuidance(False, "Ask an administrator to review the project and target module size against the DOORS export limits."),
    "COMPDOC_DOORS_MATCH_INVALID": ErrorGuidance(False, "Generate a new preview and select a distinct object from the current matches."),
    "COMPDOC_DOORS_PERMISSION": ErrorGuidance(False, "Ask an administrator for DOORS export permission and verify your access to this Compliance project."),
    "COMPDOC_DOORS_PREVIEW_BLOCKED": ErrorGuidance(False, "Review the conflicts or unchanged records in the preview, then preview again after resolving any conflicts."),
    "COMPDOC_DOORS_PREVIEW_NOT_READY": ErrorGuidance(False, "Wait for the DOORS preview job to finish and open its result before applying the export."),
    "COMPDOC_DOORS_PREVIEW_STALE": ErrorGuidance(False, "Generate a new DOORS preview and review the current source and target changes before approving them."),
    "COMPDOC_DOORS_SCHEMA_CONFLICT": ErrorGuidance(False, "Check the formal module and correct incompatible attribute definitions before generating a new preview."),
    "COMPDOC_DOORS_PATH_LOCKED": ErrorGuidance(False, "Reopen the transfer and use the default DOORS module selected by your project administrator."),
    "COMPDOC_DOORS_TARGET_OPEN": ErrorGuidance(False, "Save and close the target module in the DOORS desktop client, then generate a new preview."),
    "COMPDOC_DOORS_TARGET_SCOPE": ErrorGuidance(False, "Choose a configured folder for this project and verify the database open in the DOORS worker session."),
    "COMPDOC_DOORS_TARGET_UNAVAILABLE": ErrorGuidance(False, "Check the exact DOORS module and parent folder names and the worker account's read permissions."),
    "COMPDOC_DOORS_WRITE_DENIED": ErrorGuidance(False, "Ask the DOORS administrator to grant the worker account the required module, attribute or folder access."),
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
    "PANEL_IN_USE": ErrorGuidance(
        False, "Reassign or remove the panel from its compliance documents, then try again."
    ),
    "IDEMPOTENCY_CONFLICT": ErrorGuidance(False, "Check Job Center for the original submission. If it matches, follow that job. Start a new one only for different inputs."),
    "NUMARATOR_TEMPORARY_FAILURE": ErrorGuidance(
        True, "Check the current number and document first. When Numarator responds, resume the existing allocation to avoid requesting a second number."
    ),
    "NUMARATOR_NOT_CONFIGURED": ErrorGuidance(
        False, "Ask an administrator to configure Numarator for this project."
    ),
    "INVITATION_EXPIRED": ErrorGuidance(False, "Ask an administrator to send a new invitation and open the new link within 24 hours."),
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
        True, "Check JIRA for the issue first. If it is missing, reconnect and resume publication from the existing draft."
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
        True, "Open the task in JIRA and check that its subtasks are visible. Reconnect JIRA and create a new preview."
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
    "TEAMCENTER_AUTH_FAILED": ErrorGuidance(False, "Reconnect your Teamcenter session in Integration Hub."),
    "DOORS_UNAVAILABLE": ErrorGuidance(False, "Start or configure the DOORS client, then retry."),
    "DOORS_CONFIG_INVALID": ErrorGuidance(False, "Correct the DOORS client settings and restart AW Center."),
    "DOORS_EXECUTABLE_UNAVAILABLE": ErrorGuidance(False, "Ask an administrator to check the DOORS installation and client path on the Windows worker."),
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
        False, "Ask the worker operator to open DOORS, sign in to the correct database and close any startup dialogs."
    ),
    "DOORS_PLATFORM_UNSUPPORTED": ErrorGuidance(False, "Run the DOORS-capable worker on Windows."),
    "DOORS_STARTUP_TIMEOUT": ErrorGuidance(True, "Check DOORS login, database, license and desktop dialogs, then submit again."),
    "DOORS_OLE_UNAVAILABLE": ErrorGuidance(True, "Check the DOORS OLE registration and that DOORS and AW Center run in the same Windows session."),
    "DOORS_STARTUP_MEMORY_ERROR": ErrorGuidance(True, "Check the DOORS desktop error, restart DOORS and submit again."),
    "DOORS_MODULE_ALREADY_OPEN": ErrorGuidance(False, "Save and close the target module in DOORS before submitting the write again."),
    "JOB_TIMEOUT": ErrorGuidance(True, "Check Job Center and the target system for completed work. If nothing changed, try a smaller batch or ask an administrator to check the time limit."),
    "JOB_LEASE_EXPIRED": ErrorGuidance(True, "Check Job Center for a new attempt. If none starts, ask an administrator to check the worker before submitting again."),
    "JOB_EXECUTION_FAILED": ErrorGuidance(True, "Open Job Center and review the last event in Details. Check for partial results before resubmitting. If it fails again, report the job name and time."),
    "JOB_INPUT_CORRUPT": ErrorGuidance(False, "Upload the original input again and create a new job."),
    "JOB_OUTPUT_TOO_LARGE": ErrorGuidance(False, "Reduce the requested output size and create a new job."),
}

# These actions refine the message without overriding the domain or HTTP retry policy.
_RECOVERY_STEPS = {
    "COMPDOC_ALLOCATION_INPUT_INVALID": "Reopen the document, check the required cover page fields and select an available number format.",
    "COMPDOC_ALLOCATION_STALE": "Reload the document and check its current cover page and assigned number before continuing the allocation.",
    "COMPDOC_ALLOCATION_OPEN": "Finish or reconcile the cover page number allocation before deleting the document.",
    "COMPDOC_DELETE_CONFLICT": "Ask a project manager to review the records linked to this document.",
    "COMPDOC_COVER_PAGE_SHARED": "Review the documents sharing this cover page. Ask the project editor to separate the records that need distinct numbers.",
    "COMPDOC_EXPORT_CELL_LIMIT": "Review the indicated document and field. Shorten the text for the Excel cell or export the record separately in another format.",
    "COMPLIANCE_RESET_IN_PROGRESS": "Wait for the test data reset to finish. If it was abandoned, ask the administrator who started it to release the preparation.",
    "COMPLIANCE_STATUS_CONFLICT": "Refresh the status list. Use a unique name for a new status and reassign documents before removing an existing status.",
    "DASHBOARD_CERTIFICATES_TOO_LARGE": "Proje yöneticisinden sertifika ve görsel boyutlarını küçültmesini isteyin. Ardından Windows paketini yeniden indirin.",
    "DASHBOARD_EXECUTABLE_UNAVAILABLE": "Yöneticiden Windows görüntüleyici paketinin sunucuda hazır olduğunu ve uygulamanın paketi okuyabildiğini doğrulamasını isteyin.",
    "DCC_FIELDS_INVALID": "Open the task in JIRA and copy its direct issue link without search filters or extra parameters.",
    "DCC_FIELDS_REQUIRED": "Paste the link to the parent JIRA task into the task URL field before creating a preview.",
    "DCC_PREVIEW_NOT_FOUND": "Open your recent DCC jobs and select an available preview. If it has expired, capture the task again.",
    "DCC_PROJECT_CHANGED": "Create a new preview using the current project settings and review the template and signatories before confirming.",
    "DCC_RECORD_ALREADY_TRACKED": "Search for the issue key in Watcher and update the existing tracked record.",
    "DCC_REMINDER_JIRA_UNAVAILABLE": "Verify that the connected JIRA account can open the parent issue and see its subtasks. Then prepare the reminder again.",
    "DCC_REMINDER_SUBTASK_LIMIT": "Review the subtasks in JIRA and contact the remaining assignees directly if the issue exceeds the reminder limit.",
    "DDF_ASSESSMENT_CONFLICT": "Reload the DDF and compare its current comments with the ones you selected. Assess the updated comments.",
    "DOORS_IMPORT_COLUMN_LIMIT": "Choose a DOORS view with fewer attributes. Keep the required fields and export the module again.",
    "DOORS_IMPORT_SOURCE_INVALID": "Create a fresh module export in DOORS and check the new column mapping before confirming the import.",
    "DOORS_IMPORT_SOURCE_UNAVAILABLE": "Open the export in Job Center. If its result expired, export the module again and select the new result.",
    "DOORS_IMPORT_SOURCE_DENIED": "Ask an administrator to check the server account's read access to the saved export. Reopen the same result after access is restored.",
    "DOORS_INPUT_INVALID": "Check the selected module, object number and attributes, then prepare the DOORS operation again.",
    "DOORS_JOB_UNSUPPORTED": "Ask an administrator to check whether the Windows worker supports the selected DOORS operation.",
    "DOORS_LINK_PERMISSION_REQUIRED": "Ask a DOORS administrator to review the source and target objects and create the link.",
    "DOORS_OPERATION_PAYLOAD_LIMIT": "Reduce the number of objects or attributes and split the update into smaller groups.",
    "DOORS_OUTPUT_INVALID": "Check the results in DOORS before repeating any changes. Ask the worker operator to check the export or script output.",
    "DOORS_SCRIPT_MAPPING_INVALID": "Reload the workbook headers and map each DOORS attribute to a column on the first worksheet.",
    "DOORS_SCRIPT_SIZE_LIMIT": "Split the workbook into smaller groups of rows and generate a separate script for each group.",
    "DOORS_WORKBOOK_CELL_LIMIT": "Shorten the longest mapped text values in a copy of the worksheet and generate the script again.",
    "DOORS_WORKBOOK_HEADERS_INVALID": "Give each mapped column a unique, non-empty header on the first worksheet, then reload the mappings.",
    "DOORS_WORKBOOK_SIZE_LIMIT": "Remove unused rows and columns from the first worksheet or generate scripts from smaller workbooks.",
    "ECR_PUBLICATION_FENCE_LOST": "Reopen this ECR and check the active publication and existing JIRA issue before resuming.",
    "ECR_PUBLICATION_INPUT_INVALID": "Check the saved ECR review, selected subtasks and approved version before preparing a new publication.",
    "ECR_STATE_CONFLICT": "Refresh the ECR and check its current review or publication state. Continue from the actions offered for that state.",
    "IDEMPOTENCY_KEY_REQUIRED": "Check Job Center for an existing job. If there is none, reopen the form and submit it once.",
    "INVALID_DATABASE_PATH": "Görüntüleyici için seçtiğiniz veritabanı dosyasının konumunu ve izin verilen ağ klasörlerini kontrol edin.",
    "INVALID_RISK_PAGE_QUERY": "Clear the risk filters and return to the first page. Apply the filters again using the values available for this project.",
    "INVITATION_CANNOT_REVOKE": "Refresh the invitation list to check whether the link was already used, revoked or expired.",
    "JIRA_DOCUMENT_TEMPLATE_CHANGED": "Refresh the template library. Select the latest template that matches the issue and review its field mappings.",
    "JIRA_DRAFT_FENCE_LOST": "Open the current draft and check whether publication is still active or the JIRA issue was already created.",
    "JIRA_PUBLICATION_INPUT_INVALID": "Open the original draft, check the selected project and required fields, then review the current version before publishing.",
    "JIRA_SESSION_CANONICAL_REQUIRED": "Connect JIRA and submit only the task details.",
    "JIRA_SESSION_QUERY_FORBIDDEN": "Remove sign-in details from the link and reconnect. Replace any credential that was included in the link.",
    "JIRA_TEMPLATE_RENDER_FAILED": "Check the DOCX placeholders and field types against the selected issue. Preview the corrected template before publishing.",
    "JOB_EXECUTOR_UNAVAILABLE": "Ask an administrator to check the worker installation and enable the processing tools required by this job.",
    "NUMARATOR_ALLOCATION_INVALID": "Reopen the document and verify the format and required fields. Check for an existing number before starting a new allocation.",
    "NUMARATOR_ALLOCATION_STALE": "Refresh the document and open the latest allocation. Continue only if the cover page still needs a number.",
    "NUMARATOR_CONNECTION_CHANGED": "Check the account connected to Numarator. Resume the existing allocation with the correct account.",
    "NUMARATOR_CONNECTION_VALIDATION_FAILED": "Verify the Numarator connection and confirm that your account can read the project's number format.",
    "NUMARATOR_CREDENTIAL_CHANGED": "Reconnect to Numarator and confirm access to the selected number format before continuing.",
    "NUMARATOR_FORMAT_UNAVAILABLE": "Check access to the number format in Numarator, then reopen the form to load the current fields.",
    "NUMARATOR_REQUEST_REJECTED": "Verify the selected format, required fields and account permissions. Check the existing allocation before resuming.",
    "NUMARATOR_VALIDATION_INVALID": "Start a fresh Numarator connection check for the current account.",
    "PANEL_CHAPTER_IN_USE": "Review documents, responsible assignments and pending numbering requests for this ATA chapter before removing it.",
    "PANEL_IMPORT_CONFIRMATION_REQUIRED": "Generate a preview and check the panel names and ATA chapters. Confirm only the reviewed changes.",
    "PANEL_IMPORT_PREVIEW_MISMATCH": "Select the current workbook, generate a new preview and verify the panel changes before confirming.",
    "PANEL_IMPORT_ROW_LIMIT": "Split the rows across smaller workbooks with the same headers. Preview and confirm each workbook separately.",
    "PRESENTATION_JOB_ACTIVE": "Follow the current conversion in Job Center and wait for it to finish before starting another conversion.",
    "PRESENTATION_JOB_REPLACED": "Refresh the presentation and open the newest conversion job to follow progress.",
    "PRESENTATION_NOT_FOUND": "Refresh the presentation list and select an available presentation. If it was removed, upload the original file again.",
    "PROJECT_CONFLICT": "Proje listesini yenileyin. Son değişiklikleri kendi düzenlemelerinizle karşılaştırıp geçerli olanları yeniden kaydedin.",
    "REPORT_CAPTURE_CONFLICT": "Look for the existing report in the saved reports list. For a different capture, reopen the report and submit the new selection once.",
    "SLIDE_THUMB_MISSING": "Open the full slide. If the thumbnail is still missing after a refresh, convert the presentation again.",
    "TC_CERTIFICATE_UNAVAILABLE": "Seçili projeyi kontrol edin. Sertifika hâlâ görünmüyorsa proje yöneticisinden geçerli PDF dosyasını yüklemesini isteyin.",
    "UPLOAD_INVALID": "Check that the file opens in its original application. Save a new copy in an accepted format and select it again.",
    "ASSESSMENT_CONFIGURATION_ERROR": "Ask an administrator to check the assessment service configuration in AI Chat before starting a new assessment.",
    "ASSESSMENT_UNAVAILABLE": "Check AI Chat. When the service is available, reopen the document and run the assessment again.",
    "ASSESSMENT_UPSTREAM_REJECTED": "Check your AI Chat connection. If it works, check the selected document text and try assessing fewer comments at once.",
    "ASSESSMENT_INVALID_INPUT": "Check that the selected document or comments contain readable text. Shorten the selection before requesting an assessment.",
    "ASSESSMENT_RESPONSE_INVALID": "Check the selected review text and retry once. If it still fails, tell support which document or comments you selected.",
    "COMPDOC_IMPORT_WORKBOOK_INVALID": "Open the source in Excel. Check the worksheet headers, save a fresh XLSX copy and preview the import again.",
    "COMPARE_INVALID": "Review the matching preset, threshold values and selected tables for the old and new documents.",
    "COMPARE_INSPECTION_REQUIRED": "Choose Inspect tables for the current files. Review the detected tables before starting the comparison.",
    "COMPARE_MATCHING_REQUIRED": "Inspect the tables again, then match the old and new tables you want to compare.",
    "DDF_ASSESSMENT_FAILED": "Check the AI Chat connection and retry the DDF assessment once.",
    "IMPORT_ROW_LIMIT": "Split the data across smaller workbooks. Keep the header row in each and preview each import separately.",
    "IMPORT_COLUMN_LIMIT": "Remove unused columns from the source sheet, save a copy and preview it again.",
    "TEAMCENTER_PROPOSAL_UNAVAILABLE": "Inspect the current object values in Teamcenter. Verify any changes with the project owner before submitting another update.",
    "TEAMCENTER_INPUT_INVALID": "Review the property names and values against the selected objects in Teamcenter. Submit a smaller group of changes.",
    "COMPARE_EXCEL_INVALID": "Open the affected workbook in Excel and save an unencrypted XLSX copy. Check its headers before comparing again.",
    "COMPARE_WORD_INVALID": "Open the affected document in Word and save a fresh DOCX copy. Confirm the text is present before comparing again.",
    "COMPARE_PDF_INVALID": "Open the affected PDF and check the page contents. Export a fresh copy and select the new file.",
    "COMPARE_PDF_ENCRYPTED": "If you have permission, export an unprotected PDF and select it for the comparison.",
    "COMPARE_TEXT_UNAVAILABLE": "Run optical character recognition (OCR) on the scanned pages and check that their text can be selected.",
    "COMPARE_REPORT_FAILED": "Try the other report format. If this still fails, check the source for unsupported characters.",
    "COMPARE_FAILED": "Open both original documents and save fresh copies in the selected format. Check that each contains readable text.",
    "DOCPROOF_ACCESS_DENIED": "Open the document in DocProof with the connected account. Ask the document owner for read access.",
    "ECR_PDF_INVALID": "Export the ECR form as a searchable PDF with the original table layout, ECR number and title. Keep it within three pages.",
    "JIRA_SUBTASK_FIELD_CONTRACT_CHANGED": "Reload the fields for the current parent issue and review each mapping and row before continuing.",
    "JOB_EXECUTOR_STOP_FAILED": "Ask an administrator to check whether the worker is still processing the job. Confirm the outcome before starting another attempt.",
    "JOB_OUTPUT_EMPTY": "Check that the input contains data and that the filters match at least one record before running the job again.",
    "JOB_OUTPUT_NAME_INVALID": "Ask an administrator to check the generated filename for unsupported characters or a missing extension.",
    "JOB_OUTPUT_PATH_INVALID": "Ask an administrator to check the worker's output directory and private storage configuration.",
    "JOB_KIND_UNSUPPORTED": "Ask an administrator to check that the worker supports this job type and runs the same AW Center version.",
    "JOB_TIMEOUT_INVALID": "Ask an administrator to check the time limit configured for this type of job.",
    "JOB_ISOLATION_UNAVAILABLE": "Ask an administrator to check whether the worker can start isolated processing tasks.",
    "MEETING_MINUTES_INVALID": "Use the Word meeting minutes template. Check the four columns in the action table before uploading the document.",
    "PANEL_IMPORT_WORKBOOK_INVALID": "Open the panel workbook in Excel, check the first worksheet and save a fresh XLSX copy. Preview it again before confirming.",
    "PRESENTATION_SOURCE_MISSING": "Upload the original presentation again to generate a new set of slides.",
    "PRESENTATION_SOURCE_INTEGRITY_FAILED": "Check that your original presentation opens correctly. Upload it as a new file before converting again.",
    "PRESENTATION_CONVERTER_MISSING": "Ask an administrator to verify that LibreOffice and Poppler are available on the worker.",
    "PRESENTATION_CONVERTER_DENIED": "Ask an administrator to check the worker account's permission to run LibreOffice and Poppler.",
    "PRESENTATION_CONVERSION_TIMEOUT": "Split the presentation into smaller slide groups or compress large images before uploading it again.",
    "PRESENTATION_CONVERSION_FAILED": "Open the presentation, check for damaged images and save a fresh, unencrypted PPTX copy.",
    "SLIDE_IMAGE_MISSING": "Convert the original presentation again to regenerate the missing slide image.",
    "SLIDE_INTEGRITY_FAILED": "Reconvert the original presentation and use the new slide images.",
    "COMPARE_ARTIFACT_UNAVAILABLE": "Open the original comparison in Job Center. Check whether its result is still available before starting a new comparison.",
    "DDF_IMPORT_INVALID": "Correct the indicated row or field in the DDF table. Keep the original column headings and import the corrected file.",
    "DOCPROOF_UNPUBLISHED": "Check the document's publication status in EDMS. Wait for a published revision before checking again.",
    "DOCPROOF_INCOMPLETE_RESULTS": "Check all matching proof records in DocProof before comparing revisions.",
    "DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE": "Open the latest EDMS proof in DocProof and verify its document revision.",
    "AMBIGUOUS_COMPANY": "Verify the issuing company and the document number in the project before comparing revisions.",
    "EXCEL_INVALID": "Open the workbook in Excel and save a new, unencrypted copy with the data on the first worksheet.",
    "EXCEL_COMPARE_DUPLICATE_KEYS": "Choose columns that identify each row uniquely in both workbooks, or resolve duplicate rows before comparing.",
    "EXCEL_COMPARE_INVALID": "Check the first worksheet of both workbooks. Choose the same unique key columns in each, then compare the saved copies.",
    "EXCEL_COMPARE_LIMIT_EXCEEDED": "Remove unused rows, columns or worksheets, or split the data into smaller workbooks before comparing.",
    "JOB_ACCESS_DENIED": "Ask an administrator to check the worker account's access to the required files and service.",
    "JOB_ARCHIVE_INVALID": "Open the original archive or Office document and export a fresh, unencrypted copy before creating a new job.",
    "JOB_CONNECTION_FAILED": "Check service availability from the worker and look for partial results before submitting the job again.",
    "JOB_DATABASE_ERROR": "Refresh Job Center to check the last saved status. Ask an administrator to verify the worker database connection.",
    "JOB_EXECUTION_TIMEOUT": "Check the target for partial results. If nothing changed, reduce the batch size or ask an administrator to check the worker time limit.",
    "JOB_EXECUTOR_CRASHED": "Check for partial results and ask an administrator to inspect the worker at the time the job stopped.",
    "JOB_EXECUTOR_START_FAILED": "Ask an administrator to check that the required worker and processing tools are installed and running.",
    "JOB_FILE_IO_ERROR": "Check that the original file opens. Ask an administrator to check the worker's storage and file permissions.",
    "JOB_FILE_MISSING": "Ask an administrator to check that the required file, template or processing tool is available to the worker.",
    "JOB_INPUT_MISSING": "Select the original file again and create a new job. The existing job cannot run without its input.",
    "JOB_MEMORY_EXHAUSTED": "Submit fewer items or a smaller file. If this still fails, ask an administrator to check the worker's memory.",
    "JOB_OPERATION_TIMEOUT": "Check whether the connected service already processed the job. Wait for it to respond before continuing.",
    "JOB_OUTPUT_INTEGRITY_FAILED": "Leave this download blocked. Ask an administrator to check the stored result before recreating it from the original input.",
    "JOB_OUTPUT_MISSING": "Check whether the result has expired in Job Center. Ask an administrator about recovery before recreating the job.",
    "JOB_OUTPUT_NOT_READY": "Open the job in Job Center and check its status. Download the result after the job finishes successfully.",
    "JOB_OUTPUT_READ_FAILED": "Try downloading the same result again. If it still fails, ask an administrator to check private storage.",
    "JOB_OUTPUT_SAVE_FAILED": "Check the target for completed changes. Ask an administrator to check that the worker can write to private storage.",
    "JOB_STORAGE_FULL": "Ask an administrator to free disk space on the worker. Check Job Center for partial results before starting again.",
    "JOB_WORKER_STOPPED": "Check Job Center for a new attempt. If the job is still stopped, ask an administrator to restart the worker.",
    "PDF_ENCRYPTED": "If you have permission, export an unprotected PDF from the source document and upload that copy.",
    "PDF_EMPTY": "Open the PDF and check the page count. Export at least one page and select the new file.",
    "PDF_COMPARISON_FAILED": "Open both PDFs and verify their pages display correctly. Export fresh copies of any unreadable documents.",
    "PDF_REPORT_FAILED": "Retry with smaller PDFs. If report generation still fails, tell support which comparison tool you used and when.",
    "SLIDE_IMAGE_INVALID": "Open the selected image and export it again as a supported image format before adding it to the presentation.",
    "SLIDE_IMAGE_TOO_LARGE": "Reduce the image dimensions and file size, then replace the affected image in the presentation.",
    "WORD_COMPARE_INVALID": "Open both Word documents and save fresh copies. Choose a report type and keep the possible-match threshold at or below the strong-match threshold.",
    "WORD_COMPARE_LIMIT_EXCEEDED": "Compare smaller sections or use the background comparison tool for larger documents.",
    "AI_CONFIGURATION_ERROR": "Ask an administrator to check the AI Chat service settings in AW Center before sending more messages.",
    "AI_INVALID_INPUT": "Send a shorter message with one question and remove any empty or unsupported content.",
    "AI_RESPONSE_INVALID": "Try the last message once more. If the reply still fails, ask an administrator to check the AI Chat service.",
    "AI_UNAVAILABLE": "Check AI Chat. When the service is available, choose Try again on your last message.",
    "AI_UPSTREAM_REJECTED": "Shorten the message or start a new conversation with just the information needed for this question.",
    "CONTENT_STORAGE_BUSY": "Keep your edits open. Wait a few seconds for the other save to finish, then save again.",
    "COVER_PAGE_VERSION_CONFLICT": _REVIEW_CHANGES.recovery_hint,
    "DASHBOARD_ACCESS_REQUIRED": "Ask an administrator to grant dashboard access for the selected project, then reopen the dashboard.",
    "DCC_ISSUE_INVALID": "Copy the issue key or task URL from JIRA into the preview form and remove any extra text.",
    "DCC_ISSUE_NOT_FOUND": "Open the issue in JIRA with the connected account. Check the key and ask the project owner for access if needed.",
    "DCC_RECORD_VERSION_CONFLICT": _REVIEW_CHANGES.recovery_hint,
    "DCC_SESSION_INVALID": "Reconnect JIRA and create a new preview from the same issue.",
    "DOCPROOF_NOT_FOUND": "Check the document number in DocProof and correct it in the document details before checking again.",
    "DOCPROOF_NUMBER_REQUIRED": "Enter the document number in the document details and save it before checking revisions.",
    "DOORS_ATTRIBUTE_NOT_FOUND": "Reload the module attributes and choose a name that exists in the selected DOORS module.",
    "DOORS_WORKBOOK_INVALID": "Open the workbook in Excel. Check the first worksheet and mapped headers, then save a fresh XLSX copy.",
    "DOORS_WORKBOOK_EMPTY": "Add data below the headers in at least one mapped column on the first worksheet.",
    "DOORS_NOT_CONFIGURED": "Ask an administrator to set up the DOORS client and database on the Windows worker.",
    "DOORS_OBJECT_NOT_FOUND": "Open the selected module in DOORS and verify the object number. Select the current object in AW Center.",
    "DOORS_WORKER_UNAVAILABLE": "Ask an administrator to start the Windows DOORS worker. Check Job Center for an existing job before submitting again.",
    "ECR_JIRA_RECONCILIATION_REQUIRED": _CHECK_EXTERNAL_WRITE.recovery_hint,
    "ECR_JIRA_WRITE_REJECTED": "Review the required fields and project permissions in JIRA. Check for existing issues and attachments before resuming.",
    "ECR_JIRA_MARKER_LOOKUP_FAILED": "Check JIRA for the ECR number, reconnect and resume the existing publication.",
    "ECR_JIRA_ATTACHMENT_LOOKUP_FAILED": "Open the ECR issue in JIRA and check its PDF attachments before resuming the existing publication.",
    "ECR_JIRA_SUBTASK_LOOKUP_FAILED": "Review the existing subtasks on the parent issue in JIRA before resuming the publication.",
    "ECR_RECONCILIATION_REQUIRED": _CHECK_EXTERNAL_WRITE.recovery_hint,
    "ECR_VERSION_CONFLICT": _REVIEW_CHANGES.recovery_hint,
    "INTEGRATION_CONNECTION_CHANGED": "Check the current account. Reopen the operation and verify the selected records before continuing.",
    "INVALID_INPUT": "Use the connection form for the service. To restore a saved connection, leave the credential fields empty.",
    "INTEGRATION_CONNECTION_FORBIDDEN": "Ask an administrator to enable access to this service for your account. Then connect it.",
    "INTEGRATION_CONNECTION_REQUIRED": "Choose Connect and wait for the service to confirm your connection.",
    "INTEGRATION_CREDENTIAL_INVALID": "Sign in to the service, obtain fresh credentials for your account and reconnect.",
    "INTEGRATION_STORAGE_UNAVAILABLE": "Ask an administrator to check personal connection storage. Wait until the service is restored before reconnecting.",
    "INVITATION_INVALID": _NEW_INVITATION,
    "INVITATION_UNAVAILABLE": _NEW_INVITATION,
    "JIRA_ACCOUNT_MISMATCH": "Sign in to JIRA with your AW Center username and create a personal access token for that account.",
    "JIRA_CONTENT_VERSION_CONFLICT": _REVIEW_CHANGES.recovery_hint,
    "JIRA_MARKER_LOOKUP_FAILED": "Check JIRA for an existing issue and resume the original publication only after the lookup succeeds.",
    "JIRA_PUBLICATION_RECONCILIATION_REQUIRED": _CHECK_EXTERNAL_WRITE.recovery_hint,
    "JIRA_RECONCILIATION_LOOKUP_FAILED": "Reconnect JIRA and check the existing publication again. Do not start a second publication while the result is unknown.",
    "JIRA_SESSION_CONFIGURATION_ERROR": "Ask an administrator to check JIRA session storage in AW Center before reconnecting.",
    "JIRA_SESSION_UNAVAILABLE": "Check that you can open JIRA directly. Once it responds, reconnect.",
    "JIRA_SUBTASK_INPUT_INVALID": "Check the parent issue, required fields and each subtask summary. Correct the affected rows before submitting.",
    "JIRA_TEMPLATE_INVALID": "Check the DOCX placeholders and field mappings against the selected issue type, then save the template again.",
    "JIRA_TEMPLATE_ISSUE_UNAVAILABLE": "Open the issue in JIRA with the connected account. Check the issue key and project access, then load it again.",
    "NOT_AUTHENTICATED": "Save a copy of any unsent work, sign in again and reopen the page you were using.",
    "NUMARATOR_ALLOCATION_CONFLICT": "Check the current allocation and cover page number first. Continue the existing allocation to avoid requesting a second number.",
    "NUMARATOR_CONTEXT_INVALID": "Reselect the number format and complete its required fields before requesting the number.",
    "NUMARATOR_FORMAT_ACCESS_REQUIRED": "Ask the Numarator administrator for access to the selected number format, then reconnect.",
    "OUTLOOK_ATTACHMENT_INTEGRITY_FAILED": "Load the original MSG file again and select the attachment from the new list.",
    "PANEL_IMPORT_COLUMNS_MISSING": "Add the missing header names to the workbook, save it and check the columns in a new preview.",
    "PANEL_IMPORT_PREVIEW_EXPIRED": "Select the workbook again, generate a new preview and check the panel changes before confirming.",
    "PANEL_IMPORT_ROW_INVALID": "Correct the rows flagged in the preview, save the workbook and upload the corrected copy.",
    "PANEL_IMPORT_VERSION_CONFLICT": "Reload the panel list and preview your workbook again. Compare the latest changes before confirming the import.",
    "PDF_INVALID": "Check that the PDF opens without a password and export a fresh PDF from the source document.",
    "PDF_SPLIT_PARAMETERS_INVALID": "Choose either the number of parts or pages per part. Enter a positive whole number and keep the total at or below 1,000 parts.",
    "PREFERENCE_VERSION_CONFLICT": _REVIEW_CHANGES.recovery_hint,
    "PROJECT_FEATURE_DISABLED": "Check the selected project's features with an administrator before starting a new operation.",
    "PROJECT_ROLE_REQUIRED": "Check the selected project. Ask its administrator for a role that allows this action in the relevant module.",
    "UPLOAD_ARCHIVE_INVALID": "Download the original file again or export a new copy from its source application before uploading.",
    "UPLOAD_ARCHIVE_LIMIT": "Remove unused sheets, images or embedded files from a copy, or split the contents into smaller files.",
    "UPLOAD_ARCHIVE_UNSAFE": "Use a fresh export from a trusted source. Ask the sender for a replacement if you cannot export it yourself.",
    "UPLOAD_MIME_MISMATCH": _FILE_FORMAT.recovery_hint,
    "UPLOAD_SIGNATURE_MISMATCH": _FILE_FORMAT.recovery_hint,
    "USER_HAS_PROTECTED_RECORDS": "Ask a superuser to deactivate the account in Users so its audit history stays available.",
}

_PREFIX_GUIDANCE = (
    ("COMPDOC_IMPORT_", ErrorGuidance(False, "Review the import audit and correct the workbook.")),
    ("PANEL_IMPORT_", ErrorGuidance(False, "Review the panel workbook and its import preview.")),
    ("UPLOAD_ARCHIVE_", ErrorGuidance(False, "Use a safe, unencrypted archive with fewer entries.")),
    ("UPLOAD_", ErrorGuidance(False, "Review the file requirements and choose another input.")),
    ("INVITATION_", ErrorGuidance(False, "Ask an administrator to review the invitation status.")),
    ("TEAMCENTER_", ErrorGuidance(True, "Check Teamcenter availability, then retry once.")),
    ("DOORS_", ErrorGuidance(True, "Check the DOORS client connection, then retry once.")),
    ("JIRA_", ErrorGuidance(True, "Check your JIRA connection and your access to the project. Check for existing changes before repeating a write.")),
    ("NUMARATOR_", ErrorGuidance(False, "Review the allocation and Numarator configuration.")),
    ("DCC_", ErrorGuidance(False, "Review the JIRA task, project mapping, and DCC fields.")),
    ("JOB_", ErrorGuidance(False, "Open Job Center and review the job details.")),
    ("WORD_", ErrorGuidance(False, "Review the Word document format and comparison settings.")),
    ("COVER_PAGE_", ErrorGuidance(False, "Correct the spreadsheet rows and create a new job.")),
    ("SUBTASK_FIELDS_", ErrorGuidance(False, "Review the JIRA issue type and required fields.")),
)


_SERVICE_STEPS = {
    "CONNECTION_FAILED": ErrorGuidance(True, "Check whether {service} is reachable. If you submitted a change, check its status there before trying again."),
    "TIMEOUT": ErrorGuidance(True, "Wait for {service} to respond. Check whether it already applied the change before repeating the action."),
    "TLS_FAILED": ErrorGuidance(False, "Ask an administrator to verify the {service} certificate and the trust settings on the AW Center server."),
    "RATE_LIMITED": ErrorGuidance(True, "Pause requests to {service}. Wait for the limit to reset, then try once."),
    "SERVICE_UNAVAILABLE": ErrorGuidance(True, "Check {service} availability. Once it recovers, check for existing results before repeating the action."),
    "INVALID_RESPONSE": ErrorGuidance(False, "Open the item in {service} and check its contents. If it opens there, ask an administrator to check the integration."),
    "REQUEST_REJECTED": ErrorGuidance(False, "Check the identifiers and required fields against the item in {service}. Correct any mismatches before resubmitting."),
}
_SERVICES = {"TEAMCENTER": "Teamcenter", "JIRA": "JIRA", "DOCPROOF": "DocProof"}


def guidance_for(error_code, status_code, *, detail=""):
    """Resolve safe guidance by exact code, domain prefix, or HTTP status."""

    normalized_code = str(error_code or "ERROR").upper()
    if normalized_code == "IMPORT_ROW_LIMIT" and "DOORS" in detail:
        return ErrorGuidance(False, "Filter the DOORS module to fewer objects. Export each group separately and preview it before confirming.")
    if status_code == 409 and normalized_code in ("JOB_INPUT_MISSING", "JOB_INPUT_CORRUPT"):
        return ErrorGuidance(False, "Check the original job and the target system for completed work. Recreate only the missing items after checking for duplicates.")
    # DRF uses the same public code for several distinct failures. Never echo the detail.
    if normalized_code == "VALIDATION_ERROR" and detail in ("Invalid link.", "Token is invalid or has expired."):
        return ErrorGuidance(False, "Return to the login page, request a new reset link and open only the most recent email.")
    if normalized_code in ("PERMISSION_DENIED", "FORBIDDEN") and (
        detail.startswith("CSRF Failed:") or detail == CSRF_DETAIL
    ):
        return ErrorGuidance(False, "Copy any unsaved entries, reload the page and sign in again. Make sure your browser accepts cookies for AW Center.")
    exact = _EXACT_GUIDANCE.get(normalized_code)
    if exact:
        return exact
    provider, _, failure = normalized_code.partition("_")
    if provider in _SERVICES and failure in _SERVICE_STEPS:
        step = _SERVICE_STEPS[failure]
        return ErrorGuidance(step.retryable, step.recovery_hint.format(service=_SERVICES[provider]))
    inherited = _default_guidance(normalized_code, status_code)
    hint = _RECOVERY_STEPS.get(normalized_code)
    return ErrorGuidance(inherited.retryable, hint) if hint else inherited


def _default_guidance(code, status_code):
    for prefix, guidance in _PREFIX_GUIDANCE:
        if code.startswith(prefix):
            return guidance

    if status_code == 401:
        return ErrorGuidance(False, _RECOVERY_STEPS["NOT_AUTHENTICATED"])
    if status_code == 403:
        return _EXACT_GUIDANCE["FORBIDDEN"]
    if status_code == 404:
        return _EXACT_GUIDANCE["NOT_FOUND"]
    if status_code == 429:
        return _EXACT_GUIDANCE["THROTTLED"]
    if status_code >= 500:
        return ErrorGuidance(True, "Check whether the operation completed. Retry once only if it did not. If it fails again, tell support the page, action and time.")
    if status_code == 409:
        return _REVIEW_CHANGES
    if status_code == 413:
        return _EXACT_GUIDANCE["UPLOAD_TOO_LARGE"]
    if status_code == 415:
        return _FILE_FORMAT
    return ErrorGuidance(False, "Check the selected item and required values. If the problem persists, tell support which page you used, what you did and when.")
