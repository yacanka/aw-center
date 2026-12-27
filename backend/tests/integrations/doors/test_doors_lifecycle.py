"""Exercise desktop lifecycle and generated-result contracts without IBM DOORS."""

import json
import os
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings

from awcenter.job_executors import worker_job_timeout
from integrations.doors import builder_read, builder_write, checklist
from integrations.doors.builder_common import wrap_dxl
from integrations.doors.client import DoorsClient
from integrations.doors.config import RESULT_MODE_APPLICATION, RESULT_MODE_FILE, DoorsClientConfig
from integrations.doors.exceptions import DoorsConnectionError, DoorsDxlError
from integrations.doors.job_executor import CONNECTION_FAILURES, execute_doors_job
from integrations.doors.services import build_client_config, execute_with_client, initialized_com
from integrations.doors.startup import parse_server_executable, registered_application, registered_executable
from integrations.doors.transport import DoorsOleTransport, DxlExecution
from jobs.contracts import JobExecutionFailure, JobExecutionUncertain


class ReadyApplication:
    """Fake only OLE; execute the real connection and result-reading code."""

    def __init__(self):
        self.Result = ""
        self.scripts = []

    def runStr(self, script):
        self.scripts.append(script)
        if script.startswith("oleSetResult("):
            self.Result = json.loads(script[len("oleSetResult("):-1])


class DoorsDesktopLifecycleTests(SimpleTestCase):
    def test_prog_id_can_resolve_executable_without_explicit_path(self):
        with patch("integrations.doors.transport.registered_executable", return_value=Path("doors.exe")) as resolve:
            transport = DoorsOleTransport(DoorsClientConfig(ole_program_id="DOORS.Application.9"))
            self.assertEqual(transport.start_command(), ["doors.exe"])
            resolve.assert_called_once_with("DOORS.Application.9")

    def test_registry_resolution_checks_both_views_and_ignores_server_arguments(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "doors.exe"
            executable.touch()
            registry = Mock(KEY_READ=1, KEY_WOW64_64KEY=256, KEY_WOW64_32KEY=512)
            registry.OpenKey.side_effect = [OSError(), nullcontext("class"), nullcontext("server")]
            registry.QueryValueEx.side_effect = [("class-id", 1), (f'"{executable}" /automation', 1)]
            with patch.dict("sys.modules", {"winreg": registry}):
                self.assertEqual(registered_executable("DOORS.Application"), executable)
            self.assertEqual(registry.OpenKey.call_count, 3)

    def test_registry_parser_supports_paths_with_spaces_without_replaying_flags(self):
        for command in ('"C:\\Program Files\\IBM\\doors.exe" /automation', 'C:\\Program Files\\IBM\\doors.exe -x'):
            self.assertEqual(str(parse_server_executable(command)), r"C:\Program Files\IBM\doors.exe")
        with self.assertRaises(ValueError):
            parse_server_executable("not-an-executable")

    def test_starts_once_with_settings_credentials_and_keeps_desktop_open(self):
        credential = uuid4().hex
        application = ReadyApplication()
        automation = Mock()
        automation.GetActiveObject.side_effect = [RuntimeError(), application, application]
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "doors.exe"
            executable.touch()
            config = DoorsClientConfig(str(executable), username="automation", password=credential)
            transport = DoorsOleTransport(config)
            with (
                patch.object(transport, "load_automation", return_value=automation),
                patch.object(transport, "client_process_id", side_effect=[None, 41, 41, 41, 41]),
                patch("integrations.doors.transport.subprocess.Popen") as start,
                patch("integrations.doors.transport.has_startup_dialog", return_value=False),
                patch("integrations.doors.transport.time.sleep"),
            ):
                transport.start_if_missing()
                transport.connect()
                transport.application = None  # The disposable executor releases its proxy.
                transport.start_if_missing()
                transport.connect()
            start.assert_called_once()
            argv = start.call_args.args[0]
            self.assertEqual(argv[:3], [str(executable), "-u", "automation"])
            self.assertTrue(argv[-1] == credential)
            self.assertEqual(argv[-2], "-P")
            self.assertNotIn("-batch", argv)
            self.assertNotIn(credential, repr(config))
            self.assertEqual(len(application.scripts), 2)
            self.assertTrue(all(script.startswith("oleSetResult(") for script in application.scripts))
            start.return_value.terminate.assert_not_called()
            start.return_value.kill.assert_not_called()
            automation.Dispatch.assert_not_called()

    def test_disabled_auto_start_never_launches_missing_client(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe", auto_start_client=False))
        with (
            patch.object(transport, "load_automation"),
            patch.object(transport, "get_active_application", return_value=None),
            patch.object(transport, "client_process_id", return_value=None),
            patch("integrations.doors.transport.subprocess.Popen") as start,
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            transport.connect()
        self.assertEqual(raised.exception.code, "DOORS_CLIENT_NOT_RUNNING")
        start.assert_not_called()

    def test_process_inspection_failure_has_an_actionable_code(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        inspector = Mock()
        inspector.Win32_Process.side_effect = RuntimeError("private WMI detail")
        with (
            patch.object(transport, "load_process_inspector", return_value=lambda: inspector),
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            transport.is_client_running()
        self.assertEqual(raised.exception.code, "DOORS_PROCESS_INSPECTION_FAILED")
        self.assertTrue(raised.exception.__suppress_context__)

    def test_start_failure_does_not_expose_command_or_credentials(self):
        credential = uuid4().hex
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "doors.exe"
            executable.touch()
            transport = DoorsOleTransport(DoorsClientConfig(str(executable), username="automation", password=credential))
            with (
                patch("integrations.doors.transport.subprocess.Popen", side_effect=OSError(credential)),
                self.assertRaises(DoorsConnectionError) as raised,
            ):
                transport.start_client()
            self.assertNotIn(credential, str(raised.exception))
            self.assertEqual(raised.exception.code, "DOORS_CLIENT_START_FAILED")
            self.assertTrue(raised.exception.__suppress_context__)

    def test_invalid_configuration_is_rejected_before_client_start(self):
        for values in (
            {"ole_program_id": ""}, {"startup_timeout_seconds": float("nan")},
            {"run_timeout_seconds": 601}, {"result_mode": "unknown"},
            {"max_result_bytes": 0}, {"password": uuid4().hex},
        ):
            with self.assertRaises(ValueError):
                DoorsClientConfig(**values)

    def test_waits_for_authenticated_dxl_readiness_not_just_com_registration(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        application = ReadyApplication()
        with (
            patch.object(transport, "get_active_application", return_value=application),
            patch.object(transport, "application_ready", side_effect=[False, True]) as ready,
            patch.object(transport, "client_process_id", return_value=41),
            patch("integrations.doors.transport.has_startup_dialog", return_value=False),
            patch("integrations.doors.transport.time.sleep"),
        ):
            self.assertIs(transport.wait_for_application(Mock()), application)
        self.assertEqual(ready.call_count, 2)

    def test_process_without_rot_registration_is_polled_without_com_activation(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        application, duplicate = ReadyApplication(), ReadyApplication()
        automation = Mock()
        automation.GetActiveObject.side_effect = [RuntimeError("not registered"), application]
        automation.Dispatch.return_value = duplicate
        inspector = Mock()
        inspector.ProcessIdToSessionId.return_value = 4
        inspector.WTSEnumerateProcesses.return_value = ((4, 41, "doors.exe", None),)
        with (
            patch.object(transport, "load_automation", return_value=automation),
            patch.object(transport, "load_process_inspector", return_value=inspector),
            patch("integrations.doors.transport.has_startup_dialog", return_value=False),
            patch("integrations.doors.transport.time.sleep"),
        ):
            transport.connect()
        self.assertIs(transport.application, application)
        self.assertFalse(duplicate.scripts)
        automation.Dispatch.assert_not_called()

    def test_auto_started_client_connects_through_its_registered_com_moniker(self):
        application = ReadyApplication()
        automation = Mock()
        automation.GetActiveObject.side_effect = OSError("active object not registered")
        automation.Dispatch.return_value = application
        clsid = "{5B833C90-FC9E-11CE-9EFC-524153480001}"
        doors_moniker = Mock()
        doors_moniker.GetDisplayName.return_value = clsid.strip("{}").lower()
        unrelated_moniker = Mock()
        unrelated_moniker.GetDisplayName.return_value = f"C:/Temp/{clsid}.txt"
        registered_object = Mock()
        rot = Mock()
        rot.EnumRunning.return_value = [unrelated_moniker, doors_moniker]
        rot.GetObject.return_value = registered_object
        com = Mock(GetRunningObjectTable=Mock(return_value=rot))
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "doors.exe"
            executable.touch()
            config = DoorsClientConfig(str(executable), startup_timeout_seconds=0.1)
            worker_transport = DoorsOleTransport(config)
            executor_transport = DoorsOleTransport(config)
            with (
                patch.object(worker_transport, "client_process_id", return_value=None),
                patch.object(executor_transport, "client_process_id", return_value=41),
                patch.object(executor_transport, "load_automation", return_value=automation),
                patch("integrations.doors.transport.has_startup_dialog", return_value=False),
                patch("integrations.doors.transport.subprocess.Popen") as launch,
                patch.dict("sys.modules", {"pythoncom": com, "pywintypes": SimpleNamespace(IID=lambda _: clsid)}),
            ):
                worker_transport.start_if_missing()
                executor_transport.connect()

        self.assertIs(executor_transport.application, application)
        self.assertEqual(len(application.scripts), 1)
        launch.assert_called_once()
        rot.GetObject.assert_called_once_with(doors_moniker)
        automation.Dispatch.assert_called_once_with(registered_object.QueryInterface.return_value)

    @skipUnless(sys.platform == "win32", "Requires the Windows running object table")
    def test_alternate_class_moniker_wraps_an_existing_native_com_object(self):
        import pythoncom
        import win32com.client
        from win32com.server.util import wrap

        class TestApplication:
            _public_methods_ = ["Ping"]

            def Ping(self):
                return "running test COM object"

        clsid = str(pythoncom.CreateGuid())
        rot = pythoncom.GetRunningObjectTable()
        moniker = pythoncom.CreateItemMoniker("!", clsid.strip("{}"))
        exported = wrap(TestApplication())
        cookie = rot.Register(pythoncom.ROTFLAGS_REGISTRATIONKEEPSALIVE, exported, moniker)
        try:
            with self.assertRaises(pythoncom.com_error):
                win32com.client.GetActiveObject(clsid)
            application = registered_application(win32com.client, clsid)
            self.assertEqual(application.Ping(), "running test COM object")
        finally:
            rot.Revoke(cookie)

    def test_modeless_dialog_with_enabled_owner_does_not_block_connection(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe", startup_timeout_seconds=0.1))
        application = ReadyApplication()
        automation = Mock()
        automation.GetActiveObject.return_value = application
        gui = Mock()
        gui.EnumWindows.side_effect = lambda callback, arg: callback(101, arg)
        gui.IsWindowVisible.return_value = True
        gui.GetClassName.return_value = "#32770"
        gui.GetWindowText.return_value = "Welcome to DOORS"
        gui.GetWindow.return_value = 100
        gui.IsWindowEnabled.return_value = True
        windows = Mock(GetWindowThreadProcessId=Mock(return_value=(12, 41)))
        with (
            patch.object(transport, "load_automation", return_value=automation),
            patch.object(transport, "client_process_id", return_value=41),
            patch.dict("sys.modules", {
                "win32gui": gui,
                "win32process": windows,
                "win32con": SimpleNamespace(GW_OWNER=4),
                "pywintypes": SimpleNamespace(error=OSError),
            }),
        ):
            transport.connect()
        self.assertIs(transport.application, application)
        self.assertEqual(len(application.scripts), 1)

    def test_second_job_reuses_client_with_an_unowned_dialog_and_enabled_main_window(self):
        config = DoorsClientConfig("doors.exe", startup_timeout_seconds=1)
        application = ReadyApplication()
        automation = Mock()
        automation.GetActiveObject.return_value = application
        gui = Mock()
        visible_windows = [100]
        now = 0

        def enum_windows(callback, arg):
            for window in visible_windows:
                callback(window, arg)

        def advance_clock(seconds):
            nonlocal now
            now += seconds

        gui.EnumWindows.side_effect = enum_windows
        gui.IsWindowVisible.return_value = True
        gui.GetClassName.side_effect = {100: "MainWindow", 101: "#32770"}.__getitem__
        gui.GetWindowText.return_value = "Detached tool window"
        gui.GetWindow.return_value = 0
        gui.IsWindowEnabled.return_value = True
        windows = Mock(GetWindowThreadProcessId=Mock(return_value=(12, 41)))
        with (
            patch.object(DoorsOleTransport, "load_automation", return_value=automation),
            patch.object(DoorsOleTransport, "client_process_id", return_value=41),
            patch("integrations.doors.transport.time.monotonic", side_effect=lambda: now),
            patch("integrations.doors.transport.time.sleep", side_effect=advance_clock),
            patch("integrations.doors.transport.subprocess.Popen") as launch,
            patch.dict("sys.modules", {
                "win32gui": gui,
                "win32process": windows,
                "win32con": SimpleNamespace(GW_OWNER=4),
                "pywintypes": SimpleNamespace(error=OSError),
            }),
        ):
            first = DoorsOleTransport(config).connect()
            first.application = None  # First disposable executor releases its proxy.
            visible_windows.append(101)
            second = DoorsOleTransport(config)
            second.start_if_missing()
            self.assertIs(second.connect().application, application)

        self.assertEqual(len(application.scripts), 2)
        launch.assert_not_called()

    def test_memory_dialog_prevents_ole_calls_and_fails_with_actionable_code(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        automation = Mock()
        automation.GetActiveObject.return_value = ReadyApplication()
        inspector = Mock()
        inspector.ProcessIdToSessionId.return_value = 4
        inspector.WTSEnumerateProcesses.return_value = ((4, 41, "doors.exe", None),)
        gui = Mock()
        gui.EnumWindows.side_effect = lambda callback, arg: callback(101, arg)
        gui.EnumChildWindows.side_effect = lambda hwnd, callback, arg: callback(102, arg)
        gui.IsWindowVisible.return_value = True
        gui.GetClassName.side_effect = {101: "#32770", 102: "Static"}.__getitem__
        gui.GetWindowText.return_value = "IBM Rational DOORS"
        windows = Mock(GetWindowThreadProcessId=Mock(return_value=(12, 41)))

        def read_memory_error(_hwnd, _message, _capacity, buffer, _flags, _timeout):
            message = "DOORS is out of memory"
            encoded = message.encode("utf-16-le")
            buffer[:len(encoded)] = encoded
            return 1, len(message)

        gui.SendMessageTimeout.side_effect = read_memory_error
        with (
            patch.object(transport, "load_automation", return_value=automation),
            patch.object(transport, "load_process_inspector", return_value=inspector),
            patch.dict("sys.modules", {
                "win32gui": gui,
                "win32process": windows,
                "win32con": SimpleNamespace(WM_GETTEXT=13, SMTO_ABORTIFHUNG=2),
                "pywintypes": SimpleNamespace(error=OSError),
            }),
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            transport.connect()
        self.assertEqual(raised.exception.code, "DOORS_STARTUP_MEMORY_ERROR")
        automation.GetActiveObject.assert_not_called()
        automation.Dispatch.assert_not_called()

    def test_waits_for_login_dialog_to_close_before_the_readiness_probe(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        application = ReadyApplication()
        automation = Mock()
        automation.GetActiveObject.return_value = application

        def login_completed(_):
            automation.GetActiveObject.assert_not_called()

        with (
            patch.object(transport, "load_automation", return_value=automation),
            patch.object(transport, "client_process_id", return_value=41),
            patch("integrations.doors.transport.has_startup_dialog", side_effect=[True, False]),
            patch("integrations.doors.transport.time.sleep", side_effect=login_completed),
        ):
            transport.connect()
        self.assertIs(transport.application, application)

    def test_readiness_timeout_does_not_run_business_dxl(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe", startup_timeout_seconds=1))
        application = Mock()
        application.runStr.side_effect = RuntimeError()
        with (
            patch.object(transport, "get_active_application", return_value=application),
            patch.object(transport, "client_process_id", return_value=41),
            patch("integrations.doors.transport.has_startup_dialog", return_value=False),
            patch("integrations.doors.transport.time.monotonic", side_effect=[0, 0, 2]),
            patch("integrations.doors.transport.time.sleep"),
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            transport.wait_for_application(Mock())
        self.assertEqual(raised.exception.code, "DOORS_STARTUP_TIMEOUT")
        self.assertTrue(application.runStr.call_args.args[0].startswith("oleSetResult("))

    def test_running_client_with_no_reachable_com_object_has_a_distinct_error(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe", startup_timeout_seconds=1))
        automation = Mock()
        automation.GetActiveObject.side_effect = OSError("private upstream detail")
        with (
            patch.object(transport, "client_process_id", return_value=41),
            patch("integrations.doors.transport.has_startup_dialog", return_value=False),
            patch("integrations.doors.transport.time.monotonic", side_effect=[0, 0, 2]),
            patch("integrations.doors.transport.time.sleep"),
            patch.dict("sys.modules", {"pythoncom": None}),
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            transport.wait_for_application(automation)
        self.assertEqual(raised.exception.code, "DOORS_OLE_UNAVAILABLE")
        self.assertNotIn("private upstream detail", str(raised.exception))
        automation.Dispatch.assert_not_called()

    def test_process_inspection_is_limited_to_worker_windows_session(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        inspector = Mock()
        inspector.ProcessIdToSessionId.return_value = 4
        inspector.WTSEnumerateProcesses.return_value = (
            (2, 21, "doors.exe", None), (3, 31, "DOORS.EXE", None),
            (4, 41, "python.exe", None),
        )
        with patch.object(transport, "load_process_inspector", return_value=inspector):
            self.assertFalse(transport.is_client_running())
        inspector.ProcessIdToSessionId.assert_called_once_with(os.getpid())
        inspector.WTSEnumerateProcesses.assert_called_once_with()

    def test_open_client_connects_without_wmi(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        application = ReadyApplication()
        automation = Mock()
        automation.GetActiveObject.return_value = application
        inspector = Mock()
        inspector.ProcessIdToSessionId.return_value = 4
        inspector.WTSEnumerateProcesses.return_value = (
            (4, 41, "DOORS.EXE", None), (5, 51, "doors.exe", None),
        )
        with (
            patch.dict("sys.modules", {"wmi": None, "win32ts": inspector}),
            patch.object(transport, "load_automation", return_value=automation),
            patch("integrations.doors.transport.subprocess.Popen") as start,
            patch("integrations.doors.transport.has_startup_dialog", return_value=False),
        ):
            transport.connect()
        self.assertIs(transport.application, application)
        self.assertEqual(len(application.scripts), 1)
        start.assert_not_called()

    def test_process_inspection_failure_never_dispatches_or_starts_client(self):
        for failing_call in ("ProcessIdToSessionId", "WTSEnumerateProcesses"):
            transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
            inspector = Mock()
            inspector.ProcessIdToSessionId.return_value = 4
            getattr(inspector, failing_call).side_effect = RuntimeError("private system detail")
            automation = Mock()
            with (
                self.subTest(failing_call=failing_call),
                patch.object(transport, "load_process_inspector", return_value=inspector),
                patch.object(transport, "load_automation", return_value=automation),
                patch("integrations.doors.transport.subprocess.Popen") as start,
                self.assertRaises(DoorsConnectionError) as raised,
            ):
                transport.connect()
            self.assertEqual(raised.exception.code, "DOORS_PROCESS_INSPECTION_FAILED")
            self.assertNotIn("private system detail", str(raised.exception))
            self.assertTrue(raised.exception.__suppress_context__)
            automation.GetActiveObject.assert_not_called()
            automation.Dispatch.assert_not_called()
            start.assert_not_called()

    def test_missing_process_dependency_has_specific_error(self):
        with (
            patch.dict("sys.modules", {"win32ts": None}),
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            DoorsOleTransport.load_process_inspector()
        self.assertEqual(raised.exception.code, "DOORS_DEPENDENCY_UNAVAILABLE")

    def test_com_initialization_failure_is_sanitized_before_operation(self):
        com = Mock()
        com.CoInitialize.side_effect = RuntimeError("private COM detail")
        operation = Mock()
        with (
            patch("integrations.doors.services.sys.platform", "win32"),
            patch.dict("sys.modules", {"pythoncom": com}),
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            execute_with_client(operation)
        self.assertEqual(raised.exception.code, "DOORS_COM_INITIALIZATION_FAILED")
        self.assertNotIn("private COM detail", str(raised.exception))
        operation.assert_not_called()
        com.CoUninitialize.assert_not_called()

    def test_missing_com_dependency_has_specific_error(self):
        with (
            patch("integrations.doors.services.sys.platform", "win32"),
            patch.dict("sys.modules", {"pythoncom": None}),
            self.assertRaises(DoorsConnectionError) as raised,
            initialized_com(),
        ):
            self.fail("COM initialization should have failed")
        self.assertEqual(raised.exception.code, "DOORS_DEPENDENCY_UNAVAILABLE")

    def test_multiple_clients_fail_closed(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        inspector = Mock()
        inspector.ProcessIdToSessionId.return_value = 4
        inspector.WTSEnumerateProcesses.return_value = (
            (4, 41, "doors.exe", None), (4, 42, "DOORS.EXE", None),
        )
        with (
            patch.object(transport, "load_process_inspector", return_value=inspector),
            self.assertRaises(DoorsConnectionError) as raised,
        ):
            transport.is_client_running()
        self.assertEqual(raised.exception.code, "DOORS_MULTIPLE_CLIENTS")

    def test_com_proxy_is_released_before_apartment_is_closed_even_on_failure(self):
        client = Mock()
        with (
            patch("integrations.doors.services.initialized_com", return_value=nullcontext()),
            patch("integrations.doors.services.DoorsClient", return_value=client),
            self.assertRaises(DoorsDxlError),
        ):
            execute_with_client(lambda _: (_ for _ in ()).throw(DoorsDxlError("failed")))
        self.assertIsNone(client.transport.application)
        client.transport.close.assert_not_called()

    def test_environment_credentials_reach_client_without_repr_exposure(self):
        credential = uuid4().hex
        with override_settings(DOORS_USERNAME="automation", DOORS_PASSWORD=credential):
            config = build_client_config()
        self.assertEqual(config.username, "automation")
        self.assertTrue(config.password == credential)
        self.assertNotIn(credential, repr(config))

    @override_settings(DOORS_STARTUP_TIMEOUT_SECONDS=90, DOORS_RUN_TIMEOUT_SECONDS=120)
    def test_parent_budget_includes_startup_and_multi_run_operations(self):
        self.assertEqual(worker_job_timeout("doors.run_dxl", True), 465)
        self.assertEqual(worker_job_timeout("doors.create_object", True), 225)
        self.assertEqual(worker_job_timeout("doors.check_module_quality", True), 225)

    @override_settings(DOORS_DATABASE="fixture-database")
    def test_connection_failure_is_sanitized_and_not_an_ambiguous_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "input.json", root / "result.json"
            source.write_text("{}")
            detail = uuid4().hex
            task = Mock(side_effect=DoorsConnectionError(detail, "DOORS_STARTUP_TIMEOUT"))
            with (
                patch("integrations.doors.job_executor.materialize_job_input", return_value=source),
                patch("integrations.doors.job_executor.temporary_output", return_value=output),
                patch.dict("integrations.doors.job_executor.DOORS_TASKS", {"doors.update_object": task}),
                self.assertRaises(JobExecutionFailure) as raised,
            ):
                execute_doors_job(SimpleNamespace(kind="doors.update_object", reconcile_on_lease_loss=True))
            self.assertEqual(raised.exception.code, "DOORS_STARTUP_TIMEOUT")
            self.assertNotIn(detail, str(raised.exception))
            self.assertFalse(source.exists())
            self.assertFalse(output.exists())

    @override_settings(DOORS_DATABASE="fixture-database")
    def test_connection_stage_codes_survive_job_boundary_without_raw_details(self):
        for code in (*CONNECTION_FAILURES, "UNTRUSTED_UPSTREAM_CODE"):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as directory:
                source, output = Path(directory) / "input.json", Path(directory) / "result.json"
                source.write_text("{}")
                task = Mock(side_effect=DoorsConnectionError("private upstream detail", code))
                with (
                    patch("integrations.doors.job_executor.materialize_job_input", return_value=source),
                    patch("integrations.doors.job_executor.temporary_output", return_value=output),
                    patch.dict("integrations.doors.job_executor.DOORS_TASKS", {"doors.run_dxl": task}),
                    self.assertRaises(JobExecutionFailure) as raised,
                ):
                    execute_doors_job(SimpleNamespace(kind="doors.run_dxl", parameters={}, reconcile_on_lease_loss=False))
                expected = code if code in CONNECTION_FAILURES else "DOORS_CONNECTION_FAILED"
                self.assertEqual(raised.exception.code, expected)
                self.assertEqual(str(raised.exception), CONNECTION_FAILURES[expected])
                self.assertNotIn("private upstream detail", str(raised.exception))
                self.assertFalse(source.exists())
                self.assertFalse(output.exists())


class DoorsResultIntegrityTests(SimpleTestCase):
    def test_completed_synchronous_call_is_read_after_polling_deadline(self):
        for mode in (RESULT_MODE_APPLICATION, RESULT_MODE_FILE):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "result.txt" if mode == RESULT_MODE_FILE else None
                transport = DoorsOleTransport(DoorsClientConfig("doors.exe", run_timeout_seconds=1))
                transport.application = Mock()
                clock = [0]

                def complete(_script):
                    clock[0] = 2
                    if output is not None:
                        output.write_text("OK\tEXPORT_MODULE_DONE\n", encoding="utf-8")
                        transport.application.Result = f"AW_DOORS_OK|{output}"
                    else:
                        transport.application.Result = "AW_DOORS_RESULT|current|OK\tEXPORT_MODULE_DONE\n"

                transport.application.runStr.side_effect = complete
                with patch("integrations.doors.transport.time.monotonic", side_effect=lambda: clock[0]):
                    result = transport.run_dxl("generated script", output, mode, "current")
                self.assertEqual(result.lines, ("OK\tEXPORT_MODULE_DONE",))
                transport.application.runStr.assert_called_once()

    def test_expired_deadline_does_not_accept_stale_or_pending_results(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        for status in ("AW_DOORS_RUNNING|current", "AW_DOORS_RESULT|old|OK\tEXPORT_MODULE_DONE"):
            with (
                self.subTest(status=status),
                patch.object(transport, "read_status", return_value=status) as read,
                patch("integrations.doors.transport.time.monotonic", return_value=2),
                patch("integrations.doors.transport.time.sleep") as sleep,
                self.assertRaises(DoorsDxlError) as raised,
            ):
                transport.read_application_execution(deadline=1, result_token="current")
            read.assert_called_once()
            sleep.assert_not_called()
            self.assertIn("timeout", raised.exception.public_message)

    @override_settings(DOORS_DATABASE="fixture-database")
    def test_dxl_failure_messages_are_sanitized_and_writes_still_require_reconciliation(self):
        for reason in (*DoorsDxlError.PUBLIC_MESSAGES, "private unknown reason"):
            for writing in (False, True):
                with self.subTest(reason=reason, writing=writing), tempfile.TemporaryDirectory() as directory:
                    source, output = Path(directory) / "input.json", Path(directory) / "result.json"
                    source.write_text("{}")
                    output.write_text("partial output")
                    error = DoorsDxlError("private module path and object content", reason=reason)
                    kind = "doors.update_object" if writing else "doors.run_dxl"
                    with (
                        patch("integrations.doors.job_executor.materialize_job_input", return_value=source),
                        patch("integrations.doors.job_executor.temporary_output", return_value=output),
                        patch.dict("integrations.doors.job_executor.DOORS_TASKS", {kind: Mock(side_effect=error)}),
                        self.assertRaises(JobExecutionUncertain if writing else JobExecutionFailure) as raised,
                    ):
                        execute_doors_job(SimpleNamespace(kind=kind, parameters={}, reconcile_on_lease_loss=writing))
                    if not writing:
                        self.assertEqual(raised.exception.code, "DOORS_DXL_FAILED")
                        self.assertEqual(str(raised.exception), error.public_message)
                    self.assertNotIn("private", str(raised.exception))
                    self.assertFalse(source.exists())
                    self.assertFalse(output.exists())

    def test_application_result_rejects_stale_execution_token(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        with (
            patch.object(transport, "read_status", side_effect=["AW_DOORS_RESULT|old|OK\told", "AW_DOORS_RESULT|new|OK\tcurrent"]),
            patch("integrations.doors.transport.time.sleep"),
        ):
            self.assertEqual(transport.read_application_execution(result_token="new").lines, ("OK\tcurrent",))

    def test_partial_file_without_footer_is_never_successful(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe", run_timeout_seconds=1))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "result.txt"
            output.write_text("OK\tpartial\n")
            with (
                patch.object(transport, "read_status", return_value="AW_DOORS_RUNNING|pending"),
                patch("integrations.doors.transport.time.monotonic", side_effect=[0, 0, 2]),
                patch("integrations.doors.transport.time.sleep"),
                self.assertRaises(DoorsDxlError),
            ):
                transport.read_file_execution(output)

    def test_file_completion_requires_exact_path_and_reads_closed_utf8_result(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "result.txt"
            output.write_text("OK\tTürkçe\n", encoding="utf-8")
            with (
                patch.object(transport, "read_status", side_effect=["AW_DOORS_OK|another-file", f"AW_DOORS_OK|{output}"]),
                patch("integrations.doors.transport.time.sleep"),
            ):
                self.assertEqual(transport.read_file_execution(output).lines, ("OK\tTürkçe",))

    def test_result_limits_and_encoding_fail_closed(self):
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe", max_result_bytes=1024))
        for payload in (b"x" * 1025, b"\xff"):
            with self.subTest(size=len(payload)), self.assertRaises(DoorsDxlError):
                transport.decode_result_lines(payload)
        self.assertEqual(transport.decode_result_lines("OBJECT\ttext\u2028value\r\n".encode()), ("OBJECT\ttext\u2028value",))

    def test_empty_result_does_not_report_success(self):
        transport = Mock()
        transport.run_dxl.return_value = DxlExecution("done", ())
        client = DoorsClient(DoorsClientConfig("doors.exe"), transport)
        with self.assertRaises(DoorsDxlError):
            client.check_module("/Project/Module")
        self.assertIsNone(transport.run_dxl.call_args.args[1])
        self.assertEqual(transport.run_dxl.call_args.args[2], RESULT_MODE_APPLICATION)

    def test_malformed_rows_are_rejected_without_partial_attribute_mapping(self):
        for line in ("OBJECT\tx\tREQ\t1\ttext", "OBJECT\t1\tREQ\tbad\ttext", "OBJECT\t1\tREQ\t1"):
            with self.subTest(line=line), self.assertRaises(DoorsDxlError):
                DoorsClient.parse_object(line, ["Object Text"])
        with self.assertRaises(DoorsDxlError):
            DoorsClient.parse_info("OBJECT")

    def test_attribute_lookup_quotes_search_and_copies_name_before_close(self):
        script = builder_read.get_attr("/Project/Module", 'Applicable"\ntext')
        self.assertIn('"Applicable\\"\\ntext"', script)
        self.assertLess(script.index("awc_name = awc_attribute.name"), script.index("close(module"))
        self.assertIn("ATTRIBUTE_AMBIGUOUS", script)
        self.assertIn('awc_emit("OBJECT\\t" awc_escape(awc_name))', script)

    def test_export_uses_current_configured_column_limit(self):
        for limit in (2, 250):
            with self.subTest(limit=limit), override_settings(MAX_DOORS_COLUMNS=limit):
                script = builder_read.export_module("/Project/Module", 20)
                self.assertEqual(script.count(f"if (awc_attribute_count >= {limit})"), 2)
                with self.assertRaises(ValueError):
                    builder_read.export_module("/Project/Module", 20, limit + 1)
                with self.assertRaises(ValueError):
                    builder_read.export_module("/Project/Module", 20, 0)

    @override_settings(MAX_DOORS_COLUMNS=250)
    def test_export_accepts_explicit_limit_up_to_configured_maximum(self):
        for limit in (1, 250):
            script = builder_read.export_module("/Project/Module", 20, limit)
            self.assertEqual(script.count(f"if (awc_attribute_count >= {limit})"), 2)

    def test_export_formats_only_typed_dates_as_iso_calendar_dates(self):
        """Guard generated DXL: the OLE test doubles cannot execute date conversion."""
        body = builder_read.export_module("/Project/Module", 20)
        for mode in (RESULT_MODE_APPLICATION, "file"):
            with self.subTest(mode=mode):
                script = wrap_dxl(body, Path("result.txt"), mode)
                self.assertIn("AttrType awc_type = awc_definition.type", script)
                self.assertIn("if (awc_type.type != attrDate) return awc_value", script)
                self.assertIn('if (null awc_value || awc_value == "") return awc_value', script)
                self.assertIn("Date awc_date = awc_source.awc_name", script)
                self.assertIn('return stringOf(awc_date, "yyyy-MM-dd")', script)
                self.assertIn("awc_export_value(awc_object, awc_attribute)", script)
                self.assertIn('awc_row += "\\t" awc_escape(awc_value)', script)

    def test_export_does_not_shadow_object_attribute_property(self):
        """An Object named object breaks AttrDef.object in the nested row loop."""
        body = builder_read.export_module("/Project/Module", 20, 5)
        for mode in (RESULT_MODE_APPLICATION, "file"):
            with self.subTest(mode=mode):
                script = wrap_dxl(body, Path("result.txt"), mode)
                self.assertNotRegex(script, r"\bObject\s+object\b")
                self.assertEqual(script.count("if (!awc_attribute.object) continue"), 2)
                self.assertIn('read("/Project/Module", false, true)', script)
                self.assertIn("for awc_object in module do", script)
                self.assertIn('(awc_object."Absolute Number" "")', script)
                self.assertIn("awc_escape(identifier(awc_object))", script)
                self.assertIn('(level(awc_object) "")', script)
                self.assertIn("awc_export_value(awc_object, awc_attribute)", script)
                self.assertIn("awc_escape(awc_value)", script)
                self.assertIn("if (awc_count >= 20)", script)
                self.assertEqual(script.count("if (awc_attribute_count >= 5)"), 2)

    def test_all_read_and_write_builders_preserve_open_modules_and_valid_result_sink(self):
        scripts = [
            builder_read.check_module("/Project/Module"),
            builder_read.list_objects("/Project/Module", ["Object Text"], "entire", 20),
            builder_read.get_object("/Project/Module", 1, ["Object Text"]),
            builder_read.export_module("/Project/Module", 20),
            checklist.check_applicable_disciplines("/Project/Module"),
        ]
        for script in scripts:
            self.assertIn('read("/Project/Module", false, true)', script)
            self.assertIn("if (awc_owns_module) close(module, false)", script)
            wrapped = wrap_dxl(script, Path("result.txt"), "file")
            self.assertIn("write(awc_result_file, CP_UTF8)", wrapped)
        for script in (
            builder_write.set_object_attributes("/Project/Module", 1, {"Object Text": "value"}),
            builder_write.create_object("/Project/Module", "first", None, {"Object Text": "value"}),
        ):
            self.assertIn("MODULE_ALREADY_OPEN", script)
            self.assertIn('awc_error("SAVE_MODULE", awc_save_error)', script)

    def test_module_ownership_checks_never_pass_a_null_handle_to_open(self):
        script = builder_read.check_module('/Project/Missing"Module')
        self.assertIn('ModName_ awc_ref_module = module("/Project/Missing\\"Module")', script)
        self.assertIn(
            "if (!null awc_ref_module) {\n    awc_owns_module = !open(awc_ref_module)\n}",
            script,
        )
        self.assertNotIn("open(module(", script)
        self.assertIn('awc_error("OPEN_MODULE", awc_open_error)', script)

    def test_crud_promotes_only_read_sessions_and_restores_them_after_cleanup(self):
        for script in (
            builder_write.set_object_attributes('/Project/M"odule', 1, {"Object Text": "value"}),
            builder_write.create_object('/Project/M"odule', "after", 1, {"Object Text": "value"}),
        ):
            with self.subTest(script=script[:30]):
                self.assertIn("data(moduleVersion(awc_ref_module))", script)
                self.assertIn("!null awc_existing_module && isRead(awc_existing_module)", script)
                self.assertIn("awc_display_module = isVisible(awc_existing_module)", script)
                self.assertLess(script.index("isRead("), script.index('module = edit('))
                self.assertIn("else if (!isEdit(module))", script)
                self.assertLess(script.index("!isEdit(module)"), script.index('awc_error("SET_ATTRIBUTE"'))
                self.assertIn('module = edit("/Project/M\\"odule", false, true)', script)
                self.assertIn('awc_error("MODULE_ALREADY_OPEN"', script)
                self.assertIn("if (close(module, false))", script)
                self.assertIn('read("/Project/M\\"odule", awc_display_module)', script)
                self.assertIn('awc_error("RESTORE_MODULE_READ"', script)
                self.assertNotIn("downgrade(", script)
