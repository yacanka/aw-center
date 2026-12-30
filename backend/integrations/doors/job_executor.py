"""Windows-worker adapter for the existing allowlisted DOORS task functions."""

from awcenter.integration_configuration import has_doors_target
from compliance.dashboard_access import DASHBOARD_DOORS_MODULE_KEY, dashboard_doors_modules, doors_import_projects
from jobs.artifacts import materialize_job_input, remove_temporary_artifact, temporary_output
from jobs.execution import update_progress
from jobs.contracts import JobExecutionFailure, JobExecutionResult, JobExecutionUncertain
from projects.configuration import doors_path_allowed
from users.dashboard_role import is_dashboard_user

from integrations.doors import DoorsError
from .exceptions import DoorsConnectionError, DoorsConfigurationError, DoorsDxlError, DoorsOperationError
from .services import build_client_config
from .transport import DoorsOleTransport

from . import worker_tasks


DOORS_TASKS = {
    "doors.check_module_quality": worker_tasks.check_module_quality,
    "doors.run_dxl": worker_tasks.execute_dxl,
    "doors.update_object": worker_tasks.update_object,
    "doors.create_object": worker_tasks.create_object,
    "doors.link_requirements": worker_tasks.link_requirements,
}


def prepare_doors_client():
    """Start the GUI in the desktop worker before dispatching the disposable executor."""
    try:
        DoorsOleTransport(build_client_config()).start_if_missing()
    except DoorsConnectionError as error:
        raise connection_failure(error) from None


def connection_failure(error):
    code = error.code if error.code in CONNECTION_FAILURES else "DOORS_CONNECTION_FAILED"
    return JobExecutionFailure(
        CONNECTION_FAILURES[code], code, not isinstance(error, DoorsConfigurationError)
    )


def _check_read_access(job, input_path):
    """Recheck scoped read access before dispatch and before publishing its result."""
    if job.kind != "doors.run_dxl":
        return
    if "doors_target_slug" in job.parameters:
        job.owner.refresh_from_db(fields=["is_active", "is_superuser"])
        if not job.owner.is_active or not job.owner.is_superuser or is_dashboard_user(job.owner):
            raise JobExecutionFailure("Project administration is required.", "PROJECT_ROLE_REQUIRED")
        return
    slug = job.parameters.get("project_slug")
    module = job.parameters.get(DASHBOARD_DOORS_MODULE_KEY)
    if not (slug or module):
        return
    # A queued worker may hold a cached user across a slow vendor request.
    job.owner.refresh_from_db(fields=["is_active", "is_superuser"])
    project = doors_import_projects(job.owner).filter(slug=slug).first() if slug else None
    if not project:
        raise JobExecutionFailure("Project access is required.", "PROJECT_ROLE_REQUIRED")
    path = worker_tasks.load_payload(input_path).get("module_path")
    if not doors_path_allowed(project, path):
        raise JobExecutionFailure("Project access is required.", "PROJECT_ROLE_REQUIRED")
    if module and (module != path or not dashboard_doors_modules(job.owner).filter(
        module_path=module, project=project,
    ).exists()):
        raise JobExecutionFailure("Project access is required.", "PROJECT_ROLE_REQUIRED")


def execute_doors_job(job):
    """Execute one catalogued DOORS job inside the supervised Windows worker."""

    if not has_doors_target():
        raise JobExecutionFailure(
            "DOORS worker execution is not configured.",
            "DOORS_NOT_CONFIGURED",
        )
    task = DOORS_TASKS.get(job.kind)
    if task is None:
        raise JobExecutionFailure("Unsupported DOORS job.", "DOORS_JOB_UNSUPPORTED")

    input_path = materialize_job_input(job)
    output_path = temporary_output(".json")
    result_ready = False
    try:
        try:
            _check_read_access(job, input_path)
            if job.kind == "doors.check_module_quality":
                metadata = task(
                    input_path, output_path,
                    progress=lambda value, message: update_progress(job.id, value, message),
                )
            else:
                metadata = task(input_path, output_path)
        except worker_tasks.WorkerTaskPayloadError as error:
            raise JobExecutionFailure(
                "DOORS automation input is invalid.",
                "DOORS_INPUT_INVALID",
            ) from error
        except DoorsConnectionError as error:
            # Connection/probe failures happen before any business DXL is sent.
            raise connection_failure(error) from None
        except DoorsError as error:
            rejected_before_write = isinstance(error, DoorsOperationError) and error.code in PRE_WRITE_ERRORS
            if job.reconcile_on_lease_loss and not rejected_before_write:
                raise JobExecutionUncertain() from error
            # Upstream detail may contain module paths or data. Expose only a
            # code produced by our fixed builders, never arbitrary DXL text.
            code = error.code
            if isinstance(error, DoorsOperationError):
                code = SAFE_OPERATION_CODES.get(code, "DOORS_OPERATION_FAILED")
            message = OPERATION_FAILURE_MESSAGES.get(
                code,
                "The DOORS operation could not be completed. Check the DOORS client and module access.",
            )
            if isinstance(error, DoorsDxlError):
                message = error.public_message
            if code == "DOORS_MODULE_ALREADY_OPEN" and job.kind == "doors.link_requirements":
                message = "Close the source module in the desktop client before submitting a link operation."
            raise JobExecutionFailure(
                message,
                code,
                True,
            ) from None
        if metadata.get("sha256_required") is not True:
            raise JobExecutionFailure(
                "DOORS produced an invalid result.",
                "DOORS_OUTPUT_INVALID",
            )
        _check_read_access(job, input_path)
        result_ready = True
        return JobExecutionResult(
            output_path,
            str(metadata.get("filename") or "doors-result.json"),
            metadata.get("message") or "DOORS operation completed.",
        )
    finally:
        remove_temporary_artifact(input_path)
        if not result_ready:
            remove_temporary_artifact(output_path)


SAFE_OPERATION_CODES = {
    code: "DOORS_" + code for code in (
        "OPEN_MODULE", "OPEN_MODULE_EDIT", "OPEN_REFERENCE_MODULE", "OPEN_TARGET_MODULE",
        "OBJECT_NOT_FOUND", "ATTRIBUTE_NOT_FOUND", "ATTRIBUTE_AMBIGUOUS", "MODULE_ALREADY_OPEN",
        "READ_ATTRIBUTE", "ATTRIBUTE_LIMIT", "SET_ATTRIBUTE", "SAVE_MODULE", "CREATE_OBJECT", "AMBIGUOUS_TARGET",
        "BASE_OBJECT_NOT_FOUND", "REFERENCE_OBJECT_LIMIT", "LINK_CANDIDATE_LIMIT", "TARGET_OBJECT_LIMIT",
        "READ_MODULE", "BASELINE_LIMIT", "BASELINE_NOT_FOUND", "BASELINE_AMBIGUOUS", "SNAPSHOT_LIMIT",
        "READ_LIMIT", "READ_LINK", "READ_CATALOG",
    )
}

OPERATION_FAILURE_MESSAGES = {
    "DOORS_ATTRIBUTE_LIMIT": "The module has more than 1000 object attributes. Use manual mapping.",
    "DOORS_OPEN_MODULE": "Module not found or no read access. Check the module path and read permission.",
    "DOORS_OPEN_MODULE_EDIT": "The module could not be opened for editing. Check modify permission and module locks.",
    "DOORS_MODULE_ALREADY_OPEN": "The module is already open in edit or shared mode. Save and close it before submitting a write.",
    "DOORS_OBJECT_NOT_FOUND": "The requested object was not found in the module.",
    "DOORS_BASE_OBJECT_NOT_FOUND": "The relative object was not found in the module.",
    "DOORS_ATTRIBUTE_NOT_FOUND": "The requested attribute was not found in the module.",
    "DOORS_BASELINE_LIMIT": "The module has too many baselines to list safely.",
    "DOORS_BASELINE_NOT_FOUND": "A selected baseline is missing or unreadable. Reload the baseline list.",
    "DOORS_BASELINE_AMBIGUOUS": "A selected baseline does not identify a single version.",
    "DOORS_SNAPSHOT_LIMIT": "A baseline exceeds the comparison limit. No partial comparison was published.",
    "DOORS_READ_MODULE": "The module could not be read completely. Check read permissions and try again.",
    "DOORS_READ_LIMIT": "The DOORS read limit was exceeded. No partial result was published.",
    "DOORS_READ_LINK": "A linked module could not be read.",
    "DOORS_READ_CATALOG": "The DOORS hierarchy could not be read.",
}

PRE_WRITE_ERRORS = frozenset({
    "MODULE_ALREADY_OPEN", "OPEN_MODULE_EDIT", "OPEN_REFERENCE_MODULE", "OPEN_TARGET_MODULE",
    "OBJECT_NOT_FOUND", "BASE_OBJECT_NOT_FOUND", "ATTRIBUTE_NOT_FOUND", "AMBIGUOUS_TARGET",
    "REFERENCE_OBJECT_LIMIT", "LINK_CANDIDATE_LIMIT", "TARGET_OBJECT_LIMIT", "LINK_KEY_LIMIT",
})

CONNECTION_FAILURES = {
    "DOORS_COM_DEPENDENCY_UNAVAILABLE": (
        "The Windows COM dependency is unavailable. Reinstall the locked Windows dependencies."
    ),
    "DOORS_CONFIG_INVALID": "DOORS settings are invalid. Check the client configuration.",
    "DOORS_CONNECTION_FAILED": "Cannot connect to DOORS. Check the Windows desktop session, client installation and login.",
    "DOORS_PLATFORM_UNSUPPORTED": "DOORS requires a worker running in an interactive Windows user session.",
    "DOORS_DEPENDENCY_UNAVAILABLE": "DOORS Windows dependencies could not be loaded. Repair pywin32 in the worker's Python environment and restart AW Center.",
    "DOORS_COM_INITIALIZATION_FAILED": "Windows COM could not be initialized. Restart AW Center in the DOORS user's desktop session.",
    "DOORS_PROCESS_INSPECTION_FAILED": "Windows process inspection failed. Check the worker's desktop session and process query permissions.",
    "DOORS_CLIENT_NOT_RUNNING": "No DOORS client is running and automatic startup is disabled. Open DOORS or enable DOORS_AUTO_START_CLIENT.",
    "DOORS_CLIENT_START_FAILED": "DOORS could not be started. Check any startup errors or open the client manually.",
    "DOORS_EXECUTABLE_UNAVAILABLE": "DOORS executable was not found. Check DOORS_EXECUTABLE and DOORS_OLE_PROG_ID.",
    "DOORS_PROCESS_INSPECTOR_UNAVAILABLE": (
        "The Windows WMI dependency is unavailable. Reinstall the locked Windows dependencies."
    ),
    "DOORS_STARTUP_TIMEOUT": "DOORS did not become ready. Check login, database, license and open dialogs.",
    "DOORS_OLE_UNAVAILABLE": "The DOORS client is running, but its OLE interface could not be reached. Check its Windows session and OLE registration.",
    "DOORS_STARTUP_MEMORY_ERROR": "DOORS reported a memory error while starting. Check the desktop dialog, restart DOORS and submit again.",
    "DOORS_MULTIPLE_CLIENTS": "Multiple DOORS clients are open. Keep one client in the worker's Windows session.",
}
