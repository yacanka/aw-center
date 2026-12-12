"""Main-thread callbacks owned by a single Tk or Toplevel window."""


class WindowCallbacks:
    def __init__(self, window):
        self._window = window
        self._pending = set()
        self.closed = False
        window.bind('<Destroy>', self._on_destroy, add=True)

    @classmethod
    def for_window(cls, window):
        """Share one cancellation boundary across the view, controller and startup."""
        if '_manager_callbacks' not in vars(window):
            window._manager_callbacks = cls(window)
        return window._manager_callbacks

    def after(self, delay, callback):
        return self._schedule(self._window.after, callback, delay)

    def after_idle(self, callback):
        return self._schedule(self._window.after_idle, callback)

    def _schedule(self, schedule, callback, *args):
        if self.closed:
            return None

        def run():
            if job in self._pending:
                self._pending.remove(job)
                callback()

        job = schedule(*args, run)
        self._pending.add(job)
        return job

    def cancel(self, job):
        if job in self._pending:
            self._pending.remove(job)
            self._window.after_cancel(job)

    def _on_destroy(self, event):
        # Child widget destruction also reaches the toplevel binding.
        if event.widget is self._window:
            self._close()

    def _close(self):
        self.closed = True
        for job in tuple(self._pending):
            self.cancel(job)

    def destroy(self):
        if not self.closed:
            self._close()
            self._window.destroy()
