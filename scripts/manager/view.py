"""Native Turkish desktop view; all installation work belongs to the controller."""

from __future__ import annotations

from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from threading import Thread
from typing import Callable
import webbrowser

from .tk_callbacks import WindowCallbacks
from .view_model import (DEFAULT_VALUES, PROFILE_OVERRIDE_FIELDS, FormError, ManagerTaskStates,
                         normalize_values, safe_text, validate_admin)
from .view_layout import DISPLAY_ACTION_LABELS, build_manager_layout


_TASK_STATUSES = {"running": "Çalışıyor", "ready": "Hazır / çalışıyor", "stopping": "Durduruluyor",
                  "degraded": "Sağlık sorunu",
                  "finishing": "Tamamlanıyor", "done": "Tamamlandı", "failed": "Başarısız",
                  "cancelled": "Durduruldu"}


class ManagerWindow:
    """Render safe structured events on the Tk thread without launching processes.

    The controller owns worker lifetime, cancellation, and close confirmation.
    Call ``handle_event`` and ``set_busy`` only from the Tk event loop.
    """

    _advanced_fields = frozenset({"profile", "source_root", "host", "backend_port", "tls_cert_file", "tls_key_file",
                                  "frontend_port", "install_node",
                                  "install_python", "python_command", "node_command", "env_file"})

    def __init__(self, root, on_action: Callable, on_stop: Callable,
                 on_close: Callable, source_root=None, *, initial_values=None):
        self.root = root
        self._callbacks = WindowCallbacks.for_window(self.root)
        self.on_action = on_action
        self.on_stop = on_stop
        self.task_states = ManagerTaskStates()
        self.on_open: Callable | None = None
        self.on_inspect = self.on_exit = None
        self._inspection_job = None
        self._admin_dialogs: dict[str, dict] = {}
        self._progress_running = False
        self._refresh_job = None
        self._rendered_report = None
        self._rendered_controls = None
        self._rendered_status_tile = None
        self._error_editing_field = ''
        values = {**DEFAULT_VALUES, **(initial_values or {})}
        self._editing_profile = values['profile']
        self._profile_overrides = {
            profile: {key: values.get(f'{profile}_{key}', '') for key in PROFILE_OVERRIDE_FIELDS}
            for profile in ('dev', 'prod')}
        self.variables = {key: (tk.BooleanVar(root, value=value) if isinstance(value, bool)
                                else tk.StringVar(root, value=value))
                          for key, value in values.items() if key in DEFAULT_VALUES}
        from .paths import default_source_root
        self._default_source_root = str(source_root or default_source_root())
        self._detected_sources: dict[str, str] = {}
        self.variables["source_root"].set(self._default_source_root)
        self._controls: list[ttk.Widget] = []
        self._fields: dict[str, ttk.Entry] = {}
        self._field_titles: dict[str, str] = {}
        self._field_rows: dict[str, list[ttk.Widget]] = {}
        self._pickers: dict[str, ttk.Button] = {}
        self._field_tabs: dict[str, ttk.Frame] = {}
        self._wrapping: list[ttk.Label] = []
        self.status_var = tk.StringVar(root, value=self.state.status)
        self.error_var = tk.StringVar(root)
        self.error_remedy_var = tk.StringVar(root)
        self.source_help_var = tk.StringVar(root)
        self.source_path_var = tk.StringVar(root)
        self._update_source_path()
        self.advanced_var = tk.BooleanVar(root, value=False)
        self.summary_title_var = tk.StringVar(root)
        self.summary_context_var = tk.StringVar(root)
        self.task_count_var = tk.StringVar(root)
        root.title("AW Center Manager")
        root.minsize(700, 560)
        root.geometry(f"{min(1000, root.winfo_screenwidth() - 60)}x{min(820, root.winfo_screenheight() - 100)}")
        root.protocol("WM_DELETE_WINDOW", on_close)
        build_manager_layout(self)
        self.variables["profile"].trace_add("write", lambda *_: self._profile_changed())
        self.variables['source_root'].trace_add('write', lambda *_: self._source_changed())
        self.variables['validation_policy'].trace_add('write', lambda *_: self._policy_changed())
        self.variables["source_mode"].trace_add("write", lambda *_: self._update_controls())
        self.variables["install_python"].trace_add("write", lambda *_: self._update_controls())
        self.variables["install_node"].trace_add("write", lambda *_: self._update_controls())
        root.bind("<Control-r>", lambda _event: self._retry())
        for number, tab in enumerate((self.run_tab, self.source_tab, self.report_tab), start=1):
            root.bind(f"<Control-Key-{number}>", lambda _event, selected=tab: self.tabs.select(selected))
        for key in (self._advanced_fields | {'assets', 'feature_catalog'}) - {'profile', 'source_root', 'validation_policy'}:
            self.variables[key].trace_add('write', lambda *_: self._update_controls())
        self._update_controls()
        # Some Tk versions defer ttk::ThemeChanged until idle. Finish it while
        # this interpreter is alive, even if the window closes before mainloop.
        root.update_idletasks()
        self._callbacks.after(1000, self._tick_progress)

    def _schedule_inspection(self):
        if self._inspection_job is not None:
            self._callbacks.cancel(self._inspection_job)
        def inspect():
            self._inspection_job = None
            if self.on_inspect:
                self.on_inspect()
        self._inspection_job = self._callbacks.after(250, inspect)

    def _source_changed(self):
        self.variables['validation_policy'].set('developer')
        self.variables['source_selection'].set('explicit' if self.variables['source_root'].get().strip() else 'automatic')
        self._detected_sources.clear()
        self._update_source_path()
        self._update_controls()
        self._schedule_inspection()

    def _policy_changed(self):
        self._update_controls()
        self._schedule_inspection()

    def _update_source_path(self, detected_source=None):
        """Display worker-resolved paths without doing filesystem work on Tk."""
        selected = self.variables['source_root'].get().strip()
        source = selected or self._default_source_root
        if self.variables['source_selection'].get() == 'automatic':
            profile = self.variables['profile'].get()
            if detected_source:
                self._detected_sources[profile] = detected_source
            source = self._detected_sources.get(profile, source)
        self.source_path_var.set('Kullanılacak kaynak: ' + safe_text(source, limit=8192))

    def _tick_progress(self):
        import time
        state = self._visible_state()
        if state and state.busy:
            elapsed = max(0, int(time.monotonic() - state.started_at))
            self.status_var.set(f'{state.status} · {elapsed // 60:02d}:{elapsed % 60:02d}')
        self._callbacks.after(1000, self._tick_progress)

    def form_values(self, *, include_profiles=False):
        """Snapshot the current form. Only preference storage needs both profiles."""
        values = {key: variable.get() for key, variable in self.variables.items()}
        if include_profiles:
            for profile, overrides in self._profile_overrides.items():
                inputs = values if profile == self._editing_profile else overrides
                values.update({f'{profile}_{key}': inputs[key] for key in PROFILE_OVERRIDE_FIELDS})
        return values

    def form_values_for(self, profile):
        values = self.form_values()
        if profile != values['profile']:
            values.update(self._profile_overrides[profile], profile=profile)
        return values

    @property
    def state(self):
        return self.task_states.current

    def _visible_state(self):
        """Main feedback follows its profile; Details follows the selected report."""
        if self.tabs.select() != str(self.run_tab):
            return self.state
        profile = self.variables['profile'].get()
        general = self.task_states.general
        if (self.selected_task_id() is None and general.error_message
                and general.last_values.get('profile', 'dev') == profile):
            return general
        task_id = self.task_states.profile_presentation(profile)['task_id']
        if task_id:
            return self.task_states.states[task_id]
        for task in reversed(list(self.task_states.tasks.values())):
            if task['profile'] == profile and task['action'] in {'ensure', 'start', 'provision'}:
                return self.task_states.states[task['id']]
        return None

    def _tab_changed(self, _event=None):
        selected = self.tabs.select()
        for tab, (normal, active) in zip(self.tabs.tabs(), self._tab_icon_images):
            self.tabs.tab(tab, image=active if tab == selected else normal)
        if hasattr(self, "report_text") and selected == str(self.report_tab):
            self._render_report()
        if hasattr(self, 'action_buttons'):
            self._update_settings(self._profile_presentation()['status'])
            self._refresh()

    def _open_task_report(self, event):
        if self.task_tree.identify_region(event.x, event.y) != "cell" or self.task_tree.identify_column(event.x) != "#4":
            return
        task_id = self.task_tree.identify_row(event.y)
        if task_id in self.task_states.tasks:
            self.task_states.select(task_id)
            self._sync_task_selection()
            self._refresh()
            self.tabs.select(self.report_tab)
            self._render_report()

    def _set_advanced(self, expanded: bool):
        self.advanced_var.set(expanded)
        self.advanced_button.configure(text="Ayarları kapat" if expanded else "Ayarlar")
        self._update_settings(self._profile_presentation()['status'])

    def _update_settings(self, status):
        expanded = self.advanced_var.get()
        new_production = self.variables['profile'].get() == 'prod' and status == 'not_installed'
        self.run_settings.grid() if expanded or new_production else self.run_settings.grid_remove()
        for button in self._navigation_buttons:
            button.grid() if expanded or self.tabs.select() != str(self.run_tab) else button.grid_remove()
        for widget in self._optional_rows:
            widget.grid() if expanded else widget.grid_remove()

    def _toggle_advanced(self):
        self._set_advanced(not self.advanced_var.get())

    def _profile_changed(self):
        selected = self.variables['profile'].get()
        if selected != self._editing_profile:
            self._profile_overrides[self._editing_profile] = {
                key: self.variables[key].get() for key in PROFILE_OVERRIDE_FIELDS}
            self._editing_profile = selected
            for key, value in self._profile_overrides[selected].items():
                self.variables[key].set(value)
        self.variables['validation_policy'].set('developer')
        self._update_source_path()
        self._refresh()
        self._schedule_inspection()


    def _set_error_description(self, state):
        message, remedy = state.error_message, state.error_remedy
        if state.error_code in {'production_settings_required', 'tls_file_missing', 'tls_file_unavailable'}:
            instructions = {
                'tls_cert_file': ('Sunucu sertifikası eksik.', 'Sunucu sertifikanızın dosyasını seçin.'),
                'tls_key_file': ('Sertifikanın özel anahtarı eksik.', 'Sunucu sertifikanıza ait özel anahtar dosyasını seçin.'),
                'host': ('Sunucunun ağ adresi eksik.', 'Sunucunun sabit IPv4 adresini girin.'),
            }
            message, remedy = instructions.get(state.error_field, (message, remedy))
        if state.error_code in {'manager_action_failed', 'operation_failed'}:
            message = 'AW Center işlemi tamamlayamadı.'
            remedy = 'Sistem yöneticinizden yardım isteyin. Destek bilgisini kopyala düğmesiyle hata kodunu paylaşabilirsiniz.'
        if (message, remedy) != (self.error_var.get(), self.error_remedy_var.get()):
            self.error_var.set(message)
            self.error_remedy_var.set(remedy)
            self.error_text.configure(state='normal')
            self.error_text.delete('1.0', 'end')
            self.error_text.insert('1.0', message + '\n' + remedy)
            self.error_text.configure(state='disabled')
            self.error_text.yview_moveto(0)

    def _copy_support(self):
        state = self._visible_state()
        if not state or not state.error_message:
            return
        # Free-form event text and the report may contain paths or internal host
        # names. Support needs only the machine code and the affected operation.
        code = state.error_code if re.fullmatch(r'[a-z][a-z0-9_]{0,99}', state.error_code) else 'manager_error'
        description = {'ensure': 'AW Center açılırken işlem tamamlanamadı.',
                       'start': 'AW Center başlatılamadı.', 'provision': 'AW Center kurulumu tamamlanamadı.',
                       'doctor': 'Ortam kontrolü tamamlanamadı.', 'bundle': 'Çevrimdışı paket hazırlanamadı.',
                       'test-sources': 'Paket kaynakları kontrol edilemedi.'}.get(state.last_action, 'İşlem tamamlanamadı.')
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(f'{code}\n{description}')
        except tk.TclError:
            self.status_var.set(f'Panoya erişilemedi. Sistem yöneticinize {code} kodunu bildirin.')
            return
        self.status_var.set('Hata kodu ve kısa açıklama panoya kopyalandı.')

    def _update_error_field(self, state):
        field = state.error_field if state else ''
        original = self._fields.get(field)
        if (not isinstance(original, ttk.Entry) or original.instate(['disabled'])
                or state.last_values.get('profile', 'dev') != self.variables['profile'].get()):
            self._error_editing_field = ''
            self.error_field_frame.grid_remove()
            return
        self.error_field_label.configure(text=self._field_titles[field])
        self.error_entry.configure(textvariable=self.variables[field])
        self.error_field_frame.grid()
        if field in self._pickers:
            caption = {'tls_cert_file': 'Sertifikayı seç', 'ca_file': 'Sertifikayı seç',
                       'tls_key_file': 'Özel anahtarı seç', 'offline_dir': 'Paket klasörünü seç',
                       'env_file': 'Ayar dosyasını seç'}.get(field, self._pickers[field].cget('text'))
            self.error_picker.configure(text=caption, command=self._pickers[field].invoke)
            self.error_picker.grid()
        else:
            self.error_picker.grid_remove()
        if self._error_editing_field != field:
            self.error_entry.focus_set()
        self._error_editing_field = field

    def _pick(self, key, kind):
        options = {"parent": self.root, "title": self._field_titles[key]}
        if kind == "directory":
            value = filedialog.askdirectory(**options, mustexist=(key != "output"))
        else:
            patterns = {"archive": [("Runtime arşivi", "*.zip *.tgz *.tar.gz")], "certificate": [("PEM / sertifika", "*.pem *.crt *.cer"), ("Tüm dosyalar", "*")],
                        "python": [("Python yorumlayıcısı", "python*.exe"), ("Tüm dosyalar", "*")],
                        "node": [("Node.js", "node.exe"), ("Tüm dosyalar", "*")],
                        "environment": [("Ortam dosyası", ".env *.env *.env.*"), ("Tüm dosyalar", "*")],
                        "key": [("PEM / özel anahtar", "*.pem *.key"), ("Tüm dosyalar", "*")],
                        "catalog": [("JSON kataloğu", "*.json"), ("Tüm dosyalar", "*")]}
            value = filedialog.askopenfilename(**options, filetypes=patterns[kind])
        if value:
            self.variables[key].set(value)
            if key == "offline_dir":
                self.variables["source_mode"].set("offline")

    def _dispatch(self, action, values=None):
        try:
            selected = values if values is not None else self.form_values()
            submitted = normalize_values(action, selected)
        except FormError as error:
            self._show_form_error(error, action)
            return
        self.task_states.general.record_action(action, submitted)
        self.task_states.general.busy = False
        self._refresh()
        try:
            self.on_action(action, submitted)
        except Exception:
            # Tk's default callback traceback could expose exception payloads.
            self.handle_event({"type": "error", "code": "manager_action_failed", "message": "İşlem başlatılamadı.", "remedy": "Güvenli raporu inceleyip işlemi yeniden deneyin."})
            self.handle_event({"type": "done", "ok": False})

    def _show_form_error(self, error, action='ensure'):
        self.task_states.general.last_action = action
        self.task_states.general.last_values = {'profile': self.variables['profile'].get()}
        self.handle_event({"type": "error", "code": "invalid_form", "field": error.field,
                           "message": str(error), "remedy": "Aşağıdaki alanı düzeltip Yeniden dene’ye basın."})

    def _retry(self):
        state = self._visible_state()
        action = state.last_action if state else None
        if not action:
            return
        values = state.last_values
        if action in {'ensure', 'start', 'provision'}:
            action = 'ensure'
            current = self.form_values()
            if current['profile'] == values.get('profile', 'dev'):
                values = current
        elif action == 'bundle' or ((action == 'test-sources' or state.error_field)
                                    and self.variables['profile'].get() == values.get('profile', 'dev')):
            values = self.form_values()
        self._dispatch(action, values)

    def _profile_presentation(self):
        presentation = self.task_states.profile_presentation(self.variables['profile'].get())
        if presentation['action'] == 'open':
            state = self.task_states.states[presentation['task_id']]
            current = normalize_values('start', self.form_values())
            fields = self._advanced_fields | {'validation_policy', 'source_selection', 'assets', 'feature_catalog'}
            if any(current.get(key, DEFAULT_VALUES[key]) != state.last_values.get(key, DEFAULT_VALUES[key])
                   for key in fields):
                return {**presentation, 'action': 'ensure', 'label': 'Durdur, uygula ve aç'}
        return presentation

    def _primary_action(self):
        action = self._profile_presentation()['action']
        if action == 'open':
            self._open_ready()
        elif action:
            self._dispatch(action)

    def _stop_profile(self):
        task = self._profile_presentation()['task_id']
        if task:
            self.on_stop(task)

    def _copy_report(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.state.report())
        except tk.TclError:
            self.status_var.set("Panoya erişilemedi. Rapor sekmesindeki metni seçip kopyalayabilirsiniz.")
            return
        self.status_var.set("Güvenli durum raporu panoya kopyalandı.")

    def _copy_ready_address(self):
        url = self.task_states.profile_presentation(self.variables['profile'].get())['url']
        if not url:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(url)
        except tk.TclError:
            self.status_var.set(f"Adresi tarayıcınıza yazın: {url}")
            return
        self.status_var.set("Bağlantı kopyalandı.")

    def _open_ready(self):
        presentation = self._profile_presentation()
        url = presentation['url']
        if not url:
            return
        if self.on_open:
            self.on_open(url, presentation['task_id'])
        else:
            Thread(target=self._open_browser, args=(url,), daemon=True).start()

    @staticmethod
    def _open_browser(url):
        try:
            webbrowser.open(url, new=2)
        except Exception:
            pass  # Browser helpers must never log a host exception or touch Tk.

    def _wrap_changed(self, event):
        width = max(120, event.width)
        if int(event.widget.cget("wraplength")) != width:
            event.widget.configure(wraplength=width)

    def _update_controls(self):
        selected = self.task_states.tasks.get(self.selected_task_id(), {})
        profile_state = self._profile_presentation()
        visible = self._visible_state()
        presentation = (self.variables["profile"].get(), self.variables["source_mode"].get(),
                        self.variables["validation_policy"].get(), self.variables["source_selection"].get(),
                        self.variables['install_python'].get(), selected.get("status"),
                        self.variables['install_node'].get(),
                        bool(visible and visible.last_action), tuple(profile_state.items()))
        if presentation == self._rendered_controls:
            self._update_summary()
            self._paint_status_tile()
            return
        self._rendered_controls = presentation
        for control in self._controls:
            control.configure(state="normal")
        profile = self.variables["profile"].get()
        self._update_settings(profile_state['status'])
        self._field_titles['host'] = 'Sabit IPv4' if profile == 'prod' else 'Sunucu adresi'
        self.host_label.configure(text=self._field_titles['host'])
        self.tls_frame.grid() if profile == 'prod' else self.tls_frame.grid_remove()
        self.production_help.grid() if profile == 'prod' else self.production_help.grid_remove()
        mode = self.variables["source_mode"].get()
        disabled = {"frontend_port"} if profile == "prod" else {"tls_cert_file", "tls_key_file"}
        if self.variables['install_python'].get():
            disabled.add('python_command')
        if self.variables['install_node'].get():
            disabled.add('node_command')
        if mode == "offline":
            disabled.update({"repository", "python_index_url", "npm_registry_url"})
        for key, widgets in self._field_rows.items():
            for widget in widgets:
                widget.grid_remove() if key in disabled else widget.grid()
        for key in disabled:
            self._fields[key].configure(state="disabled")
            if key in self._pickers:
                self._pickers[key].configure(state="disabled")
        for button in self.action_buttons.values():
            button.configure(state="normal")
        selected = self.task_states.tasks.get(self.selected_task_id(), {})
        self.stop_button.configure(state="normal" if selected.get("status") in ManagerTaskStates.ACTIVE_STATUSES else "disabled")
        self.banner_stop_button.configure(state="normal" if profile_state['task_id'] else "disabled")
        self.banner_stop_button.grid() if profile_state['task_id'] else self.banner_stop_button.grid_remove()
        self.retry_button.configure(state="normal" if visible and visible.last_action else "disabled")
        if profile_state['url']:
            self.copy_address_button.configure(text='Ekip bağlantısını kopyala' if profile == 'prod' else 'Adresi kopyala')
            self.copy_address_button.grid()
        else:
            self.copy_address_button.grid_remove()
        self.report_open_button.configure(state="normal" if profile_state['url'] else "disabled")
        self.action_buttons['start'].configure(text=profile_state['label'],
            state="normal" if profile_state['action'] else "disabled")
        self.action_buttons['start'].grid()
        self.source_help_var.set({
            "online": "Doğrulanmış yerel paketler kullanılır; eksikler için önce genel internet, ardından seçilen kurumsal kaynaklar denenir.",
            "restricted": "Önce doğrulanmış yerel paketler, sonra seçilen depolar ve genel internet kaynakları otomatik denenir. Geçici bağlantı hataları yeniden denenir; yalnız çözülemeyen ihtiyaçlar bildirilir.",
            "corporate": "Açıkça belirttiğiniz kurumsal HTTPS depoları veya yerel paket dizinleri kullanılır. CA dosyasını gerekiyorsa seçin.",
            "offline": "Ağ kullanılmaz. EXE yanındaki doğrulanmış paketler otomatik bulunur; başka bir paket dizini de seçebilirsiniz.",
        }.get(mode, "Kaynak modu seçin."))
        self._update_summary()
        self._paint_status_tile()

    def _paint_status_tile(self):
        """Decorative state icon; the adjacent text always explains its meaning."""
        profile = self._profile_presentation()
        state = (profile['status'] in {'blocked', 'degraded'}, bool(profile['url']), bool(profile['task_id']))
        if state == self._rendered_status_tile:
            return
        self._rendered_status_tile = state
        tile, size = self.status_tile, round(42 * self._text_scale)
        tile.delete('all')
        r = size / 4
        tile.create_polygon(r, 0, size-r, 0, size, 0, size, r, size, size-r,
                            size, size, size-r, size, r, size, 0, size, 0, size-r,
                            0, r, 0, 0, smooth=True, fill=self._palette['soft'], outline='')
        color = self._palette['accent']
        tile.create_oval(size*.24, size*.24, size*.76, size*.76, outline=color, width=2)
        if state[0]:
            tile.create_text(size/2, size/2, text='!', font=self._section_font, fill=color)
        elif state[1]:
            tile.create_line(size*.35, size*.5, size*.46, size*.61, size*.67, size*.39,
                             fill=color, width=2, capstyle='round', joinstyle='round')
        elif state[2]:
            tile.create_text(size/2, size/2-2, text='…', font=self._body_font, fill=color)

    def _update_summary(self):
        """The profile dashboard stays independent of the selected task report."""
        tasks = self.task_states.tasks
        active = sum(task["status"] in ManagerTaskStates.ACTIVE_STATUSES for task in tasks.values())
        self.task_count_var.set(f"{active} aktif · {len(tasks)} işlem" if tasks else "Henüz işlem yok")
        current = self._profile_presentation()
        name = 'Geliştirme' if self.variables['profile'].get() == 'dev' else 'Üretim'
        descriptions = {'not_installed': 'kurulumu gerekli', 'stopped': 'profili kayıtlı', 'unverified': 'profili kayıtlı',
            'incomplete': 'kurulumu tamamlanmalı', 'blocked': 'kurulumu engellendi',
            'inspecting': 'ortamı denetleniyor', 'degraded': 'ortamında sağlık sorunu',
            'running': 'işlemi sürüyor', 'finishing': 'işlemi tamamlanıyor', 'stopping': 'ortamı durduruluyor'}
        self.summary_title_var.set(f"{name} {descriptions.get(current['status'], 'ortamı başlatılıyor')}")
        self.summary_context_var.set('')
        if current['url']:
            from urllib.parse import urlsplit
            endpoint = urlsplit(current['url'])
            self.summary_title_var.set(f"{name} ortamı çalışıyor")
            self.summary_context_var.set(f"{endpoint.scheme}://{safe_text(endpoint.netloc, limit=120)}")

        policy = self.variables['validation_policy'].get()
        active = self.task_states.states.get(current['task_id'])
        active_policy = active.last_values.get('validation_policy', 'managed') if active else policy
        label = 'Hızlı kontrol' if active_policy == 'developer' else 'Kapsamlı denetim'
        if active_policy != policy:
            label += ' · Seçim: ' + ('Hızlı kontrol' if policy == 'developer' else 'Kapsamlı denetim')
        self.summary_context_var.set(' · '.join(filter(None, (label, self.summary_context_var.get()))))

    def set_busy(self, busy: bool):
        """Compatibility hook; input controls remain usable during operations."""
        self.state.busy = bool(busy)
        self._refresh()

    def _refresh(self):
        if self._refresh_job is not None:
            self._callbacks.cancel(self._refresh_job)
            self._refresh_job = None
        state = self._visible_state()
        task_id = (self._profile_presentation()['task_id'] if self.tabs.select() == str(self.run_tab)
                   else self.selected_task_id())
        status = self.task_states.tasks.get(task_id, {}).get('status')
        # A ready server remains controller-owned, but its startup has finished.
        # Progress is presentation state and must not change lifecycle fencing.
        progressing = bool(state and state.busy and status not in {'ready', 'degraded'})
        if progressing != self._progress_running:
            if progressing:
                self.progress.grid()
                self.progress.start(15)
            else:
                self.progress.stop()
                self.progress.grid_remove()
            self._progress_running = progressing
        self.status_var.set(state.status if state else '')
        if state and state.error_message:
            self._set_error_description(state)
            self.error_frame.grid()
            self._update_error_field(state)
        else:
            self.error_var.set("")
            self.error_remedy_var.set("")
            self._error_editing_field = ''
            self.error_field_frame.grid_remove()
            self.error_frame.grid_remove()
        if self.tabs.select() == str(self.report_tab):
            self._render_report()
        self._update_controls()

    def _render_report(self):
        report = self.state.report()
        identity = (self.selected_task_id(), report)
        if identity == self._rendered_report:
            return
        same_task = self._rendered_report is not None and self._rendered_report[0] == identity[0]
        position = self.report_text.yview()[0] if same_task else 0
        self._rendered_report = identity
        self.report_text.configure(state="normal")
        self.report_text.delete("1.0", "end")
        self.report_text.insert("1.0", report)
        self.report_text.configure(state="disabled")
        self.report_text.yview_moveto(position)

    def handle_event(self, event: dict):
        if (event.get('type') == 'status' and isinstance(event.get('offline_root'), str)
                and isinstance(event.get('selected_offline_dir'), str)
                and self.variables['source_mode'].get() == 'offline'
                and Path(self.variables['offline_dir'].get()) == Path(event['selected_offline_dir'])):
            self.variables['offline_dir'].set(event['offline_root'])
        if event.get('type') == 'error' and event.get('task_id') is None:
            self.task_states.general.last_values['profile'] = self.variables['profile'].get()
        self.task_states.handle_event(event)
        if (event.get('type') == 'profile' and event.get('profile') == self.variables['profile'].get()
                and isinstance(event.get('source_root'), str)):
            self._update_source_path(event['source_root'])
        if (event.get("task_id") is not None and event["task_id"] != self.selected_task_id()
                and event['task_id'] != self._profile_presentation()['task_id']):
            self._update_controls()
            return
        self._sync_task_selection()
        # The model consumes every event immediately. A poll's burst needs one
        # paint, and hidden/background reports must not interrupt operator input.
        if self._refresh_job is None:
            self._refresh_job = self._callbacks.after_idle(self._refresh)

    def selected_task_id(self) -> str | None:
        return self.task_states.selected_id

    def update_tasks(self, tasks: list[dict], selected_id: str | None = None):
        """Render controller-owned lifecycle rows without replacing task reports."""
        self.task_states.update_tasks(tasks, selected_id)
        self.tasks_card.grid() if self.task_states.tasks else self.tasks_card.grid_remove()
        existing = set(self.task_tree.get_children())
        for task_id, task in self.task_states.tasks.items():
            values = (safe_text(task_id, limit=8),
                      DISPLAY_ACTION_LABELS.get(task["action"], safe_text(task["action"], limit=80)),
                      safe_text(task["profile"], limit=30),
                      _TASK_STATUSES.get(task["status"], "Bilinmiyor"), "İncele →")
            if task_id in existing:
                if tuple(self.task_tree.item(task_id, "values")) != values:
                    self.task_tree.item(task_id, values=values)
            else:
                self.task_tree.insert("", "end", iid=task_id, values=values)
        for task_id in existing - self.task_states.tasks.keys():
            self.task_tree.delete(task_id)
        height = max(1, min(2, len(self.task_states.tasks)))
        if int(self.task_tree.cget("height")) != height:
            self.task_tree.configure(height=height)
        self._sync_task_selection()
        self._refresh()

    def _sync_task_selection(self):
        selected = self.selected_task_id()
        current = tuple(self.task_tree.selection())
        if current == ((selected,) if selected is not None else ()):
            return
        if selected is not None:
            self.task_tree.selection_set(selected)
            self.task_tree.see(selected)
        else:
            self.task_tree.selection_remove(self.task_tree.selection())

    def _select_task(self, _event=None):
        selected = self.task_tree.selection()
        task_id = selected[0] if selected else None
        if task_id == self.selected_task_id():
            return
        self.task_states.select(task_id)
        self._refresh()

    def _show_general(self):
        self.task_states.select(None)
        self._sync_task_selection()
        self._refresh()

    def _stop_selected(self):
        self.on_stop()

    def confirm_stop(self) -> bool:
        count = sum(task["status"] in ManagerTaskStates.ACTIVE_STATUSES for task in self.task_states.tasks.values())
        return messagebox.askyesno("Tüm çalışan işlemleri durdur", f"Pencere kapatıldığında tüm çalışan işlemler ({count}) ve onlara bağlı süreçler güvenli biçimde durdurulacak. Devam etmek istiyor musunuz?", parent=self.root, default="no")

    def request_admin(self, task_id: str, callback: Callable[[dict[str, str] | None], None],
                      *, rejection: str | None = None) -> None:
        """Collect credentials without blocking polling or other task interactions."""
        from scripts.launcher.installation_probe import ADMIN_INPUT_ERRORS
        if task_id in self._admin_dialogs:
            pending = self._admin_dialogs[task_id]
            if isinstance(rejection, str) and rejection in ADMIN_INPUT_ERRORS:
                pending['callback'] = callback
                pending['submit'].state(['!disabled'])
                for field in pending['fields'].values():
                    field.state(['!disabled'])
                pending['show_error'](*ADMIN_INPUT_ERRORS[rejection])
            pending["dialog"].lift()
            return
        dialog = tk.Toplevel(self.root)
        task = self.task_states.tasks.get(task_id, {})
        context = f"{task.get('profile', '')} / {DISPLAY_ACTION_LABELS.get(task.get('action'), 'İşlem')}"
        dialog.title("İlk yönetici hesabı — " + context)
        dialog.transient(self.root)
        dialog.resizable(True, False)
        dialog.columnconfigure(0, weight=1)
        body = ttk.Frame(dialog, padding=16)
        body.grid(sticky="ew")
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="AW Center’a giriş yapmak için ilk yönetici hesabınızı oluşturun. Kullanıcı adında bir harf ve ardından beş rakam kullanın (ör. U12345). Parolanız 8–128 karakter olmalı. Yalnız rakamlardan oluşan, yaygın veya kullanıcı adınıza benzeyen parolalar kabul edilmez.", wraplength=500).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        variables = {key: tk.StringVar(dialog) for key in ("username", "password", "confirmation")}
        pending = self._admin_dialogs[task_id] = {"dialog": dialog, "variables": variables, "callback": callback}
        fields = {}
        for row, (key, label) in enumerate((("username", "Kullanıcı adı"), ("password", "Parola"), ("confirmation", "Parola tekrarı")), start=1):
            ttk.Label(body, text=label).grid(row=row*2, column=0, sticky="w", padx=(0, 12), pady=6)
            entry = ttk.Entry(body, textvariable=variables[key], width=36, show="*" if key != "username" else "")
            entry.grid(row=row*2, column=1, sticky="ew", pady=6)
            fields[key] = entry
        error_var = tk.StringVar(dialog)
        error_label = ttk.Label(body, textvariable=error_var, wraplength=420)

        def show_error(field, message):
            error_var.set(message)
            error_label.grid(row=fields[field].grid_info()['row'] + 1, column=1, sticky='w')
            fields[field].focus_set()

        def submit():
            if submit_button.instate(['disabled']):
                return
            try:
                result = validate_admin(*(variables[key].get() for key in ("username", "password", "confirmation")))
            except FormError as error:
                show_error(error.field, str(error))
                return
            variables['password'].set('')
            variables['confirmation'].set('')
            for entry in fields.values():
                entry.state(['disabled'])
            submit_button.state(['disabled'])
            error_var.set('Hesap oluşturuluyor…')
            error_label.grid(row=7, column=1, sticky='w')
            try:
                pending['callback'](result)
            except Exception:
                self._finish_admin(task_id, None, notify=False)
                self.handle_event({'task_id': task_id, 'type': 'error', 'code': 'admin_reply_failed',
                                   'message': 'Yönetici bilgileri iletilemedi.'})

        buttons = ttk.Frame(body)
        buttons.grid(row=8, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="İptal", command=lambda: self._finish_admin(task_id, None)).grid(row=0, column=0, padx=(0, 8))
        submit_button = ttk.Button(buttons, text="Yönetici oluştur", command=submit)
        submit_button.grid(row=0, column=1)
        pending.update(fields=fields, submit=submit_button, show_error=show_error)
        dialog.protocol("WM_DELETE_WINDOW", lambda: self._finish_admin(task_id, None))
        dialog.bind("<Escape>", lambda _event: self._finish_admin(task_id, None))
        dialog.bind("<Return>", lambda _event: submit())
        dialog.bind("<Destroy>", lambda event: self._finish_admin(task_id, None) if event.widget is dialog else None)
        fields["username"].focus_set()

    def dismiss_admin(self, task_id: str) -> None:
        """Wipe a task's prompt after cancellation without invoking its reply."""
        self._finish_admin(task_id, None, notify=False)

    def _finish_admin(self, task_id: str, value: dict[str, str] | None, *, notify=True):
        pending = self._admin_dialogs.pop(task_id, None)
        if pending is None:
            return
        for variable in pending["variables"].values():
            try:
                variable.set("")
            except tk.TclError:
                pass  # The root may already be closing during task cancellation.
        try:
            pending["dialog"].destroy()
        except tk.TclError:
            pass
        if notify:
            try:
                pending["callback"](value)
            except Exception:
                self.handle_event({"task_id": task_id, "type": "error", "code": "admin_reply_failed",
                                   "message": "Yönetici hesabı yanıtı gönderilemedi.",
                                   "remedy": "İşlemi durdurup yeniden deneyin."})
