"""Construct the Local and Prod settings and package-source forms on the Tk thread."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .profile_window import ProfileWindow


CHECKS = (
    ('deploy_check', 'Django dağıtım kontrolü (check --deploy)'),
    ('migration_check', 'Bekleyen migration kontrolü'),
    ('collectstatic', 'Statik dosyaları topla (collectstatic)'),
    ('verify_frontend', 'Frontend build çıktısını doğrula'),
)


def action_button(window: ProfileWindow, parent, key, title, column):
    button = ttk.Button(parent, text=title, command=lambda: window.action(key))
    button.grid(row=0, column=column, padx=(6 if column else 0, 0), sticky='w')
    window.buttons[key] = button


def _field(window: ProfileWindow, parent, row, key, title, picker=None):
    ttk.Label(parent, text=title).grid(row=row, column=0, sticky='w', padx=(0, 12), pady=3)
    entry = ttk.Entry(parent, textvariable=window.variables[key], width=20)
    entry.grid(row=row, column=1, sticky='ew', pady=3)
    window.fields[key] = entry
    if picker:
        button = ttk.Button(parent, text='Seç…', command=lambda: window._pick(key, picker))
        button.grid(row=row, column=2, sticky='e', padx=(6, 0))
        window.pickers[key] = button
    return entry


def build_server_form(window: ProfileWindow, frame):
    ttk.Label(frame, text='Kaynak klasörü').grid(row=0, column=0, sticky='w', padx=(0, 12), pady=3)
    source = ttk.Entry(frame, width=20)
    source.insert(0, str(window.source))
    source.state(['readonly'])
    source.grid(row=0, column=1, columnspan=2, sticky='ew')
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
    ttk.Checkbutton(optional, text='Bekleyen migration’ları uygula',
                    variable=window.variables['migrate_on_start']).grid(
        row=2, column=0, columnspan=4, sticky='w', pady=3)
    _field(window, required, 0, 'host', 'Sunucu adresi' if window.profile == 'dev' else 'Sabit IPv4')
    _field(window, required, 1, 'backend_port', 'Backend portu' if window.profile == 'dev' else 'HTTPS portu')
    _python_selector(window, required)
    if window.profile == 'dev':
        _field(window, required, 2, 'frontend_port', 'Frontend portu')
        ttk.Checkbutton(optional, text='Canlı yenileme (Django ve Vite)',
                        variable=window.variables['live_reload']).grid(row=3, column=0, columnspan=3, sticky='w', pady=3)
        return
    _production_settings(window, frame, required, optional)


def _python_selector(window: ProfileWindow, required):
    ttk.Label(required, text='Python').grid(row=3, column=0, sticky='w')
    window.python_label = tk.StringVar(window.root)
    window.python = ttk.Combobox(required, state='readonly', textvariable=window.python_label, width=22)
    window.python.grid(row=3, column=1, sticky='ew', pady=4)
    window.python.bind('<<ComboboxSelected>>', window._python_selected)
    ttk.Button(required, text='Seç…', command=lambda: window._pick('python_command', 'file')).grid(row=3, column=2)
    refresh = ttk.Button(required, text='↻', width=3, command=lambda: window._start_python_scan(refresh=True))
    refresh.grid(row=3, column=3, padx=(4, 0))
    window.buttons['python-refresh'] = refresh
    for event in ('<Enter>', '<FocusIn>'):
        refresh.bind(event, lambda _: window._python_refresh_hint(True))
    for event in ('<Leave>', '<FocusOut>'):
        refresh.bind(event, lambda _: window._python_refresh_hint(False))
    ttk.Label(required, textvariable=window.python_feedback, wraplength=425).grid(
        row=7, column=1, columnspan=3, sticky='w')


def _production_settings(window: ProfileWindow, frame, required, optional):
    _field(window, required, 4, 'tls_cert_file', 'TLS sertifikası', 'file')
    _field(window, required, 5, 'tls_key_file', 'TLS özel anahtarı', 'file')
    operations = ttk.Frame(frame)
    operations.grid(row=3, column=0, columnspan=4, sticky='w', pady=(5, 0))
    action_button(window, operations, 'tls', 'Bu IP için sertifika oluştur', 0)
    action_button(window, operations, 'build', 'Frontend’i derle', 1)
    ttk.Label(required, text='Sertifika oluşturduğunuzda seçili sertifika ve özel anahtar dosyaları yenilenir.',
              wraplength=450).grid(row=6, column=0, columnspan=3, sticky='w')
    window.advanced_open = tk.BooleanVar(window.root, value=False)
    checks = ttk.Frame(optional)
    checks.grid(row=4, column=0, columnspan=4, sticky='w', padx=10)
    for row, (key, title) in enumerate(CHECKS):
        ttk.Checkbutton(checks, text=title, variable=window.variables[key]).grid(row=row, column=0, sticky='w')
    checks.grid_remove()
    ttk.Checkbutton(optional, text='Gelişmiş ayarlar', variable=window.advanced_open,
                    command=lambda: checks.grid() if window.advanced_open.get() else checks.grid_remove()
                    ).grid(row=3, column=0, columnspan=4, sticky='w')


def build_resources_form(window: ProfileWindow, frame):
    modes = ttk.Frame(frame)
    modes.grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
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
        group.grid(row=1, column=0, columnspan=3, sticky='ew')
        group.columnconfigure(1, weight=1)
        window.resource_groups[mode] = group
        for row, (key, title) in enumerate(entries):
            _field(window, group, row, key, title, 'directory' if mode == 'offline' else None)
    online = ttk.Label(frame, text='Python paketleri PyPI, frontend paketleri npm üzerinden alınır.')
    online.grid(row=1, column=0, columnspan=3, sticky='w')
    window.resource_groups['online'] = online
    actions = ttk.Frame(frame)
    actions.grid(row=2, column=0, columnspan=3, sticky='w', pady=(14, 4))
    action_button(window, actions, 'check', 'Eksik paketleri listele', 0)
    action_button(window, actions, 'install', 'Paketleri kur', 1)
    export = ttk.Button(actions, text='Offline paket hazırla…', command=lambda: window._open_archive('packages'))
    export.grid(row=0, column=2, padx=(6, 0))
    window.buttons['archive-packages'] = export
    window.archive_actions = ttk.Frame(frame)
    window.archive_actions.grid(row=3, column=0, columnspan=3, sticky='w', pady=(5, 0))
    for column, (key, label) in enumerate((('project', 'Proje ZIP’i oluştur…'),
                                          ('commits', 'Git değişikliklerini paketle…'))):
        button = ttk.Button(window.archive_actions, text=label, command=lambda kind=key: window._open_archive(kind))
        button.grid(row=0, column=column, padx=(6 if column else 0, 0), sticky='w')
        window.buttons['archive-' + key] = button
    ttk.Label(frame, text='İşlem çıktısı').grid(row=4, column=0, sticky='w', pady=(10, 4))
    result = ttk.Frame(frame)
    result.grid(row=5, column=0, columnspan=3, sticky='nsew')
    frame.rowconfigure(5, weight=1)
    result.rowconfigure(0, weight=1)
    result.columnconfigure(0, weight=1)
    window.log = tk.Text(result, height=6, width=30, wrap='word', state='disabled')
    scrollbar = ttk.Scrollbar(result, orient='vertical', command=window.log.yview)
    window.log.configure(yscrollcommand=scrollbar.set)
    window.log.grid(row=0, column=0, sticky='nsew')
    scrollbar.grid(row=0, column=1, sticky='ns')
    window._resource_mode()
