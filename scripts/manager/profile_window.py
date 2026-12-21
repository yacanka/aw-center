"""Profile-first desktop UI. Workers communicate with Tk only through the event queue."""
from __future__ import annotations

import ipaddress
from pathlib import Path
from queue import Empty, Queue, SimpleQueue
import socket
import threading
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk
import webbrowser

from scripts.launcher.installation_profiles import installation_home
from scripts.launcher.model import LauncherError
from .tk_callbacks import WindowCallbacks
from . import preferences
from .profile_forms import action_button, build_resources_form, build_server_form
from .profile_resources import python_choices
from .profile_runtime import env_fields
from .profile_tasks import start_task
from .view_model import FormError, _ready_url, safe_text, validate_admin


PROFILES = {'dev': 'Local', 'prod': 'Prod'}
PACKAGE_FIELDS = ('source_mode', 'python_command', 'python_index_url', 'npm_registry_url',
                  'wheels_dir', 'npm_cache_dir', 'npm_ci')


def _profile_drafts(saved):
    forms = {}
    for name in PROFILES:
        values = dict(preferences.PROFILE_FORM_DEFAULTS)
        values.update(host='127.0.0.1' if name == 'dev' else '',
                      backend_port='8000' if name == 'dev' else '443', frontend_port='5173')
        if name == 'prod':
            try:
                tls = installation_home() / 'tls' / 'prod'
                values.update(tls_cert_file=str(tls / 'server.crt'), tls_key_file=str(tls / 'server.key'))
            except LauncherError:
                pass
        if '_profile_forms' in saved:
            values.update(saved['_profile_forms'].get(name, {}))
        else:
            # Older managers kept three fields per profile and the rest on the active form.
            if saved.get('profile') == name:
                values.update({key: saved[key] for key in values if key in saved and saved[key] != ''})
            for key in ('host', 'backend_port', 'env_file'):
                if saved.get(f'{name}_{key}'):
                    values[key] = saved[f'{name}_{key}']
        if values['source_mode'] not in ('corporate', 'offline'):
            values['source_mode'] = 'online'
        forms[name] = values
    return forms


def _load_python_list(events, refresh):
    """Read or replace the discovery cache without holding any Tk objects."""
    home = None
    cached = None
    try:
        home = preferences.preferences_home()
        if not refresh:
            cached = preferences.load_python_choices(home)
    except preferences.PreferencesError:
        pass
    if cached is not None:
        events.put(('python', (cached, '')))
        return
    events.put(('python-scanning', 'Kurulu Python sürümleri aranıyor…'))
    try:
        choices = python_choices()
    except Exception:
        events.put(('python', (None, 'Kurulu Python listesi taranamadı. Yeniden deneyin.')))
        return
    message = ''
    try:
        if home is not None:
            preferences.save_python_choices(home, choices)
        else:
            message = 'Python listesi sonraki açılış için kaydedilemedi.'
    except preferences.PreferencesError:
        message = 'Python listesi sonraki açılış için kaydedilemedi.'
    events.put(('python', (choices, message)))


class ProfileWindow:
    def __init__(self, root, source: Path):
        self.root, self.source = root, Path(source)
        self._callbacks = WindowCallbacks.for_window(self.root)
        self.profile = self.task = self.admin = None
        self.archive_dialog = None
        self.archive_available = False
        self.archive_summary = ''
        self.closing = False
        self.stopping = False
        self.ready_url = ''
        self.events = SimpleQueue()
        self.interpreters = []
        self.python_scanning = False
        self.python_scan_message = ''
        self.python_feedback = tk.StringVar(root)
        self.locked = {}
        self.env_error = ''
        self.fields = {}
        self.variables = {}
        self.status = tk.StringVar(root)
        self.buttons = {}
        self.saved = {}
        try:
            self.saved = preferences.load_preferences(preferences.preferences_home())
        except preferences.PreferencesError as error:
            self.status.set(error.message('load'))
        self.forms = _profile_drafts(self.saved)
        root.title('AW Center Manager')
        root.geometry('760x690')
        root.minsize(520, 500)
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.title_font = font.nametofont('TkDefaultFont', root=root).copy()
        self.title_font.configure(size=16, weight='bold')
        self.body = ttk.Frame(root, padding=(16, 12))
        self.body.grid(row=0, column=0, sticky='nsew')
        self.body.columnconfigure(0, weight=1)
        self.footer = ttk.Label(root, textvariable=self.status, wraplength=680, padding=(16, 6))
        self.footer.grid(row=1, column=0, sticky='ew')
        self.error_details = ttk.Button(root, text='Hata ayrıntıları', command=self._show_error)
        self.error_details.grid(row=2, column=0, sticky='w', padx=16, pady=(0, 6))
        self.error_details.grid_remove()
        last = self.saved.get('_last_form', self.saved.get('profile'))
        if last in PROFILES:
            self.select(last)
        else:
            self.back()
        self._callbacks.after(75, self._poll)
        threading.Thread(target=self._discover_defaults, daemon=True).start()
        threading.Thread(target=self._discover_archive_git, daemon=True).start()
        self._start_python_scan()

    def _discover_defaults(self):
        try:
            addresses = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM)
            for info in addresses:
                address = ipaddress.IPv4Address(info[4][0])
                if not (address.is_loopback or address.is_unspecified or address.is_multicast):
                    self.events.put(('lan', str(address)))
                    break
        except (OSError, ValueError):
            pass

    def _start_python_scan(self, *, refresh=False):
        if self.python_scanning or self.closing:
            return
        self.python_scanning = True
        self.python_scan_message = 'Python listesi yenileniyor…' if refresh else ''
        self._python_refresh_hint(False)
        self._update_buttons()
        threading.Thread(target=_load_python_list, args=(self.events, refresh), daemon=True).start()

    def _python_refresh_hint(self, visible):
        self.python_feedback.set(self.python_scan_message or ('Kurulu Python listesini yenile' if visible else ''))

    def _discover_archive_git(self):
        from .archive import git_available

        self.events.put(('archive-availability', git_available(self.source)))

    def _clear(self):
        self.error_details.grid_remove()
        for child in self.body.winfo_children():
            child.destroy()
        self.fields, self.variables, self.buttons = {}, {}, {}
        self.locked, self.pickers = {}, {}
        self.body.rowconfigure(1, weight=0)
        self.body.rowconfigure(2, weight=0)

    def activate(self, settings=False):
        self.root.deiconify()
        self.root.lift()
        if self.admin:
            self.admin.lift()

    def back(self):
        if self.task:
            return
        if self.profile:
            self.save()
            self.status.set('')
        self.profile = None
        self._clear()
        box = ttk.Frame(self.body, padding=12)
        box.grid(row=0, column=0, sticky='w')
        ttk.Label(box, text='Hangi profili açmak istersiniz?', font=self.title_font).grid(
            row=0, column=0, sticky='w', pady=(16, 18))
        for row, (name, label) in enumerate(PROFILES.items(), start=1):
            button = ttk.Button(box, text=label, width=24, command=lambda p=name: self.select(p))
            self.buttons[name] = button
            button.grid(row=row, column=0, sticky='w', pady=4)
            if row == 1:
                button.focus_set()

    def select(self, profile):
        if profile not in PROFILES or self.task:
            return
        if self.profile:
            self.save()
        self._clear()
        self.profile = profile
        self.saved['_last_form'] = profile
        self.variables = {
            key: (tk.BooleanVar if isinstance(value, bool) else tk.StringVar)(self.root, value=value)
            for key, value in self.forms[profile].items()}
        header = ttk.Frame(self.body)
        header.grid(row=0, column=0, sticky='ew', pady=(0, 8))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text=PROFILES[profile], font=self.title_font).grid(row=0, column=0, sticky='w')
        self.buttons['back'] = ttk.Button(header, text='Geri', command=self.back)
        self.buttons['back'].grid(row=0, column=1, sticky='e')
        self.tabs = tabs = ttk.Notebook(self.body)
        tabs.grid(row=1, column=0, sticky='nsew')
        self.body.rowconfigure(1, weight=1)
        server = ttk.Frame(tabs, padding=(12, 10))
        server.columnconfigure(1, weight=1)
        tabs.add(server, text='Sunucu')
        self.resources_tab = resources = ttk.Frame(tabs, padding=(12, 10))
        resources.columnconfigure(1, weight=1)
        tabs.add(resources, text='Kaynaklar')
        build_server_form(self, server)
        build_resources_form(self, resources)
        self._show_archive_tools()
        controls = ttk.Frame(self.body)
        controls.grid(row=2, column=0, sticky='ew', pady=(10, 0))
        action_button(self, controls, 'run', 'Çalıştır', 0)
        self.buttons['stop'] = ttk.Button(controls, text='Durdur', command=self.stop)
        self.buttons['stop'].grid(row=0, column=1, padx=(6, 0))
        self.buttons['browser'] = ttk.Button(controls, text='Tarayıcıda aç', command=self._browser)
        self.buttons['browser'].grid(row=0, column=2, padx=(6, 0))
        action_button(self, controls, 'repair', 'Veritabanını denetle ve onar', 3)
        self._show_python()
        self.set_env(self.variables['env_file'].get())
        self._update_buttons()

    def _pick(self, key, kind):
        if kind == 'directory':
            selected = filedialog.askdirectory(parent=self.root, mustexist=True)
        else:
            selected = filedialog.askopenfilename(parent=self.root)
        if selected:
            if key == 'env_file':
                self.set_env(selected)
            else:
                self.variables[key].set(selected)
                if key == 'python_command':
                    self._show_python()

    def _show_archive_tools(self):
        if self.archive_available:
            self.tabs.tab(self.resources_tab, text='Paketler ve Arşivler')
            self.archive_actions.grid()
        else:
            self.tabs.tab(self.resources_tab, text='Kaynaklar')
            self.archive_actions.grid_remove()

    def _open_archive(self, kind):
        if self.task or self.closing or (kind != 'packages' and not self.archive_available):
            return
        from .archive_window import CommitArchiveDialog, show_package_options, show_project_options

        if kind == 'packages':
            show_package_options(self.root, self._archive_task)
        elif kind == 'project':
            show_project_options(self.root, self._archive_task)
        else:
            self.archive_dialog = CommitArchiveDialog(self.root, self._archive_task, self.stop,
                                                       self._archive_dialog_closed)
            self.archive_dialog.request(0)

    def _archive_dialog_closed(self):
        self.archive_dialog = None

    def _archive_task(self, action, options):
        if self.task or not self.profile or self.closing or (action != 'archive-packages' and not self.archive_available):
            return False
        values = {'profile': self.profile, **options}
        if action == 'archive-packages' or action == 'archive-project' and options.get('include_packages'):
            values.update({key: self.variables[key].get() for key in PACKAGE_FIELDS})
        return self._start_task(action, values)

    def _resource_mode(self):
        for mode, group in self.resource_groups.items():
            if mode == self.variables['source_mode'].get():
                group.grid()
            else:
                group.grid_remove()
        if self.variables['source_mode'].get() == 'offline':
            for key, folder in (('wheels_dir', 'wheels'), ('npm_cache_dir', 'npm-cache')):
                option = self.variables[key]
                default = self.source / 'offline' / folder
                if not option.get() and default.is_dir():
                    option.set(str(default))

    def _show_python(self):
        current = self.variables['python_command'].get()
        self.python_options = {'Otomatik (.venv / CPython 3.11)': ''}
        for label, path in self.interpreters:
            self.python_options[label] = str(path)
        selected = next((key for key, value in self.python_options.items() if value == current), current)
        if current and selected == current:
            self.python_options[current] = current
        self.python.configure(values=tuple(self.python_options))
        self.python_label.set(selected)

    def _python_selected(self, _event):
        self.variables['python_command'].set(self.python_options[self.python_label.get()])

    def _capture(self):
        if self.profile:
            self.forms[self.profile].update({key: var.get() for key, var in self.variables.items()
                                             if key not in self.locked})

    def set_env(self, selected):
        self._capture()
        draft = self.forms[self.profile]
        draft['env_file'] = selected.strip()
        self.variables['env_file'].set(draft['env_file'])
        old = self.locked
        self.env_error = ''
        try:
            self.locked = env_fields({**draft, 'profile': self.profile, 'source_root': str(self.source)})
        except (OSError, ValueError, LauncherError):
            self.locked = {}
            self.env_error = 'Seçilen .env okunamadı. Dosya yolunu ve içeriğini kontrol edin.'
        for key in old.keys() | self.locked.keys():
            if key in self.fields:
                self.fields[key].state(['readonly'] if key in self.locked else ['!readonly'])
                if key in self.pickers:
                    self.pickers[key].state(['disabled'] if key in self.locked else ['!disabled'])
                self.variables[key].set(self.locked.get(key, draft[key]))
        self.env_note.set(self.env_error or ('Seçili .env içindeki bağlantı değerleri salt okunur.'
                                              if self.locked else ''))

    def save(self):
        self._capture()
        self.saved['_profile_forms'] = self.forms
        try:
            preferences.save_preferences(preferences.preferences_home(), self.saved)
        except preferences.PreferencesError as error:
            self.status.set(error.message('save'))

    def action(self, action):
        if self.task or not self.profile or self.closing:
            return
        self.set_env(self.variables['env_file'].get())
        if self.env_error and action in ('run', 'tls', 'build', 'repair'):
            self.status.set(self.env_error)
            return
        self.save()
        # The worker reads ENV at execution. Include only the manual fallback values.
        values = {**self.forms[self.profile], 'source_root': str(self.source), 'profile': self.profile}
        if action == 'tls':
            confirmed = messagebox.askokcancel(
                'TLS sertifikası oluştur',
                'Seçili IPv4 için kendinden imzalı bir sertifika ve özel anahtar oluşturulacak. '
                'Seçili dosyaların üzerine yazılacak. '
                'Tarayıcının bağlantıya güvenmesi için istemci bilgisayarlarda sertifikaya güven tanımlamanız gerekir.',
                parent=self.root)
            if not confirmed:
                return
        if action == 'repair':
            self.tabs.select(self.resources_tab)
        self._start_task(action, values)

    def _start_task(self, action, values):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.status.set('İşlem başlatılıyor…')
        self.error_details.grid_remove()
        self.ready_url = ''
        self.last_error = ''
        self.archive_summary = ''
        try:
            self.task = start_task(action, values, self._notify, self._ask)
        except (OSError, LauncherError):
            self.status.set('İşlem başlatılamadı. Python ve kaynak klasörünü kontrol edin.')
            return False
        self._update_buttons()
        return True

    def _notify(self, kind, text):
        self.events.put((kind, text))

    def _show_error(self):
        messagebox.showerror('İşlem başarısız', self.last_error, parent=self.root)

    def _ask(self):
        answer = Queue(maxsize=1)
        self.events.put(('admin', answer))
        return answer.get()

    def _prompt_admin(self, answer):
        if self.closing or self.stopping or not self.task:
            answer.put(None)
            return
        dialog = self.admin = tk.Toplevel(self.root)
        dialog.title('İlk yönetici hesabı')
        dialog.transient(self.root)
        box = ttk.Frame(dialog, padding=16)
        box.grid()
        names = ('Kullanıcı adı', 'Parola', 'Parola tekrarı')
        fields = []
        for row, title in enumerate(names):
            ttk.Label(box, text=title).grid(row=row, column=0, sticky='w', padx=(0, 8))
            entry = ttk.Entry(box, show='' if row == 0 else '*')
            entry.grid(row=row, column=1, pady=3)
            fields.append(entry)
        notice = ttk.Label(box, text='Kullanıcı adında bir harf ve beş rakam kullanın.', wraplength=320)
        notice.grid(row=3, column=0, columnspan=2, sticky='w')

        def resolve(value):
            self.admin = None
            dialog.destroy()
            answer.put(value)

        def submit():
            try:
                admin = validate_admin(*(entry.get() for entry in fields))
            except FormError as error:
                notice.configure(text=str(error))
                return
            resolve((admin['username'], admin['password']))

        self.cancel_admin = lambda: resolve(None)
        ttk.Button(box, text='İptal', command=self.cancel_admin).grid(row=4, column=0, pady=(8, 0))
        ttk.Button(box, text='Hesap oluştur', command=submit).grid(row=4, column=1, pady=(8, 0))
        dialog.protocol('WM_DELETE_WINDOW', self.cancel_admin)
        dialog.bind('<Return>', lambda _: submit())
        dialog.bind('<Escape>', lambda _: self.cancel_admin())
        dialog.grab_set()
        fields[0].focus_set()

    def _update_buttons(self):
        for key, button in self.buttons.items():
            enabled = (bool(self.task) if key == 'stop' else bool(self.ready_url)
                       if key == 'browser' else not self.python_scanning
                       if key == 'python-refresh' else not self.task)
            button.state(['!disabled'] if enabled else ['disabled'])

    def stop(self):
        if self.task and not self.stopping:
            self.stopping = True
            if self.admin:
                self.cancel_admin()
            self.task.stop()
            self.status.set('İşlem durduruluyor…')
            self.buttons['stop'].state(['disabled'])

    def _browser(self):
        if self.ready_url:
            try:
                opened = webbrowser.open(self.ready_url)
            except (OSError, webbrowser.Error):
                opened = False
            if not opened:
                self.status.set('Tarayıcı açılamadı. Adres ' + self.ready_url)

    def _log_message(self, message):
        self.log.configure(state='normal')
        self.log.insert('end', message + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')
        self.status.set(message[:180])

    def drain(self):
        """Process queued worker notifications on Tk's thread until empty or destroyed."""
        while not self._callbacks.closed:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                return
            self._handle_event(kind, value)

    def _handle_event(self, kind, value):
        if kind == 'lan':
            self._apply_host_default(value)
        elif kind in ('python-scanning', 'python'):
            self._apply_python_scan(kind, value)
        elif kind in ('archive-availability', 'archive-history', 'archive-result'):
            self._handle_archive(kind, value)
        elif kind == 'admin':
            self._prompt_admin(value)
        elif kind == 'ready' and not self.closing:
            self._show_ready(value)
        elif kind == 'tls' and isinstance(value, dict):
            self._apply_tls(value)
        elif kind == 'done':
            self._finish_task(value)
        elif kind in ('status', 'error'):
            self._show_message(kind, value)

    def _apply_host_default(self, value):
        if self.profile == 'prod':
            self._capture()
        if not self.forms['prod']['host']:
            self.forms['prod']['host'] = value
            if self.profile == 'prod' and 'host' not in self.locked:
                self.variables['host'].set(value)

    def _apply_python_scan(self, kind, value):
        if kind == 'python-scanning':
            self.python_scan_message = value
            self._python_refresh_hint(False)
            return
        choices, self.python_scan_message = value
        self.python_scanning = False
        if choices is not None:
            self.interpreters = choices
        self._python_refresh_hint(False)
        if self.profile:
            self._show_python()
            self._update_buttons()

    def _handle_archive(self, kind, value):
        if kind == 'archive-availability':
            self.archive_available = value
            if self.profile:
                self._show_archive_tools()
        elif kind == 'archive-history' and self.archive_dialog and not self.closing:
            self.archive_dialog.append_page(value)
        elif kind == 'archive-result':
            message = value['message']
            path = value['path']
            self.archive_summary = message + (' ' + path if path else '')
            self._log_message(self.archive_summary)

    def _show_ready(self, value):
        url = _ready_url(value)
        first = url and url != self.ready_url
        self.ready_url = url
        self.status.set('Sunucu hazır. ' + url)
        self._update_buttons()
        if first:
            self._browser()

    def _apply_tls(self, value):
        for key in ('tls_cert_file', 'tls_key_file'):
            if key in value and key not in self.locked:
                self.variables[key].set(str(value[key]))
        self.save()

    def _finish_task(self, value):
        self.task = None
        stopped = self.stopping
        self.stopping = False
        self.ready_url = ''
        self._update_buttons()
        message = safe_text(value)
        if self.archive_dialog and not self.closing:
            self.archive_dialog.complete(self.last_error or (message if stopped else ''))
        self.status.set((self.last_error or self.archive_summary or message or 'İşlem tamamlandı.')[:180])
        if self.closing:
            self._callbacks.destroy()

    def _show_message(self, kind, value):
        message = safe_text(value, limit=len(value)) if isinstance(value, str) else ''
        self._log_message(message)
        if kind == 'error':
            self.last_error = message
            self.error_details.grid()

    def _poll(self):
        self.drain()
        if not self.closing or self.task:
            self._callbacks.after(75, self._poll)

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.save()
        if self.task:
            self.stop()
        else:
            self._callbacks.destroy()
