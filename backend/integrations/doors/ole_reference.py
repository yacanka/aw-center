"""Keep the verified desktop IDispatch alive across disposable Windows executors."""

import logging
import os
from contextlib import contextmanager, nullcontext
from threading import Event, Thread
from uuid import uuid4

logger = logging.getLogger(__name__)
_SCOPE = "AWCENTER_DOORS_WORKER_SCOPE"


def desktop_environment():
    """The desktop program has no need for the worker's private reference."""
    return {name: value for name, value in os.environ.items() if name != _SCOPE}


class _DesktopReference:
    """Apartment-local holder. It never executes DXL or opens a DOORS client."""

    _public_methods_ = ["Keep", "Lookup"]

    def __init__(self, key):
        self.key = key
        self.process = None
        self.application = None
        self.identity = None

    def Keep(self, key, pid, program_id, application):
        if key != self.key:
            return False
        import win32api
        import win32con
        import pywintypes

        try:
            process = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
        except pywintypes.error:
            return False
        self.clear()
        self.process = process
        self.identity = (pid, program_id)
        self.application = application
        return True

    def Lookup(self, key, pid, program_id):
        if key != self.key or self.identity != (pid, program_id):
            return None
        self.release_closed_client()
        return self.application

    def release_closed_client(self):
        import win32event

        if self.process and win32event.WaitForSingleObject(self.process, 0) == win32event.WAIT_OBJECT_0:
            self.clear()

    def clear(self):
        self.application = self.identity = None
        if self.process:
            self.process.Close()
            self.process = None


def _reference(scope):
    import pythoncom
    import win32com.client

    moniker = pythoncom.CreateItemMoniker("!", "AWCenter.DOORS." + scope)
    running = pythoncom.GetRunningObjectTable().GetObject(moniker)
    return win32com.client.Dispatch(running.QueryInterface(pythoncom.IID_IDispatch))


def retained_application(pid, program_id):
    """Retrieve an existing interface only. Never activate a new COM server."""
    context = os.environ.get(_SCOPE)
    if not context:
        return None
    import pythoncom

    scope, _, key = context.partition(":")
    try:
        return _reference(scope).Lookup(key, pid, program_id)
    except pythoncom.com_error:
        return None  # The worker or desktop client has exited.


def offer_application(application, pid, program_id):
    """A failed handoff cannot invalidate a working connection or replay a job."""
    context = os.environ.get(_SCOPE)
    if not context:
        return
    import pythoncom

    scope, _, key = context.partition(":")
    try:
        if _reference(scope).Keep(key, pid, program_id, application._oleobj_):
            return
    except pythoncom.com_error:
        pass
    logger.warning("DOORS worker could not retain the current desktop reference.")


def _serve(scope, key, ready, stop):
    import pythoncom
    import pywintypes

    # The holder owns a message pump and requires a single-threaded apartment.
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        try:
            _publish(scope, key, ready, stop)
        finally:
            pythoncom.CoUninitialize()
    except (pythoncom.com_error, pywintypes.error, OSError):
        logger.warning("DOORS reference unavailable. Using standard desktop registration.")


def _publish(scope, key, ready, stop):
    import pythoncom
    import win32event
    from win32com.server.util import wrap

    table = pythoncom.GetRunningObjectTable()
    reference = _DesktopReference(key)
    moniker = pythoncom.CreateItemMoniker("!", "AWCenter.DOORS." + scope)
    cookie = table.Register(pythoncom.ROTFLAGS_REGISTRATIONKEEPSALIVE, wrap(reference), moniker)
    try:
        ready.set()
        while True:
            result = win32event.MsgWaitForMultipleObjects((stop,), False, 1000, win32event.QS_ALLINPUT)
            if result == win32event.WAIT_OBJECT_0:
                break
            pythoncom.PumpWaitingMessages()
            reference.release_closed_client()
    finally:
        table.Revoke(cookie)
        reference.clear()


@contextmanager
def worker_reference():
    """Scope the reference to the locked Windows worker and its spawned children."""
    try:
        import win32event
    except (ImportError, OSError):
        # Let the adapter report a missing dependency without disabling local jobs.
        yield nullcontext
        return

    scope, key = uuid4().hex, uuid4().hex
    ready = Event()
    stop = win32event.CreateEvent(None, True, False, None)
    thread = Thread(target=_serve, args=(scope, key, ready, stop), daemon=True, name="doors-ole-reference")

    @contextmanager
    def executor_scope():
        # Only the selected DOORS executor should inherit the lookup credential.
        old = os.environ.get(_SCOPE)
        os.environ[_SCOPE] = scope + ":" + key
        try:
            yield
        finally:
            if old is None:
                os.environ.pop(_SCOPE, None)
            else:
                os.environ[_SCOPE] = old

    thread.start()
    try:
        yield executor_scope if ready.wait(timeout=2) else nullcontext
    finally:
        win32event.SetEvent(stop)
        thread.join(timeout=2)
