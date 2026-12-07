"""Resolve the installed desktop client without starting a COM-owned lifetime."""

import os
import re
import time
from pathlib import Path

from .exceptions import DoorsConnectionError

MEMORY_ERROR = re.compile(
    r"\b(?:out of memory|not enough memory|insufficient memory|memory (?:is )?exhausted|"
    r"memory error|memory allocation (?:error|failed|failure)|memory access violation|"
    r"(?:failed|unable) to allocate memory|bellek hatası|yetersiz bellek)\b",
    re.IGNORECASE,
)


def has_startup_dialog(process_id: int) -> bool:
    """Defer OLE while a native dialog is open in the DOORS desktop process."""
    try:
        import win32con
        import win32gui
        import win32process
        from pywintypes import error as window_error
    except (ImportError, OSError):
        raise DoorsConnectionError(
            "pywin32 is required for DOORS desktop inspection.", "DOORS_DEPENDENCY_UNAVAILABLE"
        ) from None

    dialogs = []

    def collect_dialog(hwnd, _):
        try:
            if (
                win32gui.IsWindowVisible(hwnd)
                and win32process.GetWindowThreadProcessId(hwnd)[1] == process_id
                and win32gui.GetClassName(hwnd) == "#32770"
            ):
                dialogs.append(hwnd)
        except window_error:
            pass  # The window may have closed since enumeration began.
        return True

    win32gui.EnumWindows(collect_dialog, None)
    text_deadline = time.monotonic() + 0.25

    def read_label(hwnd, labels):
        if time.monotonic() >= text_deadline:
            return True
        try:
            if win32gui.GetClassName(hwnd) != "Static":
                return True
            # GetWindowText cannot read controls in another process. Limit both
            # the time and size of WM_GETTEXT for a potentially unresponsive GUI.
            buffer = bytearray(2048)
            _, length = win32gui.SendMessageTimeout(
                hwnd, win32con.WM_GETTEXT, len(buffer) // 2, buffer, win32con.SMTO_ABORTIFHUNG, 50
            )
            labels.append(bytes(buffer[:length * 2]).decode("utf-16-le", errors="replace"))
        except window_error:
            pass
        return True

    for dialog in dialogs:
        labels = []
        try:
            labels.append(win32gui.GetWindowText(dialog))
            win32gui.EnumChildWindows(dialog, read_label, labels)
        except window_error:
            pass
        if MEMORY_ERROR.search(" ".join(labels)):
            raise DoorsConnectionError(
                "DOORS reported a memory error during startup.", "DOORS_STARTUP_MEMORY_ERROR"
            )
    return bool(dialogs)


def registered_executable(program_id: str) -> Path:
    """Resolve a ProgID's local COM server in either Windows registry view.

    Only its executable is used; registry command arguments are never replayed.
    A normally launched GUI stays open when disposable worker proxies are released.
    """
    try:
        import winreg
    except ImportError:
        raise DoorsConnectionError("DOORS client discovery requires Windows.") from None
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(
                winreg.HKEY_CLASSES_ROOT, program_id + r"\CLSID", 0, winreg.KEY_READ | view
            ) as key:
                class_id = winreg.QueryValueEx(key, None)[0]
            with winreg.OpenKey(
                winreg.HKEY_CLASSES_ROOT, rf"CLSID\{class_id}\LocalServer32",
                0, winreg.KEY_READ | view,
            ) as key:
                command = winreg.QueryValueEx(key, None)[0]
            executable = parse_server_executable(os.path.expandvars(command))
            if executable.is_file():
                return executable
        except (OSError, ValueError, TypeError):
            continue
    raise DoorsConnectionError(
        "DOORS executable could not be resolved. Check DOORS_OLE_PROG_ID or set DOORS_EXECUTABLE.",
        "DOORS_EXECUTABLE_UNAVAILABLE",
    )


def parse_server_executable(command: str) -> Path:
    """Extract quoted or legacy unquoted LocalServer32 executable paths."""
    match = re.match(r'^\s*(?:"([^"]+\.exe)"|(.+?\.exe))(?=\s|$)', command, re.IGNORECASE)
    if match is None:
        raise ValueError("Invalid DOORS COM server registration.")
    return Path(match.group(1) or match.group(2))
