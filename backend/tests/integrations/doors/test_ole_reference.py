"""Exercise real Windows COM across two executors without an installed IBM client."""

import json
import multiprocessing
import os
import sys
import time
from unittest import skipUnless
from unittest.mock import patch

from django.test import SimpleTestCase

from integrations.doors.config import DoorsClientConfig
from integrations.doors.transport import DoorsOleTransport


def _connect(pid, program_id):
    from integrations.doors.services import initialized_com

    config = DoorsClientConfig("doors.exe", ole_program_id=program_id, startup_timeout_seconds=3)
    with (
        initialized_com(),
        patch.object(DoorsOleTransport, "client_process_id", return_value=pid),
        patch("integrations.doors.transport.has_startup_dialog", return_value=False),
        patch("integrations.doors.transport.subprocess.Popen") as launch,
    ):
        client = DoorsOleTransport(config).connect()
        client.application = None
        launch.assert_not_called()


@skipUnless(sys.platform == "win32", "Requires Windows COM")
class WorkerReferenceTests(SimpleTestCase):
    def run_executor(self, pid, program_id):
        import pythoncom

        child = multiprocessing.get_context("spawn").Process(target=_connect, args=(pid, program_id))
        child.start()
        try:
            deadline = time.monotonic() + 12
            while child.is_alive() and time.monotonic() < deadline:
                pythoncom.PumpWaitingMessages()
                child.join(0.01)
            self.assertEqual(child.exitcode, 0)
        finally:
            if child.is_alive():
                child.terminate()
                child.join(3)
            child.close()

    def test_next_executor_connects_after_the_original_registration_disappears(self):
        import pythoncom
        import win32com.client
        from win32com.server.util import wrap
        from integrations.doors.ole_reference import _SCOPE, desktop_environment, worker_reference, retained_application

        probes = []

        class Application:
            _public_methods_ = ["runStr"]
            _public_attrs_ = ["Result"]
            Result = ""

            def runStr(self, script):
                self.Result = json.loads(script[len("oleSetResult("):-1])
                probes.append(self.Result)

        pid = os.getpid()
        program_id = str(pythoncom.CreateGuid())
        with worker_reference() as executor_scope, executor_scope():
            context = os.environ[_SCOPE]
            self.assertNotIn(_SCOPE, desktop_environment())
            original = wrap(Application())
            cookie = pythoncom.RegisterActiveObject(original, program_id, pythoncom.ACTIVEOBJECT_STRONG)
            try:
                self.run_executor(pid, program_id)
            finally:
                pythoncom.RevokeActiveObject(cookie)
            with self.assertRaises(pythoncom.com_error):
                win32com.client.GetActiveObject(program_id)
            self.assertIsNone(retained_application(pid + 1, program_id))
            self.assertIsNone(retained_application(pid, str(pythoncom.CreateGuid())))
            with patch.dict(os.environ, {_SCOPE: context + "wrong"}):
                self.assertIsNone(retained_application(pid, program_id))
            self.run_executor(pid, program_id)
            self.assertEqual(len(set(probes)), 2)
            self.assertTrue(all(marker.startswith("AW_DOORS_READY|") for marker in probes))
        with patch.dict(os.environ, {_SCOPE: context}):
            self.assertIsNone(retained_application(pid, program_id))
