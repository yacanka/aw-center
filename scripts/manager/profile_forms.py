"""Construct the Local and Prod settings and package-source forms on the Tk thread."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from .view_widgets import ScrollPanel

if TYPE_CHECKING:
    from .profile_window import ProfilePane


CHECKS = (
    ('deploy_check', 'Django dağıtım kontrolü (check --deploy)'),
    ('migration_check', 'Bekleyen migration kontrolü'),
    ('collectstatic', 'Statik dosyaları topla (collectstatic)'),
    ('verify_frontend', 'Frontend build çıktısını doğrula'),
)


def action_button(window: ProfilePane, parent, key, title, column):
    button = ttk.Button(parent, text=title, command=lambda: window.action(key))
    button.grid(row=0, column=column, padx=(6 if column else 0, 0), sticky='w')
    window.buttons[key] = button


def _field(window: ProfilePane, parent, row, key, title, picker=None):
    ttk.Label(parent, text=title).grid(row=row, column=0, sticky='w', padx=(0, 12), pady=3)
    entry = ttk.Entry(parent, textvariable=window.variables[key], width=20)
    entry.grid(row=row, column=1, sticky='ew', pady=3)
    window.fields[key] = entry
    if picker:
        button = ttk.Button(parent, text='Seç…', command=lambda: window._pick(key, picker))
        button.grid(row=row, column=2, sticky='e', padx=(6, 0))
        window.pickers[key] = button
    return entry


def build_server_form(window: ProfilePane, frame):
    required = ttk.LabelFrame(frame, text='Gerekli ayarlar', padding=(8, 4))
    required.grid(row=1, column=0, columnspan=4, sticky='ew', pady=(6, 4))
    required.columnconfigure(1, weight=1)
    optional = ttk.LabelFrame(frame, text='İsteğe bağlı ayarlar', padding=(8, 4))
    optional.grid(row=2, column=0, columnspan=4, sticky='ew', pady=4)
    optional.columnconfigure(1, weight=1)
    env = _field(window, optional, 0, 'env_file', '.env dosyası', 'file')
    for event in ('<FocusOut>', '<Return>'):
        env.bind(event, lambda _: window.set_env(window.variables['env_file'].get()))
    ttk.Button(optional, text='Temizle', command=lambda: window.set_env('')).grid(row=0, column=3, padx=(4, 0))
    window.env_note = tk.StringVar(window.root)
    ttk.Label(optional, textvariable=window.env_note, wraplength=490).grid(
        row=1, column=0, columnspan=4, sticky='w')
    migration = ttk.Frame(optional)
    migration.grid(row=2, column=0, columnspan=4, sticky='w', pady=3)
    ttk.Checkbutton(migration, text='Bekleyen migration’ları uygula',
                    variable=window.variables['migrate_on_start']).grid(
        row=0, column=0, sticky='w')
    ttk.Label(migration, text='Önce yedek alır, kopyada dener ve onayınızı ister.', wraplength=255).grid(
        row=0, column=1, sticky='w', padx=(8, 0))
    _field(window, required, 0, 'host', 'Sunucu adresi' if window.profile == 'dev' else 'Sabit IPv4')
    if window.profile == 'dev':
        ports = ttk.Frame(required)
        ports.grid(row=1, column=0, columnspan=4, sticky='ew')
        ports.columnconfigure(1, weight=1)
        ports.columnconfigure(3, weight=1)
        _field(window, ports, 0, 'backend_port', 'Backend portu')
        ttk.Label(ports, text='Frontend portu').grid(row=0, column=2, padx=12)
        window.fields['frontend_port'] = ttk.Entry(ports, textvariable=window.variables['frontend_port'], width=12)
        window.fields['frontend_port'].grid(row=0, column=3, sticky='ew')
    else:
        _field(window, required, 1, 'backend_port', 'HTTPS portu')
    _python_selector(window, required)
    if window.profile == 'dev':
        ttk.Checkbutton(optional, text='Canlı yenileme (Django ve Vite)',
                        variable=window.variables['live_reload']).grid(row=3, column=0, columnspan=3, sticky='w', pady=3)
        return
    deployment = ScrollPanel(window.tabs, padding=(12, 10))
    deployment.body.columnconfigure(0, weight=1)
    window.tabs.insert(1, deployment, text='Dağıtım')
    _production_settings(window, deployment.body)


def _storage_path_field(window: ProfilePane, frame, variable):
    """Wrap long Windows paths without inserting line breaks into copied text."""
    field = tk.Text(frame, height=1, width=1, wrap='char', font=window.owner._body_font,
                    background=window.owner._palette['surface'], foreground=window.owner._palette['foreground'],
                    relief='flat', padx=8, pady=5)

    def fit(_event=None):
        if field.winfo_width() > 1:
            lines = field.count('1.0', 'end-1c', 'displaylines')
            field.configure(height=1 + (lines[0] if lines else 0))

    def update(name, *_):
        field.configure(state='normal')
        field.delete('1.0', 'end')
        field.insert('1.0', field.getvar(name))
        field.configure(state='disabled')
        fit()

    field.bind('<Configure>', fit)
    trace = variable.trace_add('write', update)
    field.bind('<Destroy>', lambda _: variable.trace_remove('write', trace))
    return field


def build_database_form(window: ProfilePane, frame):
    frame.columnconfigure(0, weight=1)
    window.data_path = tk.StringVar(frame)
    window.private_path = tk.StringVar(frame)
    window.storage_note = tk.StringVar(frame)
    for row, (title, variable) in enumerate((('SQLite veritabanı', window.data_path),
                                             ('Özel dosyalar', window.private_path))):
        ttk.Label(frame, text=title).grid(row=row * 2, column=0, sticky='w', pady=(6, 3))
        _storage_path_field(window, frame, variable).grid(row=row * 2 + 1, column=0, sticky='ew')
    controls = ttk.Frame(frame)
    controls.grid(row=4, column=0, sticky='w', pady=(10, 6))
    for index, (key, label, command) in enumerate((
            ('change-folder', 'Klasörü değiştir…', window._change_folder),
            ('open-folder', 'Klasörü aç', window._open_folder),
            ('default-folder', 'Varsayılana dön', lambda: window._change_folder(default=True)))):
        button = ttk.Button(controls, text=label, command=command)
        button.grid(row=0, column=index, padx=(0, 6))
        window.buttons[key] = button
    ttk.Label(frame, textvariable=window.storage_note, wraplength=540).grid(row=5, column=0, sticky='w')
    ttk.Separator(frame).grid(row=6, column=0, sticky='ew', pady=16)
    ttk.Label(frame, text='Sıfırlama öncesinde Manager yedek alır ve onayınızı ister. '
              'Yalnız bu profilin veritabanı yenilenir. Özel dosyalar diskte kalır.',
              wraplength=540).grid(row=7, column=0, sticky='w')
    actions = ttk.Frame(frame)
    actions.grid(row=8, column=0, sticky='w', pady=10)
    action_button(window, actions, 'repair', 'Veritabanını denetle ve onar', 0)
    action_button(window, actions, 'reset', 'Veritabanını sıfırla', 1)
    if window.profile == 'dev':
        action_button(window, actions, 'transfer', 'Kurtarma kopyasını aktar…', 2)


def _python_selector(window: ProfilePane, required):
    ttk.Label(required, text='Python').grid(row=3, column=0, sticky='w')
    window.python_label = tk.StringVar(window.root)
    window.python = ttk.Combobox(required, state='readonly', textvariable=window.python_label, width=22)
    window.python.grid(row=3, column=1, sticky='ew', pady=4)
    window.python.bind('<<ComboboxSelected>>', window._python_selected)
    ttk.Button(required, text='Seç…', command=lambda: window._pick('python_command', 'file')).grid(row=3, column=2)
    refresh = ttk.Button(required, text='↻', width=3, command=lambda: window.owner._start_python_scan(refresh=True))
    refresh.grid(row=3, column=3, padx=(4, 0))
    window.buttons['python-refresh'] = refresh
    for event in ('<Enter>', '<FocusIn>'):
        refresh.bind(event, lambda _: window.owner._python_refresh_hint(True))
    for event in ('<Leave>', '<FocusOut>'):
        refresh.bind(event, lambda _: window.owner._python_refresh_hint(False))
    ttk.Label(required, textvariable=window.owner.python_feedback, wraplength=425).grid(
        row=7, column=1, columnspan=3, sticky='w')


def _production_settings(window: ProfilePane, frame):
    tls = ttk.LabelFrame(frame, text='TLS sertifikası', padding=(10, 6))
    tls.grid(row=0, column=0, sticky='ew')
    tls.columnconfigure(1, weight=1)
    _field(window, tls, 0, 'tls_cert_file', 'Sertifika', 'file')
    _field(window, tls, 1, 'tls_key_file', 'Özel anahtar', 'file')
    operations = ttk.Frame(tls)
    operations.grid(row=2, column=0, columnspan=3, sticky='w', pady=(5, 0))
    action_button(window, operations, 'tls', 'Bu IP için sertifika oluştur', 0)
    ttk.Label(operations, text='Seçili sertifika ve özel anahtar dosyaları yenilenir.',
              wraplength=325).grid(row=0, column=1, padx=10, sticky='w')
    checks = ttk.LabelFrame(frame, text='Başlangıç kontrolleri', padding=(10, 6))
    checks.grid(row=1, column=0, sticky='ew', pady=10)
    for row, (key, title) in enumerate(CHECKS):
        ttk.Checkbutton(checks, text=title, variable=window.variables[key]).grid(row=row, column=0, sticky='w')
    build = ttk.Frame(frame)
    build.grid(row=2, column=0, sticky='w')
    action_button(window, build, 'build', 'Frontend’i derle', 0)


def build_resources_form(window: ProfilePane, frame):
    ttk.Label(frame, text='Kaynak klasörü').grid(row=0, column=0, sticky='w', padx=(0, 12), pady=3)
    source = ttk.Entry(frame, width=20)
    source.insert(0, str(window.source))
    source.state(['readonly'])
    source.grid(row=0, column=1, columnspan=2, sticky='ew')
    modes = ttk.Frame(frame)
    modes.grid(row=1, column=0, columnspan=3, sticky='w', pady=8)
    for column, (mode, title) in enumerate((('online', 'Online'), ('corporate', 'Kurumsal'), ('offline', 'Offline'))):
        ttk.Radiobutton(modes, text=title, value=mode, variable=window.variables['source_mode'],
                        command=window._resource_mode).grid(row=0, column=column, padx=(0, 12))
    window.resource_groups = {}
    ttk.Checkbutton(modes, text='npm i yerine temiz kurulum (npm ci)', variable=window.variables['npm_ci']).grid(
        row=0, column=3, padx=(8, 0))
    for mode, entries in (
        ('corporate', (('python_index_url', 'Python indeks URL’si'), ('npm_registry_url', 'npm registry URL’si'))),
        ('offline', (('wheels_dir', 'Python wheel klasörü'), ('npm_cache_dir', 'npm cache klasörü'))),
    ):
        group = ttk.Frame(frame)
        group.grid(row=2, column=0, columnspan=3, sticky='ew')
        group.columnconfigure(1, weight=1)
        window.resource_groups[mode] = group
        for row, (key, title) in enumerate(entries):
            _field(window, group, row, key, title, 'directory' if mode == 'offline' else None)
    online = ttk.Label(frame, text='Python paketleri PyPI, frontend paketleri npm üzerinden alınır.')
    online.grid(row=2, column=0, columnspan=3, sticky='w')
    window.resource_groups['online'] = online
    actions = ttk.Frame(frame)
    actions.grid(row=3, column=0, columnspan=3, sticky='w', pady=(14, 4))
    action_button(window, actions, 'check', 'Eksik paketleri listele', 0)
    action_button(window, actions, 'install', 'Paketleri kur', 1)
    export = ttk.Button(actions, text='Offline paket hazırla…', command=lambda: window._open_archive('packages'))
    export.grid(row=0, column=2, padx=(6, 0))
    window.buttons['archive-packages'] = export
    window.archive_actions = ttk.Frame(frame)
    window.archive_actions.grid(row=4, column=0, columnspan=3, sticky='w', pady=(5, 0))
    for column, (key, label) in enumerate((('project', 'Proje ZIP’i oluştur…'),
                                          ('commits', 'Git değişikliklerini paketle…'))):
        button = ttk.Button(window.archive_actions, text=label, command=lambda kind=key: window._open_archive(kind))
        button.grid(row=0, column=column, padx=(6 if column else 0, 0), sticky='w')
        window.buttons['archive-' + key] = button
    window._resource_mode()


def build_operation_output(window: ProfilePane, parent):
    panel = ttk.Frame(parent, padding=(0, 6, 0, 0))
    panel.rowconfigure(1, weight=1)
    panel.columnconfigure(0, weight=1)
    ttk.Label(panel, text='İşlem çıktısı').grid(row=0, column=0, sticky='w', pady=(0, 4))
    window.log = tk.Text(panel, height=5, width=30, wrap='word', state='disabled',
                         font=window.owner._mono_font, background=window.owner._palette['surface'],
                         foreground=window.owner._palette['foreground'], relief='flat', padx=8, pady=6)
    scrollbar = ttk.Scrollbar(panel, orient='vertical', command=window.log.yview)
    window.log.configure(yscrollcommand=scrollbar.set)
    window.log.grid(row=1, column=0, sticky='nsew')
    scrollbar.grid(row=1, column=1, sticky='ns')
    return panel
