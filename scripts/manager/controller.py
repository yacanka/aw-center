"""Independent owned tasks; Tk only schedules work and renders tagged events."""
from __future__ import annotations

from dataclasses import dataclass, field
import queue
import threading
import time
import uuid
import webbrowser

from .tk_callbacks import WindowCallbacks
from .task_policy import ACTION_LABELS, claims_for, conflicts
from .paths import new_bundle_output, normalize_task_paths
from .transport import WorkerSession
from .view_model import DEFAULT_VALUES, _ready_url


@dataclass
class ManagerTask:
    id: str
    action: str
    values: dict
    session: object
    status: str = 'running'
    claims: tuple = field(default_factory=tuple)
    result: dict | None = None
    cancel_requested: bool = False
    browser_opened: bool = False
    ready_url: str = ''
    opening_browser: bool = False
    last_open: float = float('-inf')
    resource_values: dict = field(default_factory=dict)
    events: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=256))
    form_values: dict | None = None

    @property
    def active(self):
        return self.session is not None

    def snapshot(self):
        return {'id': self.id, 'action': self.action, 'profile': self.values['profile'],
                'status': self.status, 'values': dict(self.form_values if self.form_values is not None else self.values)}


class ManagerController:
    def __init__(self, root, view_factory, source_root, *, session_factory=None, browser_opener=None, inspect_on_open=True):
        self.root = root
        self._callbacks = WindowCallbacks.for_window(self.root)
        self.source_root = str(source_root)
        self.events = queue.Queue()
        self.tasks: dict[str, ManagerTask] = {}
        self.session_factory = session_factory or WorkerSession
        self.browser_opener = browser_opener or webbrowser.open
        self.closing = self.closed = False
        self.inspection_ids = {}
        self.restarts = {}
        self.on_desktop_ready = None
        self.window_generation = 0
        self.view = view_factory(root, self.action, self.stop, self.window_close, source_root=source_root)
        self.view.on_open = self.open_browser
        self.view.on_exit = self.close
        self.view.on_inspect = self.inspect_selected
        if inspect_on_open:
            self._callbacks.after_idle(self.inspect_selected)
        self._callbacks.after(100, self.poll)

    def show_window(self):
        self.window_generation += 1
        self.root.deiconify()
        self.root.lift()

    def show_settings(self):
        self.show_window()
        self.view.tabs.select(self.view.run_tab)
        self.view._set_advanced(True)

    def desktop_open(self, profile=None):
        """Handle a shortcut activation without changing a running server."""
        if self.closing:
            return
        selected = self.view.variables['profile']
        profile = profile or selected.get()
        if profile != selected.get():
            selected.set(profile)
        self.view.tabs.select(self.view.run_tab)
        for task in reversed(list(self.tasks.values())):
            if task.values['profile'] != profile or task.action not in {'ensure', 'start', 'provision'}:
                continue
            if task.active and task.status == 'ready' and task.ready_url:
                self.open_browser(task.ready_url, task.id)
                return
            if task.active or task.status == 'failed':
                self.show_window()
                return
            break
        self.show_window()
        self.view._dispatch('ensure')

    def inspect_selected(self, profile=None):
        values = self.view.form_values()
        if profile is not None:
            values = self.view.form_values_for(profile)
        if not isinstance(values, dict) or self.closing:
            return
        profile = values.get('profile', 'dev')
        if any(task.active and task.action in {'start', 'provision', 'ensure'} and task.values['profile'] == profile
               for task in self.tasks.values()):
            return
        previous = self.tasks.get(self.inspection_ids.get(profile))
        if previous and previous.active:
            self._request_stop(previous)
        task_id = self.action('inspect', values)
        if task_id:
            self.inspection_ids[profile] = task_id
            self.view.handle_event({'type': 'profile', 'profile': profile, 'status': 'inspecting'})

    def window_close(self):
        if self.busy:
            self.root.iconify()
        else:
            self.close()

    @property
    def busy(self):
        return any(task.active for task in self.tasks.values())

    def action(self, action, values):
        if self.closing:
            return None
        if action not in ACTION_LABELS or values.get('profile', 'dev') not in {'dev', 'prod'}:
            self._general_error('invalid_action', 'Geçersiz işlem veya profil.')
            return None
        snapshot = {key: value for key, value in values.items() if key in DEFAULT_VALUES}
        snapshot.setdefault('profile', 'dev')
        snapshot.setdefault('validation_policy', DEFAULT_VALUES['validation_policy'])
        # The UI compares the submitted controls; leases and workers use resolved paths.
        form_values = dict(snapshot) if action in {'ensure', 'start', 'provision'} else None
        snapshot['source_root'] = snapshot.get('source_root') or self.source_root
        if action == 'bundle' and not snapshot.get('output'):
            try:
                snapshot['output'] = str(new_bundle_output())
            except RuntimeError:
                self.view.handle_event({'type': 'error', 'code': 'profile_unavailable',
                    'message': 'Otomatik paket hedefi için kullanıcı klasörü bulunamadı.',
                    'remedy': 'Paket için bir çıktı klasörü seçin.'})
                return None
        snapshot = normalize_task_paths(snapshot)
        if action == 'ensure':
            for task in self.tasks.values():
                if (task.active and task.action in {'start', 'provision', 'ensure'} and
                        task.values['profile'] == snapshot['profile'] and task.status in {'ready', 'degraded'}):
                    self.restarts[task.id] = form_values
                    self._request_stop(task)
                    self._publish_tasks()
                    return task.id
        claims = claims_for(action, snapshot)
        for task in self.tasks.values():
            if action != 'inspect' and task.active and conflicts(claims, task.claims):
                self._general_error('task_conflict',
                    f"{ACTION_LABELS[task.action]} ({task.values['profile']}) aynı profil, kaynak veya paylaşılan runtime'ı kullanıyor.")
                return None
        if sum(task.active for task in self.tasks.values()) >= 16:
            self._general_error('task_capacity', 'Aynı anda en fazla 16 yönetim işlemi çalıştırılabilir.')
            return None
        if action == 'ensure':
            inspection = self.tasks.get(self.inspection_ids.pop(snapshot['profile'], None))
            if inspection and inspection.active:
                self._request_stop(inspection)
        task_id = uuid.uuid4().hex
        inbox = queue.Queue(maxsize=256)
        def emit(event):
            # Backpressure is local to this worker. One noisy task cannot fill
            # shared memory or sit ahead of every other task's completion.
            inbox.put({**event, 'task_id': task_id})
        session = self.session_factory(emit)
        task = ManagerTask(task_id, action, snapshot, session, claims=claims, events=inbox, form_values=form_values)
        self.tasks[task_id] = task
        def run():
            try:
                # Bind this operation's session, never a replaceable global field.
                session.run({**snapshot, 'action': action})
            finally:
                emit({'type': '_closed'})
        try:
            threading.Thread(target=run, name=f'awcenter-{action}-{task_id[:8]}', daemon=True).start()
        except Exception:
            task.result = {'ok': False}
            emit({'type': 'error', 'code': 'task_start_failed', 'message': 'İşlem süreci başlatılamadı.'})
            emit({'type': '_closed'})
        self._publish_tasks(selected_id=task_id if action != 'inspect' else None)
        return task_id

    def _general_error(self, code, message):
        event = {'type': 'error', 'code': code, 'message': message}
        if code in {'task_conflict', 'task_capacity'}:
            event['remedy'] = 'Görev listesinden ilgili işlemin tamamlanmasını bekleyin veya işlemi durdurun.'
        self.view.handle_event(event)

    def _publish_tasks(self, selected_id=None):
        completed = [task.id for task in self.tasks.values() if not task.active]
        for task_id in completed[:-50]:
            self.tasks.pop(task_id)
        self.view.update_tasks([task.snapshot() for task in self.tasks.values() if task.action != 'inspect'], selected_id=selected_id)

    def stop(self, task_id=None):
        task_id = task_id or self.view.selected_task_id()
        self.restarts.pop(task_id, None)
        task = self.tasks.get(task_id)
        if task is not None and task.active:
            self._request_stop(task)
            self._render(task, {'type': 'status', 'message': 'Durduruluyor. Aktif veritabanı işleminin güvenli bitişi beklenebilir.'})
            self._publish_tasks()

    @staticmethod
    def _request_stop(task):
        task.cancel_requested = True
        task.status = 'stopping'
        task.session.stop()  # Nonblocking private outbound queue.

    def close(self):
        if not self.busy:
            self.closed = True
            self._callbacks.destroy()
        elif self.view.confirm_stop():
            self.closing = True
            self.restarts.clear()
            # Deliver every cancellation before touching a potentially broken
            # dialog/renderer, so one view cannot strand other owned workers.
            for task in list(self.tasks.values()):
                if task.active:
                    self._request_stop(task)
                    try:
                        self.view.dismiss_admin(task.id)
                    except Exception:
                        self.events.put({'type': 'status', 'task_id': task.id,
                            'message': 'İşlem durduruluyor; yönetici penceresi kapanırken hata oluştu.'})
            self._publish_tasks()

    def poll(self):
        try:
            inboxes = [self.events, *(task.events for task in self.tasks.values() if task.active)]
            for inbox in inboxes:
                for _ in range(8):
                    try:
                        event = inbox.get_nowait()
                    except queue.Empty:
                        break
                    self._consume_event(event)
                    if self.closed:
                        return
        finally:
            if not self.closed:
                self._callbacks.after(100, self.poll)

    def _consume_event(self, event):
        try:
            self._handle_event(event)
        except Exception:
            # A broken task renderer must not starve other task events.
            try:
                self._general_error('ui_event_failed', 'Bir görevin durum bilgisi gösterilemedi; diğer işlemler devam ediyor.')
            except Exception:
                pass

    def _render(self, task, event):
        self.view.handle_event({**event, 'task_id': task.id, 'action': task.action,
                                'profile': task.values['profile']})

    def _handle_event(self, event):
        task = self.tasks.get(event.get('task_id'))
        if task is None or not task.active:
            return
        kind = event['type']
        # A superseded inspection still owns its session until worker cleanup.
        if kind == '_closed':
            self._finish_task(task)
        elif task.action == 'inspect':
            if self.inspection_ids.get(task.values['profile']) == task.id:
                self._handle_inspection(task, event)
        elif kind == '_browser_result':
            self._handle_browser_result(task, event)
        elif kind == 'resources':
            self._update_resources(task, event)
        elif kind == 'admin_complete':
            self.view.dismiss_admin(task.id)
        elif kind == 'input' and event.get('kind') == 'admin':
            self._request_admin(task, event)
        else:
            self._handle_task_update(task, event)

    def _handle_inspection(self, task, event):
        kind = event['type']
        if kind == 'profile':
            self.view.handle_event({**event, 'task_id': None})
        elif kind in {'phase', 'status'}:
            self.view.handle_event({'type': 'profile', 'profile': task.values['profile'],
                'status': 'inspecting', 'detail': event.get('message', '')})
        elif kind == 'error':
            # Ensure can prepare managed directory inheritance or replace
            # selected TLS paths. Persisted data and other ACL failures
            # still face the same strict checks during that action.
            recoverable = event.get('code') in {'tls_file_missing', 'tls_file_absolute',
                                               'tls_file_unavailable', 'tls_file_internal',
                                               'storage_acl_inheritance'}
            self.view.handle_event({'type': 'profile', 'profile': task.values['profile'],
                'status': 'incomplete' if recoverable else 'blocked',
                'detail': event.get('message', 'Ortam doğrulanamadı.') +
                ' ' + event.get('remedy', '')})
        elif kind == 'done':
            task.result = event

    def _finish_task(self, task):
        task.session = None
        result = task.result or {'ok': False}
        task.status = ('failed' if not result.get('ok') else
                       'cancelled' if result.get('cancelled') or task.cancel_requested else 'done')
        try:
            self.view.dismiss_admin(task.id)
            self._publish_tasks()
            restart = self.restarts.pop(task.id, None)
            if restart and result.get('ok') and not self.closing:
                self._callbacks.after_idle(lambda values=restart: self.action('ensure', values))
            elif task.action in {'start', 'provision', 'ensure'} and not self.closing:
                self._callbacks.after_idle(self.inspect_selected)
        finally:
            if self.closing and not self.busy:
                self.closed = True
                self._callbacks.destroy()

    def _handle_browser_result(self, task, event):
        task.opening_browser = False
        if task.status != 'ready' or self.closing:
            return
        if event['opened']:
            self._render(task, {'type': 'browser_opened'})
            if self.window_generation == event['generation']:
                self.root.iconify()
        else:
            task.last_open = float('-inf')  # An explicit retry can run immediately.
            self.show_window()
            if self.view.variables['profile'].get() != task.values['profile']:
                self.view.variables['profile'].set(task.values['profile'])
            self.view.tabs.select(self.view.run_tab)
            self._render(task, {'type': 'browser_failed'})

    @staticmethod
    def _update_resources(task, event):
        if event.get('action') in {'start', 'provision'} and isinstance(event.get('source_root'), str):
            task.resource_values = {**task.values, 'source_root': event['source_root']}
            task.claims = claims_for(event['action'], task.resource_values)

    def _request_admin(self, task, event):
        if self.closing or task.cancel_requested:
            self.stop(task.id)
        else:
            self.show_window()
            options = {'rejection': event['rejection']} if 'rejection' in event else {}
            self.view.request_admin(task.id, lambda value: self._admin_response(task.id, value), **options)

    def _handle_task_update(self, task, event):
        kind = event['type']
        if kind == 'error' or (kind == 'health' and task.status == 'ready' and not event.get('healthy')):
            self.show_window()
        if kind == 'done':
            task.result = event
            task.status = 'finishing'
        elif kind == 'ready':
            task.ready_url = _ready_url(event.get('url'))
            task.status = 'stopping' if task.cancel_requested else 'ready'
            # Provision is now a running server: no setup writes remain.
            task.claims = claims_for('start', task.resource_values or task.values)
        elif kind == 'health' and not task.cancel_requested:
            task.status = 'ready' if event.get('healthy') is True else 'degraded'
        if kind in {'done', 'ready', 'health'}:
            self._publish_tasks()
        self._render(task, event)
        if kind == 'ready' and not self.closing and not task.cancel_requested and not task.browser_opened:
            task.browser_opened = True
            if self.on_desktop_ready and task.ready_url:
                self.on_desktop_ready(task.values['profile'])
            self.open_browser(task.ready_url, task.id)

    def _admin_response(self, task_id, value):
        task = self.tasks.get(task_id)
        if task is None or not task.active or task.cancel_requested or self.closing:
            return
        try:
            task.session.send({'type': 'admin', 'value': value})
        except Exception:
            self._render(task, {'type': 'error', 'code': 'admin_send_failed', 'message': 'Yönetici bilgileri iletilemedi; yalnız bu işlem durduruluyor.'})
            self.stop(task_id)
            return
        if value is None:
            self.stop(task_id)

    def open_browser(self, url, task_id=None):
        url = _ready_url(url)
        task = self.tasks.get(task_id)
        if not url or self.closing or not task or task.status != 'ready' or url != task.ready_url:
            return
        if task.opening_browser or time.monotonic() - task.last_open < 1:
            return
        task.opening_browser = True
        task.last_open = time.monotonic()
        generation = self.window_generation
        def launch():
            try:
                opened = self.browser_opener(url)
            except Exception:
                opened = False
            self.events.put({'type': '_browser_result', 'task_id': task_id,
                             'opened': opened is not False, 'generation': generation})
        threading.Thread(target=launch, name='awcenter-browser', daemon=True).start()
