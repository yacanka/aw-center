"""Bounded Windows OLE transport for DOORS."""

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from functools import cached_property
from uuid import uuid4

from .config import RESULT_MODE_APPLICATION, DoorsClientConfig
from .exceptions import DoorsConnectionError, DoorsDxlCheckError, DoorsDxlError
from .escape import dxl_quote
from .ole_reference import desktop_environment, offer_application, retained_application
from .startup import has_startup_dialog, registered_application, registered_executable

CONNECTION_LOCK = threading.Lock()
APPLICATION_RESULT_PREFIX = "AW_DOORS_RESULT|"
FILE_RESULT_PREFIXES = ("AW_DOORS_OK|", "AW_DOORS_ERR|")


@dataclass(frozen=True, slots=True)
class DxlExecution:
    """Represent the line-oriented result of one DXL run."""

    status: str
    lines: tuple[str, ...]


class DoorsOleTransport:
    """Execute DXL through an active IBM Rational DOORS OLE client."""

    def __init__(self, config: DoorsClientConfig) -> None:
        self.config = config
        self.application = None

    @cached_property
    def executable(self) -> Path:
        """Allow ProgID-only configuration while retaining explicit path overrides."""
        return self.config.executable if self.config.executable_path else registered_executable(
            self.config.ole_program_id
        )

    def connect(self) -> "DoorsOleTransport":
        """Wait for the desktop client prepared by the Windows worker."""
        automation = self.load_automation()
        with CONNECTION_LOCK:
            self.application = self.wait_for_application(automation)
        return self

    def start_if_missing(self) -> None:
        """Launch only from the long-lived worker and only in an empty session."""
        with CONNECTION_LOCK:
            if self.is_client_running():
                return
            if not self.config.auto_start_client:
                raise DoorsConnectionError(
                    "An authenticated DOORS desktop client is required.", "DOORS_CLIENT_NOT_RUNNING"
                )
            self.start_client()

    @staticmethod
    def load_automation():
        """Load the Windows-only COM automation dependency."""
        try:
            import win32com.client
        except (ImportError, OSError):
            raise DoorsConnectionError(
                "pywin32 is required for DOORS OLE automation.", "DOORS_DEPENDENCY_UNAVAILABLE"
            ) from None
        return win32com.client

    def get_active_application(self, automation):
        """Look up the registered application without activating a COM server."""
        try:
            return automation.GetActiveObject(self.config.ole_program_id)
        except Exception:
            # Some DOORS installations expose a class moniker in the ROT
            # without registering it in the form GetActiveObject expects.
            return registered_application(automation, self.config.ole_program_id)

    def is_client_running(self) -> bool:
        """Return whether the configured DOORS executable is running."""
        return self.client_process_id() is not None

    def client_process_id(self) -> int | None:
        """Return the sole DOORS process in this Windows session, if any."""
        process_name = self.executable.name.casefold()
        try:
            # Process discovery must not require a working WMI service/type library
            # before we can even try the independent DOORS OLE server.
            inspector = self.load_process_inspector()
            session_id = inspector.ProcessIdToSessionId(os.getpid())
            processes = inspector.WTSEnumerateProcesses()
            matches = [
                process_id for process_session, process_id, name, _sid in processes
                if process_session == session_id and str(name).casefold() == process_name
            ]
            if len(matches) > 1:
                raise DoorsConnectionError(
                    "Multiple DOORS clients are open in this Windows session. Keep one client open.",
                    "DOORS_MULTIPLE_CLIENTS",
                )
            return matches[0] if matches else None
        except DoorsConnectionError:
            raise
        except Exception:
            raise DoorsConnectionError(
                "Unable to inspect running DOORS processes.", "DOORS_PROCESS_INSPECTION_FAILED"
            ) from None

    @staticmethod
    def load_process_inspector():
        """Load the Windows process inspector used to prevent duplicate clients."""
        try:
            import win32ts
        except (ImportError, OSError):
            raise DoorsConnectionError(
                "pywin32 is required for DOORS process inspection.", "DOORS_DEPENDENCY_UNAVAILABLE"
            ) from None
        return win32ts

    def start_client(self) -> None:
        """Start the configured executable without shell interpolation."""
        if not self.executable.is_file():
            raise DoorsConnectionError(
                "The configured DOORS executable does not exist.", "DOORS_EXECUTABLE_UNAVAILABLE"
            )
        try:
            # IBM's GUI startup switches perform login. Never log this argv or its
            # exception: it may contain a password. Do not use batch/automation mode.
            subprocess.Popen(
                self.start_command(), close_fds=True, env=desktop_environment(),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
        except OSError:
            raise DoorsConnectionError(
                "The DOORS desktop client could not be started.", "DOORS_CLIENT_START_FAILED"
            ) from None

    def start_command(self) -> list[str]:
        """Return shell-free DOORS startup arguments."""
        command = [str(self.executable)]
        if self.config.database:
            command.extend(["-d", self.config.database])
        if self.config.username:
            command.extend(["-u", self.config.username, "-P", self.config.password])
        return command

    def wait_for_application(self, automation):
        """Wait a bounded time for the DOORS OLE object."""
        deadline = time.monotonic() + self.config.startup_timeout_seconds
        observed_process = None
        awaiting_ole = False
        while time.monotonic() < deadline:
            process_id = self.client_process_id()
            if process_id is None:
                if observed_process is not None:
                    raise DoorsConnectionError(
                        "DOORS closed during startup.", "DOORS_CLIENT_START_FAILED"
                    )
                if not self.config.auto_start_client:
                    raise DoorsConnectionError(
                        "An authenticated DOORS desktop client is required.", "DOORS_CLIENT_NOT_RUNNING"
                    )
            else:
                observed_process = process_id
                awaiting_ole = not has_startup_dialog(process_id)
                if awaiting_ole:
                    application = self.get_active_application(automation)
                    if application is not None and self.application_ready(application):
                        offer_application(application, process_id, self.config.ole_program_id)
                        return application
                    retained = retained_application(process_id, self.config.ole_program_id)
                    awaiting_ole = application is None and retained is None
                    if retained is not None and self.application_ready(retained):
                        return retained
            time.sleep(0.5)
        if awaiting_ole:
            raise DoorsConnectionError(
                "DOORS is running, but its OLE interface could not be reached.", "DOORS_OLE_UNAVAILABLE"
            )
        raise DoorsConnectionError(
            "DOORS did not become ready before timeout. Check login, database, license and desktop dialogs.",
            "DOORS_STARTUP_TIMEOUT",
        )

    @staticmethod
    def application_ready(application) -> bool:
        """Probe authenticated DXL execution before sending any business operation."""
        marker = "AW_DOORS_READY|" + uuid4().hex
        try:
            application.Result = ""
            application.runStr(f"oleSetResult({dxl_quote(marker)})")
            return str(application.Result) == marker
        except Exception:
            return False

    def _check_dxl(self, dxl: str, deadline: float) -> None:
        """Check the exact wrapped script without running it or publishing compiler diagnostics."""
        token = uuid4().hex
        accepted = f"AW_DOORS_CHECK_OK|{token}"
        rejected = f"AW_DOORS_CHECK_FAILED|{token}"
        probe = f'''string awc_errors = checkDXL({dxl_quote(dxl)})
if (null awc_errors || awc_errors == "") {{
    oleSetResult("{accepted}")
}} else {{
    oleSetResult("{rejected}")
}}'''
        # As with the readiness probe, require a synchronous, correlated reply.
        # A missing reply must never authorize a write or start result polling.
        try:
            self.invoke(probe, token)
        except DoorsDxlError:
            raise DoorsDxlCheckError("DXL check failed.", reason="check_unconfirmed") from None
        status = self.read_status()
        if status == rejected:
            raise DoorsDxlCheckError("DXL syntax check failed.", reason="syntax_error")
        if status != accepted or time.monotonic() >= deadline:
            raise DoorsDxlCheckError("DXL check was not confirmed in time.", reason="check_unconfirmed")

    def run_dxl(
        self, dxl: str, result_file: Path | None, result_mode: str, result_token: str = "", *,
        check_syntax: bool = False,
    ) -> DxlExecution:
        """Run generated DXL and read its configured result transport."""
        if self.application is None:
            self.connect()
        deadline = time.monotonic() + self.config.run_timeout_seconds
        if check_syntax:
            self._check_dxl(dxl, deadline)
        correlation = str(result_file) if result_file else result_token or RESULT_MODE_APPLICATION
        self.invoke(dxl, correlation)
        if result_mode == RESULT_MODE_APPLICATION:
            return self.read_application_execution(deadline, result_token)
        return self.read_file_execution(result_file, deadline)

    def read_file_execution(self, result_file: Path | None, deadline=None) -> DxlExecution:
        """Wait for and read one bounded file-backed result."""
        if result_file is None:
            raise DoorsDxlError("A result file is required for file result mode.")
        expected = f"AW_DOORS_OK|{result_file}"
        status = self.wait_for_result(result_file, FILE_RESULT_PREFIXES, deadline)
        if status != expected:
            raise DoorsDxlError("DXL did not confirm completion of its result file.", reason="result_timeout")
        if not result_file.is_file():
            raise DoorsDxlError("DXL did not produce a result file.", reason="result_file_unavailable")
        return DxlExecution(status, self.read_result_lines(result_file))

    def read_application_execution(self, deadline=None, result_token="") -> DxlExecution:
        """Read a DXL payload returned through DOORS Application.Result."""
        prefix = APPLICATION_RESULT_PREFIX + (result_token + "|" if result_token else "")
        status = self.wait_for_result(None, (prefix,), deadline)
        if not status.startswith(prefix):
            raise DoorsDxlError("DXL did not set Application.Result before timeout.", reason="result_timeout")
        payload = status.removeprefix(prefix)
        return DxlExecution(status, self.decode_result_lines(payload.encode("utf-8")))

    def read_result_lines(self, result_file: Path) -> tuple[str, ...]:
        """Read a DXL result without exceeding its byte limit."""
        try:
            with result_file.open("rb") as result_stream:
                content = result_stream.read(self.config.max_result_bytes + 1)
        except OSError:
            raise DoorsDxlError("DXL result file could not be read.", reason="result_file_unavailable") from None
        return self.decode_result_lines(content)

    def decode_result_lines(self, content: bytes) -> tuple[str, ...]:
        """Decode a line result after enforcing the shared byte limit."""
        if len(content) > self.config.max_result_bytes:
            raise DoorsDxlError("DXL result exceeded the configured size limit.", reason="result_too_large")
        try:
            # Only LF delimits rows; splitlines also splits legitimate Unicode
            # separators inside attribute values, silently corrupting exports.
            return tuple(
                line.removesuffix("\r")
                for line in content.decode("utf-8-sig").rstrip("\r\n").split("\n")
            ) if content else ()
        except UnicodeError:
            raise DoorsDxlError("DXL returned an invalid UTF-8 result.", reason="invalid_encoding") from None

    def invoke(self, dxl: str, correlation: str) -> None:
        """Invoke OLE runStr with a non-secret correlation token."""
        try:
            self.application.Result = f"AW_DOORS_RUNNING|{correlation}"
            self.application.runStr(dxl)
        except Exception as error:
            raise DoorsDxlError("DOORS OLE runStr failed.", reason="ole_call_failed") from error

    def wait_for_result(self, result_file: Path | None, prefixes: tuple[str, ...], deadline=None) -> str:
        """Wait for the footer, never for a file opened before execution began."""
        if deadline is None:
            deadline = time.monotonic() + self.config.run_timeout_seconds
        # runStr can block until DXL finishes. Inspect its result even when it
        # consumed the polling budget; the worker still enforces the hard limit.
        while True:
            status = self.read_status()
            if result_file is not None and status == f"AW_DOORS_ERR|{result_file}":
                raise DoorsDxlError("DXL could not open its result file.", reason="result_file_unavailable")
            if status.startswith(prefixes) and (
                result_file is None or status == f"AW_DOORS_OK|{result_file}"
            ):
                return status
            if time.monotonic() >= deadline:
                return ""
            time.sleep(0.1)

    def read_status(self) -> str:
        """Read the current OLE result status safely."""
        try:
            return str(self.application.Result)
        except Exception:
            return ""
