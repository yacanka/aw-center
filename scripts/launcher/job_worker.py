"""Optional durable job worker discovery for Django launch workflows."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .model import Project
from .process import non_notification_environment, start, starting_processes

WORKER_COMMAND_PATH = "jobs/management/commands/run_job_worker.py"
NOTIFICATION_COMMAND_PATH = (
    "compliance/management/commands/run_compdoc_notification_worker.py"
)
CLEANUP_COMMAND_PATH = "jobs/management/commands/run_job_cleanup_worker.py"
NOTIFICATION_READY_MARKER = "notification-ready"
NOTIFICATION_HEARTBEAT_MARKER = "notification"


def worker_has_startup_marker(directory: Path, name: str) -> bool:
    """Accept the legacy notification heartbeat when running older sources."""
    if name == NOTIFICATION_HEARTBEAT_MARKER and (directory / NOTIFICATION_READY_MARKER).is_file():
        return True
    return (directory / name).is_file()


def start_job_workers(
    project: Project,
    extra_env: dict[str, str],
    *,
    include_doors_if_enabled: bool = False,
    heartbeat_dir: Path | None = None,
    protect_credentials: bool = False,
    isolate_integrations: bool = False,
) -> list[subprocess.Popen]:
    """Start the repository's durable worker when its command is available."""

    with starting_processes() as workers:
        auxiliary_env = {**extra_env, "NUMARATOR_API_KEY": ""}
        if isolate_integrations:
            # Notification and cleanup do not authenticate to vendor services.
            # Explicit empties suppress both inherited and dotenv fallbacks.
            if extra_env.get("AWCENTER_MAIL_TRANSPORT") == "django":
                auxiliary_env["EMAIL_HOST_USER"] = extra_env.get("EMAIL_HOST_USER") or extra_env.get("AWCENTER_USERNAME", "")
                auxiliary_env["EMAIL_HOST_PASSWORD"] = extra_env.get("EMAIL_HOST_PASSWORD") or extra_env.get("AWCENTER_PASSWORD", "")
            for key in ("AWCENTER_USERNAME", "AWCENTER_PASSWORD", "AI_API_TOKEN",
                        "DOORS_USERNAME", "DOORS_PASSWORD", "DOCPROOF_USERNAME", "DOCPROOF_PASSWORD",
                        "TEAMCENTER_USERNAME", "TEAMCENTER_PASSWORD", "TEAMCENTER_JSESSIONID",
                        "TEAMCENTER_XSRF_TOKEN", "JIRA_SESSION_ENCRYPTION_KEY",
                        "DOORS_EXECUTABLE", "DOORS_DATABASE", "DOCPROOF_URL",
                        "TEAMCENTER_BASE_URL", "JIRA_URL", "NUMARATOR_BASE_URL"):
                auxiliary_env[key] = ""
        if (project.backend / WORKER_COMMAND_PATH).is_file():
            command = [project.python, "manage.py", "run_job_worker", "--poll-interval", "1"]
            if include_doors_if_enabled:
                command.append("--include-doors-if-enabled")
            if heartbeat_dir is not None:
                command += ["--heartbeat-file", str(heartbeat_dir / "job")]
            worker_env = {**extra_env, **non_notification_environment()} if protect_credentials else extra_env
            workers.append(start(command, project.backend, extra_env=worker_env))
        if (project.backend / NOTIFICATION_COMMAND_PATH).is_file():
            command = [project.python, "manage.py", "run_compdoc_notification_worker"]
            notification_env = auxiliary_env
            if heartbeat_dir is not None:
                command += ["--heartbeat-file", str(heartbeat_dir / NOTIFICATION_HEARTBEAT_MARKER)]
                notification_env = {
                    **auxiliary_env,
                    "AWCENTER_NOTIFICATION_READY_FILE": str(heartbeat_dir / NOTIFICATION_READY_MARKER),
                }
            workers.append(start(command, project.backend, extra_env=notification_env))
        if (project.backend / CLEANUP_COMMAND_PATH).is_file():
            command = [
                project.python,
                "manage.py",
                "run_job_cleanup_worker",
                "--poll-interval",
                "300",
            ]
            if heartbeat_dir is not None:
                command += ["--heartbeat-file", str(heartbeat_dir / "cleanup")]
            cleanup_env = {**auxiliary_env, **non_notification_environment()} if protect_credentials else auxiliary_env
            workers.append(start(command, project.backend, extra_env=cleanup_env))
    return workers
