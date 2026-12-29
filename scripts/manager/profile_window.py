"""Profile-first desktop UI. Workers communicate with Tk only through the event queue."""
from __future__ import annotations

from collections import deque
import ipaddress
import os
from pathlib import Path
from queue import Empty, Queue, SimpleQueue
import socket
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from scripts.launcher.installation_profiles import installation_home
from scripts.launcher.model import LauncherError
from .tk_callbacks import WindowCallbacks
from . import preferences
from .profile_forms import action_button, build_database_form, build_operation_output, build_resources_form, build_server_form
from .profile_resources import python_choices
from .profile_runtime import env_fields, run_options, storage_paths
from .profile_state import require_separate_storage
from .profile_tasks import start_task
from .view_theme import configure_manager_styles
from .view_model import FormError, _ready_url, safe_text, validate_admin
from .view_widgets import ScrollPanel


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
        self.closing = False
        self.events = SimpleQueue()
        self.prompts = deque()
        self.interpreters = []
        self.python_scanning = False
        self.python_scan_message = ''
        self.python_feedback = tk.StringVar(root)
        load_error = ''
        self.saved = {}
        try:
            self.saved = preferences.load_preferences(preferences.preferences_home())
        except preferences.PreferencesError as error:
            load_error = error.message('load')
        self.forms = _profile_drafts(self.saved)
        root.title('AW Center Manager')
        root.rowconfigure(1, weight=1)
        root.columnconfigure(0, weight=1)
        root.protocol('WM_DELETE_WINDOW', self.close)
        configure_manager_styles(self)
        # Tk scales text after Windows DPI awareness is enabled. Scale the
        # initial workspace too, leaving room for the title bar and taskbar.
        scale = max(1, self._text_scale)
        width = min(round(830 * scale), root.winfo_screenwidth() - 40)
        height = min(round(720 * scale), root.winfo_screenheight() - 90)
        root.geometry(f'{width}x{height}')
        root.minsize(min(width, round(740 * scale)), min(height, round(660 * scale)))
        style = ttk.Style(root)
        # Clam otherwise replaces only the selected tab's padding and shifts its caption.
        style.map('Manager.TNotebook.Tab', padding=[('selected', (0, 13, 0, 12))])
        style.configure('Manager.Source.TRadiobutton', font=self._section_font)
        style.map('Manager.Source.TRadiobutton', foreground=[('selected', self._palette['accent'])])
        for component in ('TLabelframe', 'TLabelframe.Label', 'TCheckbutton', 'TRadiobutton'):
            style.configure(component, background=self._palette['background'], foreground=self._palette['foreground'],
                            font=self._body_font)
        root.configure(background=self._palette['background'])
        cards = ttk.Frame(root, padding=(12, 10, 12, 0))
        cards.grid(row=0, column=0, sticky='ew')
        self.selected = tk.StringVar(root)
        self.panels = {}
        for index, profile in enumerate(PROFILES):
            cards.columnconfigure(index, weight=1, uniform='profile')
            panel = ProfilePane(self, profile, cards, index)
            self.panels[profile] = panel
        last = self.saved.get('_last_form', self.saved.get('profile'))
        self.current = None
        self.select(last if last in PROFILES else 'dev')
        self.current.status.set(load_error)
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
        for panel in self.panels.values():
            panel._update_buttons()
        threading.Thread(target=_load_python_list, args=(self.events, refresh), daemon=True).start()

    def _python_refresh_hint(self, visible):
        self.python_feedback.set(self.python_scan_message or ('Kurulu Python listesini yenile' if visible else ''))

    def _discover_archive_git(self):
        from .archive import git_available

        self.events.put(('archive-availability', git_available(self.source)))

    def activate(self, settings=False):
        self.root.deiconify()
        self.root.lift()
        for panel in self.panels.values():
            if panel.admin:
                panel.admin.lift()

    def select(self, profile):
        if self.closing or profile not in self.panels:
            return
        if self.current:
            self.current.body.grid_remove()
        self.current = self.panels[profile]
        self.selected.set(profile)
        self.current.body.grid()
        previous = self.saved.get('_last_form')
        self.saved['_last_form'] = profile
        if previous in self.panels and previous != profile:
            self.save()

    def save(self):
        for panel in self.panels.values():
            panel._capture()
        self.saved['_profile_forms'] = self.forms
        try:
            preferences.save_preferences(preferences.preferences_home(), self.saved)
        except preferences.PreferencesError as error:
            self.current.status.set(error.message('save'))

    def drain(self):
        """All Tk operations run here. A prompt never steals another dialog's grab."""
        while not self._callbacks.closed:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == 'lan':
                self.panels['prod']._apply_host_default(value)
            elif kind in ('python-scanning', 'python'):
                self._apply_python_scan(kind, value)
            elif kind == 'archive-availability':
                for panel in self.panels.values():
                    panel._handle_archive(kind, value)
        for panel in self.panels.values():
            while not self._callbacks.closed:
                try:
                    kind, value = panel.events.get_nowait()
                except Empty:
                    break
                if kind in ('admin', 'reset', 'migration', 'transfer'):
                    self.prompts.append((panel, kind, value))
                else:
                    panel._handle_event(kind, value)
        while self.prompts and not self._callbacks.closed:
            panel, kind, value = self.prompts[0]
            if not self.closing and not panel.stopping and self.root.grab_current():
                break
            self.prompts.popleft()
            panel._handle_event(kind, value)

    def _apply_python_scan(self, kind, value):
        if kind == 'python-scanning':
            self.python_scan_message = value
        else:
            choices, self.python_scan_message = value
            self.python_scanning = False
            if choices is not None:
                self.interpreters = choices
            for panel in self.panels.values():
                panel._show_python()
                panel._update_buttons()
        self._python_refresh_hint(False)

    def _poll(self):
        self.drain()
        self._callbacks.after(75, self._poll)

    def finish_close(self):
        if self.closing and not any(panel.task for panel in self.panels.values()):
            self._callbacks.destroy()

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.save()
        for panel in self.panels.values():
            panel.stop()
        self.finish_close()


class ProfilePane:
    """Keep one form, queue, session and status card alive for each profile."""

    def __init__(self, owner, profile, cards, index):
        self.owner = owner
        self.root, self.source = owner.root, owner.source
        self.profile, self.forms = profile, owner.forms
        self.events = SimpleQueue()
        self.task = self.admin = self.archive_dialog = None
        self.archive_available = self.stopping = False
        self.archive_summary = self.ready_url = self.last_error = self.env_error = ''
        self.repair_summary = None
        self.run_options = None
        self.owns_doors = False
        self.locked, self.fields, self.buttons, self.pickers = {}, {}, {}, {}
        self.status = tk.StringVar(self.root)
        self.activity = tk.StringVar(self.root, value='Durduruldu')
        self.service = 'Django ve Vite' if profile == 'dev' else 'HTTPS'
        self.address = tk.StringVar(self.root, value=self.service)
        self.warning = tk.StringVar(self.root)
        self._build_card(cards, index)
        self.body = ttk.Frame(self.root, padding=(16, 8))
        self.body.grid(row=1, column=0, sticky='nsew')
        self.body.grid_remove()
        self.body.columnconfigure(0, weight=1)
        self.variables = {
            key: (tk.BooleanVar if isinstance(value, bool) else tk.StringVar)(self.root, value=value)
            for key, value in self.forms[profile].items()}
        ttk.Label(self.body, text=PROFILES[profile] + ' ayarları', font=owner._section_font).grid(
            row=0, column=0, sticky='w', pady=(0, 6))
        self.error_details = ttk.Button(self.body, text='Hata ayrıntıları', command=self._show_error)
        self.error_details.grid(row=0, column=0, sticky='e', pady=(0, 6))
        self.error_details.grid_remove()
        layout = ttk.Panedwindow(self.body, orient='vertical')
        layout.grid(row=1, column=0, sticky='nsew')
        self.body.rowconfigure(1, weight=1)
        self.tabs = tabs = ttk.Notebook(layout, style='Manager.TNotebook')
        layout.add(tabs, weight=1)
        server = ScrollPanel(tabs, padding=(12, 10))
        server.body.columnconfigure(1, weight=1)
        tabs.add(server, text='Sunucu')
        self.resources_tab = resources = ScrollPanel(tabs, padding=(12, 10))
        resources.body.columnconfigure(1, weight=1)
        tabs.add(resources, text='Kaynaklar')
        data = ScrollPanel(tabs, padding=(12, 10))
        tabs.add(data, text='Veritabanı')
        build_database_form(self, data.body)
        data.bind('<Map>', lambda _: self._refresh_storage())
        build_server_form(self, server.body)
        build_resources_form(self, resources.body)
        layout.add(build_operation_output(self, layout), weight=0)
        self._show_archive_tools()
        ttk.Label(self.body, textvariable=self.status, width=1, style='Manager.Muted.TLabel').grid(
            row=2, column=0, sticky='ew', pady=(6, 0))
        self._show_python()
        self.set_env(self.variables['env_file'].get())
        self._update_buttons()

    def _build_card(self, cards, index):
        card = ttk.Frame(cards, padding=(12, 10), style='Manager.Card.TFrame')
        card.grid(row=0, column=index, sticky='nsew', padx=4)
        card.columnconfigure(0, weight=1)
        self.selector = ttk.Radiobutton(card, text=PROFILES[self.profile], variable=self.owner.selected,
                                        style='Manager.Source.TRadiobutton', value=self.profile,
                                        command=lambda: self.owner.select(self.profile))
        self.selector.grid(row=0, column=0, sticky='w')
        ttk.Label(card, textvariable=self.activity, style='Manager.PanelMuted.TLabel').grid(row=0, column=0, sticky='e')
        ttk.Label(card, textvariable=self.address, style='Manager.Endpoint.TLabel').grid(row=1, column=0, sticky='w', pady=(2, 6))
        controls = ttk.Frame(card, style='Manager.Panel.TFrame')
        controls.grid(row=2, column=0, sticky='w')
        action_button(self, controls, 'run', 'Çalıştır', 0)
        self.buttons['run'].configure(style='Manager.Primary.TButton')
        self.buttons['stop'] = ttk.Button(controls, text='Durdur', command=self.stop)
        self.buttons['stop'].grid(row=0, column=1, padx=(6, 0))
        self.buttons['browser'] = ttk.Button(controls, text='Tarayıcıda aç', command=self._browser)
        self.buttons['browser'].grid(row=0, column=2, padx=(6, 0))
        self.warning_label = ttk.Label(card, textvariable=self.warning, style='Manager.Panel.TLabel', wraplength=310)
        self.warning_label.grid(row=3, column=0, sticky='w', pady=(5, 0))
        self.warning_label.grid_remove()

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
        if self.task or self.owner.closing or (kind != 'packages' and not self.archive_available):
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
        if self.task or self.owner.closing or (action != 'archive-packages' and not self.archive_available):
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
        for label, path in self.owner.interpreters:
            self.python_options[label] = str(path)
        selected = next((key for key, value in self.python_options.items() if value == current), current)
        if current and selected == current:
            self.python_options[current] = current
        self.python.configure(values=tuple(self.python_options))
        self.python_label.set(selected)

    def _python_selected(self, _event):
        self.variables['python_command'].set(self.python_options[self.python_label.get()])

    def _capture(self):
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
        self._refresh_storage()

    def _refresh_storage(self):
        if self.run_options:
            self.data_path.set(str(self.run_options.database))
            self.private_path.set(str(self.run_options.media))
            self.storage_note.set('Bu oturumun veri yolları gösteriliyor. Ayar değişiklikleri sonraki başlatmada uygulanır.')
            self._update_buttons()
            return
        draft = self.forms[self.profile]
        try:
            db, media, locked = storage_paths({**draft, 'profile': self.profile, 'source_root': str(self.source)})
        except (OSError, ValueError, LauncherError):
            self.data_path.set('')
            self.private_path.set('')
            self.storage_locked = bool(self.env_error)
            self.storage_note.set('Veri yolları okunamadı. Klasör seçimini ve .env dosyasını kontrol edin.')
        else:
            self.data_path.set(str(db))
            self.private_path.set(str(media))
            self.storage_locked = locked
            self.storage_note.set('Seçili .env veri yollarını belirliyor. Değiştirmek için .env seçimini temizleyin.'
                                  if locked else 'Klasör seçimi bu profile kaydedilir. Eski dosyalar taşınmaz. '
                                  'Boş bir klasörde Çalıştır yeni veritabanı oluşturur.')
        self._update_buttons()

    def _check_folders(self, folder):
        other = 'prod' if self.profile == 'dev' else 'dev'
        current = {**self.forms[self.profile], 'data_dir': folder}
        database, media, _ = storage_paths({**current, 'profile': self.profile, 'source_root': str(self.source)})
        opposite = {**self.forms[other], 'profile': other, 'source_root': str(self.source)}
        require_separate_storage(database, media, *storage_paths(opposite)[:2])

    def _change_folder(self, *, default=False):
        if self.task or self.storage_locked:
            return
        folder = '' if default else filedialog.askdirectory(parent=self.root, mustexist=True)
        if not default and not folder:
            return
        try:
            self._check_folders(folder)
        except (OSError, ValueError, LauncherError) as error:
            self.status.set(str(error) if isinstance(error, LauncherError) else 'Profil veri yolları doğrulanamadı.')
            return
        self.variables['data_dir'].set(folder)
        self.set_env(self.variables['env_file'].get())
        self.owner.save()

    def _open_folder(self):
        self._refresh_storage()
        database = self.data_path.get()
        if not database:
            return
        folder = Path(database).parent
        try:
            if not folder.is_dir():
                raise FileNotFoundError
            os.startfile(str(folder))
        except OSError:
            self.status.set('Klasör açılamadı. İlk kurulumda Çalıştır klasörü oluşturur.')

    def action(self, action):
        if self.task or self.owner.closing:
            return
        self.set_env(self.variables['env_file'].get())
        if self.env_error and action in ('run', 'tls', 'build', 'repair', 'reset', 'transfer'):
            self._show_message('error', self.env_error)
            return
        self.owner.save()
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
        if action == 'reset':
            try:
                self._check_folders(values['data_dir'])
            except (OSError, ValueError, LauncherError):
                self.status.set('Local ve Prod veri yollarının ayrı olduğunu doğrulayın. Sıfırlama durduruldu.')
                return
            values['reset_target'] = self.data_path.get()
        if action == 'transfer':
            selected = filedialog.askopenfilename(parent=self.root, title='Local kurtarma kopyasını seç',
                initialdir=installation_home() / 'recovery' / 'dev', filetypes=[('SQLite kurtarma kopyası', 'database.sqlite3')])
            if not selected:
                return
            values['snapshot'] = selected
        self._start_task(action, values)

    def _reserve_run(self, values):
        options = run_options(values)
        other = self.owner.panels['prod' if self.profile == 'dev' else 'dev']
        active = other.run_options
        if active:
            ports = options.overlapping_ports(active)
            if ports:
                numbers = ', '.join(map(str, sorted(ports)))
                raise LauncherError(f'{PROFILES[other.profile]} çakışan adreste şu portları kullanıyor: {numbers}.')
            require_separate_storage(options.database, options.media, active.database, active.media)
        self.run_options = options
        values['run_storage'] = [str(options.database), str(options.media)]
        self._refresh_storage()
        self.owns_doors = options.doors and not other.owns_doors
        # A later ENV edit must never promote the second worker to DOORS.
        values['exclude_doors'] = not self.owns_doors
        if options.doors and not self.owns_doors:
            message = f'DOORS {PROFILES[other.profile]} için ayrıldı. Bu profil DOORS olmadan çalışacak.'
            self.warning.set(f'DOORS kapalı · {PROFILES[other.profile]} önce başlatıldı')
            self.warning_label.grid()
            self._log_message(message)

    def _release_run(self):
        self.run_options = None
        self.owns_doors = False
        self.warning.set('')
        self.warning_label.grid_remove()
        self.address.set(self.service)
        self.ready_url = ''
        self._refresh_storage()

    def _start_task(self, action, values):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.status.set('İşlem başlatılıyor…')
        self.error_details.grid_remove()
        self.last_error = ''
        self.archive_summary = ''
        self.repair_summary = '' if action in ('repair', 'transfer') else None
        try:
            if action == 'run':
                self._reserve_run(values)
            self.task = start_task(action, values, self._notify, self._ask)
        except (OSError, ValueError, LauncherError) as error:
            self._release_run()
            self._show_message('error', str(error) if isinstance(error, LauncherError) else
                               'İşlem başlatılamadı. Python ve kaynak klasörünü kontrol edin.')
            return False
        self.activity.set('Başlatılıyor' if action == 'run' else 'İşlem sürüyor')
        self._update_buttons()
        return True

    def _notify(self, kind, text):
        self.events.put((kind, text))

    def _show_error(self):
        messagebox.showerror(f'{PROFILES[self.profile]} · İşlem başarısız', self.last_error, parent=self.root)

    def _ask(self, *, reset=None, migration=None, transfer=None):
        answer = Queue(maxsize=1)
        if reset is not None:
            self.events.put(('reset', (reset, answer)))
        elif migration is not None:
            self.events.put(('migration', (migration, answer)))
        elif transfer is not None:
            self.events.put(('transfer', (transfer, answer)))
        else:
            self.events.put(('admin', answer))
        return answer.get()

    def _confirm_database_change(self, kind, prompt, answer):
        confirmed = False
        try:
            if (self.owner.closing or self.stopping or not self.task or prompt['profile'] != self.profile
                    or prompt['database'] != self.data_path.get()):
                return
            name = PROFILES[self.profile]
            paths = f'{prompt["database"]}\n\nDoğrulanan yedek\n{prompt["backup"]}\n\n'
            if kind == 'transfer':
                title = 'Local profilini yeni veritabanına geçir'
                message = (f'{prompt["summary"]}\n\nMevcut Local veritabanı\n{paths}'
                           f'Yeni veritabanı\n{prompt["target"]}\n\n'
                           'Local profili doğrulanan yeni veritabanını kullansın mı?')
            elif kind == 'migration':
                title = f'{name} veritabanını güncelle'
                message = (f'{name} profilinde {prompt["count"]} migration ayrı bir kopyada başarıyla denendi.\n\n'
                           f'Asıl veritabanı\n{paths}'
                           'Güncelleme başarısız olursa Manager bu yedeği otomatik geri yüklemeyi deneyecek.\n\n'
                           'Migration’lar asıl veritabanına uygulansın mı?')
            else:
                title = f'{name} veritabanını sıfırla'
                message = (f'{name} profilinin tüm kayıtları ve kullanıcıları yeni bir veritabanıyla değiştirilecek.\n'
                           f'{paths}Özel dosyalar korunur. Yeni bir yönetici hesabı oluşturmanız gerekecek.\n\n'
                           'Sıfırlamayı onaylıyor musunuz?')
            confirmed = messagebox.askyesno(title, message, icon='warning', default='no', parent=self.root)
        finally:
            answer.put(confirmed)

    def _prompt_admin(self, answer):
        if self.owner.closing or self.stopping or not self.task:
            answer.put(None)
            return
        dialog = self.admin = tk.Toplevel(self.root)
        dialog.title(f'{PROFILES[self.profile]} · İlk yönetici hesabı')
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
                       if key == 'browser' else not self.owner.python_scanning
                       if key == 'python-refresh' else not self.task)
            if key in ('change-folder', 'default-folder'):
                enabled = enabled and not self.storage_locked
            if key == 'open-folder':
                enabled = bool(self.data_path.get()) and (not self.task or self.run_options is not None)
            if key == 'reset':
                enabled = enabled and bool(self.data_path.get())
            button.state(['!disabled'] if enabled and not self.stopping and not self.owner.closing else ['disabled'])

    def stop(self):
        if self.task and not self.stopping:
            self.stopping = True
            if self.admin:
                self.cancel_admin()
            self.task.stop()
            self.status.set('İşlem durduruluyor…')
            self.activity.set('Durduruluyor')
            self._update_buttons()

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
        self.status.set(message.partition("\n")[0][:180])

    def _handle_event(self, kind, value):
        if kind in ('archive-availability', 'archive-history', 'archive-result'):
            self._handle_archive(kind, value)
        elif kind == 'admin':
            self._prompt_admin(value)
        elif kind in ('reset', 'migration', 'transfer'):
            self._confirm_database_change(kind, *value)
        elif kind == 'ready' and not self.stopping and not self.owner.closing:
            self._show_ready(value)
        elif kind == 'health' and self.ready_url and not self.stopping:
            self.activity.set('Hazır' if value == 'ready' else 'Hizmet hazır değil')
        elif kind == 'tls' and isinstance(value, dict):
            self._apply_tls(value)
        elif kind == 'storage':
            self._refresh_storage()
        elif kind == 'done':
            self._finish_task(value)
        elif kind in ('status', 'error'):
            self._show_message(kind, value)

    def _apply_host_default(self, value):
        self._capture()
        if not self.forms['prod']['host']:
            self.forms['prod']['host'] = value
            if 'host' not in self.locked:
                self.variables['host'].set(value)

    def _handle_archive(self, kind, value):
        if kind == 'archive-availability':
            self.archive_available = value
            self._show_archive_tools()
        elif kind == 'archive-history' and self.archive_dialog and not self.owner.closing:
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
        self.activity.set('Hazır')
        self.address.set(url)
        self.status.set('Sunucu hazır. ' + url)
        self._update_buttons()
        if first:
            self._browser()

    def _apply_tls(self, value):
        for key in ('tls_cert_file', 'tls_key_file'):
            if key in value and key not in self.locked:
                self.variables[key].set(str(value[key]))
        self.owner.save()

    def _finish_task(self, value):
        self.task = None
        stopped = self.stopping
        self.stopping = False
        self._release_run()
        self.activity.set('Hata' if self.last_error else 'Durduruldu')
        self._update_buttons()
        message = safe_text(value)
        if self.archive_dialog and not self.owner.closing:
            self.archive_dialog.complete(self.last_error or (message if stopped else ''))
        summary = self.archive_summary or (self.repair_summary if not stopped else '')
        self.status.set((self.last_error or summary or message or 'İşlem tamamlandı.').partition('\n')[0][:180])
        self.owner.finish_close()

    def _show_message(self, kind, value):
        message = safe_text(value, limit=len(value)) if isinstance(value, str) else ''
        self._log_message(message)
        if kind == 'error':
            self.activity.set('Hata')
            self.last_error = message
            self.error_details.grid()
        elif self.repair_summary is not None:
            self.repair_summary = message
