"""Tcl reports orphaned timer callbacks on process stderr, outside Python's exception hook."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts.manager.tk_callbacks import WindowCallbacks


def exercise_windows():
    import tkinter as tk
    from scripts.manager.controller import ManagerController
    from scripts.manager.profile_window import ProfileWindow
    from scripts.manager.view import ManagerWindow

    with (tempfile.TemporaryDirectory() as directory,
          patch('scripts.manager.preferences.preferences_home', return_value=Path(directory)),
          patch.object(ProfileWindow, '_discover_defaults'),
          patch.object(ProfileWindow, '_discover_archive_git'),
          patch.object(ProfileWindow, '_start_python_scan')):
        for direct_destroy in (False, True):
            root = tk.Tk()
            root.withdraw()
            root.update_idletasks()
            controller = ManagerController(root, ManagerWindow, directory)
            controller.view._schedule_inspection()
            controller.view.handle_event({'type': 'status', 'message': 'test'})
            controller.view.progress.start(15)
            if direct_destroy:
                root.destroy()
            else:
                controller.close()

            root = tk.Tk()
            root.withdraw()
            profile = ProfileWindow(root, Path(directory))
            root.update_idletasks()
            profile.close()

        # Run the shared Tcl event queue past the longest progress timer.
        root = tk.Tk()
        root.withdraw()
        root.after(1100, root.destroy)
        root.mainloop()


class TkLifecycleTests(unittest.TestCase):
    def test_destroy_inside_callback_blocks_rescheduling_and_cancels_only_pending_jobs(self):
        window = Mock()
        window.after.return_value = 'running'
        window.after_idle.return_value = 'pending'
        timers = WindowCallbacks.for_window(window)
        stale = Mock()

        def close():
            timers.destroy()
            timers.after(1, stale)
            timers.after_idle(stale)

        timers.after_idle(stale)
        timers.after(1, close)
        window.after.call_args.args[1]()
        window.after_idle.call_args.args[0]()
        window.after_cancel.assert_called_once_with('pending')
        window.after.assert_called_once()
        window.after_idle.assert_called_once()
        stale.assert_not_called()

    def test_reopening_manager_leaves_no_tcl_callbacks(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except ImportError:
            self.skipTest('Tk unavailable')
        except tk.TclError:
            self.skipTest('Tk display unavailable')
        root.update_idletasks()
        root.destroy()
        result = subprocess.run(
            [sys.executable, '-c', 'from scripts.tests.manager.test_manager_tk_lifecycle import exercise_windows; exercise_windows()'],
            cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
