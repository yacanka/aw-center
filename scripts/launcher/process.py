"""Safe subprocess execution and foreground process supervision."""

from __future__ import annotations

import os
import queue
import shlex
import shutil
import signal
import sys
import subprocess
import time
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Sequence

from .model import LauncherError

Command = Sequence[str | Path]
_control = threading.local()


class OperationCancelled(LauncherError):
    """An explicit desktop stop request reached a safe cancellation boundary."""


@contextmanager
def operation_control(stop_event, *, hide_server_window=False):
    """Enable cooperative cancellation inside an already contained GUI worker."""
    previous = getattr(_control, "stop", None)
    previous_hidden = getattr(_control, "hide_server_window", False)
    _control.hide_server_window = hide_server_window
    _control.stop = stop_event
    try:
        yield
    finally:
        _control.stop = previous
        _control.hide_server_window = previous_hidden


def check_cancelled() -> None:
    stop = getattr(_control, "stop", None)
    if stop is not None and stop.is_set():
        raise OperationCancelled("İşlem durduruldu; tamamlanan adımlar korunuyor.")


@contextmanager
def server_console():
    """Give one Windows server lifecycle visible output at its first child start.

    Preparation and controlled helper commands keep their hidden execution
    policy. The Manager's private stdin and saved JSON output channel remain
    independent of the server console, and all children retain Job ownership.
    """
    if (os.name != 'nt' or getattr(_control, 'hide_server_window', False) or
            getattr(_control, 'server_console', None) is not None):
        yield
        return
    previous_output = getattr(_control, 'server_output', None)
    try:
        with ExitStack() as scope:
            _control.server_console = scope
            _control.server_output = None
            yield
    finally:
        _control.server_console = None
        _control.server_output = previous_output


def _server_console_output():
    scope = getattr(_control, 'server_console', None)
    if scope is None:
        return None
    if _control.server_output is None:
        _control.server_output = scope.enter_context(_windows_server_console())
    return _control.server_output


@contextmanager
def _windows_server_console():
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetConsoleWindow.restype = wintypes.HWND
    kernel.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel.GetStdHandle.restype = wintypes.HANDLE
    kernel.SetStdHandle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
    kernel.SetStdHandle.restype = wintypes.BOOL
    kernel.AllocConsole.restype = wintypes.BOOL
    kernel.FreeConsole.restype = wintypes.BOOL
    kernel.GetConsoleOutputCP.restype = wintypes.UINT
    kernel.SetConsoleOutputCP.argtypes = [wintypes.UINT]
    kernel.SetConsoleOutputCP.restype = wintypes.BOOL
    attached = bool(kernel.GetConsoleWindow())
    if attached and getattr(_control, 'stop', None) is None:
        yield (sys.stdout, sys.stderr)  # Preserve redirected output of CLI callers too.
        return
    handles = {number & 0xffffffff: kernel.GetStdHandle(number & 0xffffffff) for number in (-10, -11, -12)}
    previous = (sys.stdout, sys.stderr)
    stream, owned, code_page = None, False, None
    try:
        try:
            if not attached:
                if not kernel.AllocConsole():
                    raise LauncherError('Sunucu terminali açılamadı.')
                owned = True
                # AllocConsole can replace standard input. Restore the original
                # private control pipe before any child or further GUI input.
                if not kernel.SetStdHandle(-10 & 0xffffffff, handles[-10 & 0xffffffff]):
                    raise LauncherError('Sunucu terminalinin kontrol kanalı korunamadı.')
            code_page = kernel.GetConsoleOutputCP()
            if not code_page or not kernel.SetConsoleOutputCP(65001):
                raise LauncherError('Sunucu terminalinin UTF-8 çıktısı ayarlanamadı.')
            stream = open('CONOUT$', 'w', encoding='utf-8', buffering=1)
            output = msvcrt.get_osfhandle(stream.fileno())
            for number in (-11, -12):
                if not kernel.SetStdHandle(number & 0xffffffff, output):
                    raise LauncherError('Sunucu terminali çıktısı bağlanamadı.')
        except OSError:
            raise LauncherError('Sunucu terminali açılamadı veya çıktısı bağlanamadı.') from None
        sys.stdout = sys.stderr = stream
        yield (stream, stream)
    finally:
        sys.stdout, sys.stderr = previous
        for number, handle in handles.items():
            kernel.SetStdHandle(number, handle)
        if code_page:
            kernel.SetConsoleOutputCP(code_page)
        try:
            if stream is not None:
                stream.close()
        finally:
            if owned:
                kernel.FreeConsole()


def controlled_run(command, *, safe_boundary=False, on_output=None, **kwargs):
    """Like subprocess.run; GUI package steps can stop and reap their children.

    Migration commands finish before observing cancellation. The worker's outer
    Job Object remains the containment boundary even if a leader exits early.
    Callers without live output or a manager context retain subprocess.run semantics.
    """
    if getattr(_control, "stop", None) is None and on_output is None:
        return subprocess.run(command, **kwargs)
    if on_output is not None and (not kwargs.get("capture_output") or not kwargs.get("text") or "input" in kwargs):
        raise ValueError("Live output requires text capture without stdin input")
    check_cancelled()
    timeout = kwargs.pop("timeout", None)
    check = kwargs.pop("check", False)
    payload = kwargs.pop("input", None)
    if payload is not None:
        kwargs["stdin"] = subprocess.PIPE
    # The Manager control reader holds a pending read on its IPC pipe. Letting
    # Python children inherit it can deadlock Windows stdio initialization.
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    if kwargs.pop("capture_output", False):
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    kwargs.setdefault("stdout", subprocess.DEVNULL)
    kwargs.setdefault("stderr", subprocess.DEVNULL)
    if os.name == "nt":
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    child = _controlled_windows(command, kwargs) if os.name == 'nt' else subprocess.Popen(command, **kwargs)
    if os.name != "nt":
        child._launcher_group = child.pid
    deadline = time.monotonic() + timeout if timeout is not None else None
    try:
        if on_output is not None:
            output, errors = _live_output(child, command, on_output, deadline, timeout, safe_boundary)
            check_cancelled()
            result = subprocess.CompletedProcess(command, child.returncode, output, errors)
            if check:
                result.check_returncode()
            return result
        while True:
            if not safe_boundary:
                check_cancelled()
            remaining = deadline - time.monotonic() if deadline is not None else 0.2
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                output, errors = child.communicate(input=payload, timeout=min(0.2, remaining))
                break
            except subprocess.TimeoutExpired:
                payload = None
        check_cancelled()
        result = subprocess.CompletedProcess(command, child.returncode, output, errors)
        if check:
            result.check_returncode()
        return result
    finally:
        # Also reap descendants after a command error, timeout, or cancellation.
        try:
            terminate([child])
        finally:
            for stream in (child.stdin, child.stdout, child.stderr):
                if stream is not None:
                    stream.close()


def _live_output(child, command, report, deadline, timeout, safe_boundary):
    """Drain both pipes on Windows too; invoke callbacks on the operation thread.

    Bounded reads/queue prevent a noisy child from starving cancellation. Keep
    captured diagnostics private and publish only complete, bounded lines.
    """
    events = queue.Queue(maxsize=128)
    stopped = threading.Event()

    def enqueue(event):
        while not stopped.is_set():
            try:
                events.put(event, timeout=.1)
                return
            except queue.Full:
                continue

    def read_pipe(index, stream):
        try:
            while not stopped.is_set():
                line = stream.readline(8192)
                if not line:
                    break
                enqueue((index, line))
        except (OSError, UnicodeError) as error:
            enqueue((index, error))
        finally:
            enqueue((index, None))

    readers = [threading.Thread(target=read_pipe, args=(index, stream), daemon=True)
               for index, stream in enumerate((child.stdout, child.stderr))]
    for reader in readers:
        reader.start()
    captured = [[], []]
    partial = [False, False]
    ended = 0
    try:
        while ended < 2 or child.poll() is None:
            if not safe_boundary:
                check_cancelled()
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                index, line = events.get(timeout=.1)
            except queue.Empty:
                continue
            if line is None:
                ended += 1
                continue
            if isinstance(line, Exception):
                raise line
            captured[index].append(line)
            if not partial[index] and len(line) < 8192:
                report(line.rstrip('\r\n'))
            partial[index] = not line.endswith(('\n', '\r'))
        return tuple(''.join(parts) for parts in captured)
    finally:
        stopped.set()
        terminate([child])
        for reader in readers:
            reader.join()


def _controlled_windows(command, kwargs):
    """A separate inherited gate keeps stdin payloads and EOF semantics intact."""
    import msvcrt
    from .windows_job import WindowsJob
    reader, writer = os.pipe()
    child = None
    try:
        handle = msvcrt.get_osfhandle(reader)
        os.set_handle_inheritable(handle, True)
        startup = kwargs.pop('startupinfo', None) or subprocess.STARTUPINFO()
        startup.lpAttributeList = {'handle_list': [handle]}
        prefix = ([sys.executable, '--manager-command-gate'] if getattr(sys, 'frozen', False) else
                  [sys.executable, str(Path(__file__).with_name('child_bootstrap.py')), '--gate-handle'])
        child = subprocess.Popen([*prefix, str(handle), *map(str, command)],
                                 startupinfo=startup, close_fds=True, **kwargs)
        child._launcher_job = WindowsJob(child._handle)
        os.write(writer, b'go\n')
        return child
    except BaseException:
        if child is not None:
            terminate([child])
        raise
    finally:
        os.close(reader)
        os.close(writer)


def npm_command() -> list[str]:
    """Managed runs bypass CMD parsing entirely, including paths containing '&'."""
    node, cli = os.environ.get("AWCENTER_MANAGED_NODE"), os.environ.get("AWCENTER_MANAGED_NPM_CLI")
    if node and cli:
        return [node, cli]
    return [required_tool("npm")]


def retired_teamcenter_environment() -> dict[str, str]:
    """Keep legacy service accounts and cookies out of all child processes."""
    return {f"TEAMCENTER_{key}": "" for key in (
        "AUTH_MODE", "USERNAME", "PASSWORD", "GROUP", "ROLE", "JSESSIONID", "XSRF_TOKEN", "CSRF_TOKEN",
    )}


def non_notification_environment() -> dict[str, str]:
    """Explicit empties also block dotenv/shared-credential fallback in Django."""
    return {"AWCENTER_MAIL_TRANSPORT": "disabled", "EMAIL_HOST_USER": "", "EMAIL_HOST_PASSWORD": ""}


@contextmanager
def frontend_environment(protect: bool):
    """The frontend needs tool paths, never private Django configuration."""
    if not protect:
        yield
        return
    from .installation_profiles import RELEVANT_KEYS, RELEVANT_PREFIXES
    removed = {key: value for key, value in os.environ.items()
               if key in RELEVANT_KEYS or key.startswith(RELEVANT_PREFIXES) or key.startswith("DJANGO_")}
    # The gate also needs Python in a frozen worker; all three are executable
    # pointers, while backend configuration and credentials stay removed.
    for key in ("AWCENTER_MANAGED_PYTHON", "AWCENTER_MANAGED_NODE", "AWCENTER_MANAGED_NPM_CLI"):
        removed.pop(key, None)
    try:
        for key in removed:
            os.environ.pop(key, None)
        yield
    finally:
        os.environ.update(removed)


def environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return the inherited environment with conservative Python defaults."""
    values = os.environ.copy()
    values.setdefault("PYTHONUTF8", "1")
    values.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
    if extra:
        values.update({key: str(value) for key, value in extra.items()})
    for key in retired_teamcenter_environment():
        if key in values:
            values[key] = ""
    return values


def required_tool(name: str) -> str:
    """Resolve a tool from PATH or fail with an actionable message."""
    candidates = (f"{name}.cmd", f"{name}.exe", name) if os.name == "nt" else (name,)
    for candidate in candidates:
        if executable := shutil.which(candidate):
            return executable
    raise LauncherError(f"required tool is not available on PATH: {name}")


def display(command: Command) -> str:
    """Format an argument vector without invoking a shell."""
    return shlex.join(str(part) for part in command)


def run(
    command: Command,
    cwd: Path,
    *,
    extra_env: dict[str, str] | None = None,
    capture: bool = False,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one command and raise a concise error when it fails."""
    print(f"[run] {display(command)}\n      cwd: {cwd}", flush=True)
    completed = controlled_run(
        [str(part) for part in command],
        cwd=cwd,
        env=environment(extra_env),
        check=False,
        capture_output=capture,
        text=True,
        safe_boundary=any(str(part) == "migrate" for part in command),
        **({'timeout': timeout} if timeout is not None else {}),
    )
    if completed.returncode:
        raise command_error(command, completed, capture)
    return completed


def command_error(
    command: Command, completed: subprocess.CompletedProcess[str], captured: bool
) -> LauncherError:
    """Build one concise subprocess failure."""
    detail = completed.stderr.strip() if captured else ""
    suffix = f"\n{detail}" if detail else ""
    return LauncherError(f"command failed ({completed.returncode}): {display(command)}{suffix}")


def start(command: Command, cwd: Path, *, extra_env: dict[str, str] | None = None) -> subprocess.Popen:
    """Start one foreground child process with inherited output."""
    if os.name == 'nt':
        _server_console_output()
    print(f"[start] {display(command)}\n        cwd: {cwd}", flush=True)
    if os.name == "nt":
        return _start_windows(command, cwd, extra_env)
    process = subprocess.Popen(
        [str(part) for part in command],
        cwd=cwd,
        env=environment(extra_env),
        start_new_session=True,
        **({"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL} if getattr(_control, "stop", None) is not None else {}),
    )
    process._launcher_group = process.pid
    return process


def _start_windows(command, cwd, extra_env):
    from .windows_job import WindowsJob

    output = _server_console_output()
    values = environment(extra_env)
    # The gate prevents the command spawning descendants before containment exists.
    python = (values.get("AWCENTER_MANAGED_PYTHON") if getattr(sys, "frozen", False) else
              values.get("AWCENTER_MANAGED_PYTHON", sys.executable) if output is not None else sys.executable)
    if not python:
        raise LauncherError("Managed Python yolu eksik; kurulum kontrolünü çalıştırın.")
    process = subprocess.Popen(
        [python, str(Path(__file__).with_name("child_bootstrap.py")),
         *[str(part) for part in command]],
        cwd=cwd, env=values, stdin=subprocess.PIPE,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | (subprocess.CREATE_NO_WINDOW if
            output is None and (getattr(sys, "frozen", False) or getattr(_control, "stop", None) is not None) else 0),
        **({'stdout': output[0], 'stderr': output[1]} if output is not None else
           {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL} if getattr(_control, "stop", None) is not None else {}),
    )
    try:
        process._launcher_job = WindowsJob(process._handle)
        process.stdin.write(b"go\n")
        process.stdin.flush()
        process.stdin.close()
        return process
    except BaseException:
        try:
            process.stdin.close()
        finally:
            terminate([process])
        raise


@contextmanager
def starting_processes():
    """Release partially started children when startup fails or is interrupted."""

    processes = []
    try:
        yield processes
    except BaseException:
        terminate(processes)
        raise


def supervise(processes: list[subprocess.Popen], *, health=None) -> None:
    """Wait for child processes and stop siblings on exit or interruption."""
    try:
        check_cancelled()
        while all(process.poll() is None for process in processes):
            check_cancelled()
            if health is not None:
                health()
            time.sleep(0.25)
        failed = next(process for process in processes if process.poll() is not None)
        raise LauncherError(f"server process exited with code {failed.returncode}")
    except KeyboardInterrupt:
        print("\nStopping servers...")
    finally:
        terminate(processes)


def terminate(processes: Sequence[subprocess.Popen]) -> None:
    """Stop owned trees, including descendants whose original parent exited."""
    for process in processes:
        # Reap exited leaders first: macOS rejects signalling zombie-only groups.
        process.poll()
        job = getattr(process, "_launcher_job", None)
        group = getattr(process, "_launcher_group", None)
        if job is not None:
            job.terminate()
        elif group is not None:
            _signal_group(group, signal.SIGTERM)
        elif process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
    # Give worker shutdown time to close its independently isolated executor tree.
    deadline = time.monotonic() + 30
    for process in processes:
        job = getattr(process, "_launcher_job", None)
        if job is not None:
            try:
                job.wait_for_exit(max(0, deadline - time.monotonic()))
            finally:
                job.close()  # Kill-on-close remains the fallback for the entire tree.
                process._launcher_job = None
        if process.poll() is None:
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
        group = getattr(process, "_launcher_group", None)
        if group is not None:
            _signal_group(group, signal.SIGKILL)
            process._launcher_group = None
        if process.poll() is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        process.wait(timeout=5)


def _signal_group(group, value):
    try:
        os.killpg(group, value)
    except ProcessLookupError:
        pass
