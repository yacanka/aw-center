"""Build the task-oriented Manager window. Runtime events stay on ManagerWindow."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from .task_policy import ACTION_LABELS
from .view_theme import configure_manager_styles, icon_image
from .view_widgets import Card, Progressbar, ScrollPanel

if TYPE_CHECKING:
    from .view import ManagerWindow


DISPLAY_ACTION_LABELS = {**ACTION_LABELS,
                  "test-sources": "Kaynakları dene", "bundle": "Çevrimdışı paket hazırla"}


def _label(window: ManagerWindow, parent, text=None, **kwargs):
    kwargs.setdefault("style", "Manager.Panel.TLabel")
    # Grid supplies the width. Wrapping must not change the label's requested
    # width and feed a resize loop back into the surrounding grid.
    kwargs.setdefault("width", 1)
    label = ttk.Label(parent, text=text, wraplength=780, **kwargs)
    label.bind("<Configure>", window._wrap_changed, add=True)
    window._wrapping.append(label)
    return label


def build_manager_layout(window: ManagerWindow):
    configure_manager_styles(window)
    shell = ttk.Frame(window.root, style="Manager.TFrame")
    shell.grid(sticky="nsew")
    window.root.columnconfigure(0, weight=1)
    window.root.rowconfigure(0, weight=1)
    shell.columnconfigure(0, weight=1)
    shell.rowconfigure(1, weight=1)
    header = ttk.Frame(shell, padding=(18, 10), height=round(49*window._text_scale), style="Manager.Chrome.TFrame")
    header.grid(row=0, column=0, sticky="ew")
    header.grid_propagate(False)
    header.columnconfigure(0, weight=0)
    header.columnconfigure(1, weight=1)
    mark_size = round(27 * window._text_scale)
    mark = tk.Canvas(header, width=mark_size, height=mark_size,
                     background=ttk.Style(window.root).lookup('Manager.Chrome.TFrame', 'background'),
                     borderwidth=0, highlightthickness=0, takefocus=False)
    mark.grid(row=0, column=0, sticky="w", padx=(0, 10))
    radius = round(7 * window._text_scale)
    mark.create_polygon(radius, 0, mark_size-radius, 0, mark_size, 0, mark_size, radius,
                        mark_size, mark_size-radius, mark_size, mark_size, mark_size-radius, mark_size,
                        radius, mark_size, 0, mark_size, 0, mark_size-radius, 0, radius, 0, 0,
                        smooth=True, fill=window._palette['primary'], outline='')
    mark.create_text(mark_size / 2, mark_size / 2, text="AW", fill=window._palette['on_primary'], font=window._eyebrow_font)
    ttk.Label(header, text="Center Manager", style="Manager.Brand.TLabel").grid(row=0, column=1, sticky="w")
    ttk.Separator(header, style="Manager.Divider.TSeparator").place(relx=0, rely=1, relwidth=1, anchor="sw", height=1)
    style = ttk.Style(window.root)
    style.layout('Manager.Single.TNotebook.Tab', [])
    window.tabs = ttk.Notebook(shell, style="Manager.Single.TNotebook")
    window.tabs.grid(row=1, column=0, sticky="nsew")
    window.run_tab = ScrollPanel(window.tabs)
    window.source_tab = ScrollPanel(window.tabs)
    window.report_tab = ttk.Frame(window.tabs, padding=14, style="Manager.Panel.TFrame")
    window._tab_icon_images = [
        (icon_image(window.root, name, window._palette['muted'], size=round(16*window._text_scale)),
         icon_image(window.root, name, window._palette['accent'], size=round(16*window._text_scale)))
        for name in ('play', 'package', 'file-text')]
    for panel, text in ((window.run_tab, "Çalışma"), (window.source_tab, "Paket kaynakları"),
                        (window.report_tab, "Ayrıntılar")):
        window.tabs.add(panel, text=text, compound="left")
    window.tabs.bind('<<NotebookTabChanged>>', window._tab_changed)
    window._tab_changed()
    _build_run(window, window.run_tab.body)
    _build_sources(window, window.source_tab.body)
    _build_report(window, window.report_tab)
    _build_actions(window)
    _build_error(window, shell)
    window._navigation_buttons = []
    for column, (label, panel) in enumerate((('Ana ekran', window.run_tab), ('Kaynaklar', window.source_tab), ('Ayrıntılar', window.report_tab)), 2):
        button = ttk.Button(header, text=label, command=lambda target=panel: window.tabs.select(target),
                            style='Manager.Footer.TButton')
        button.grid(row=0, column=column, padx=(8, 0))
        window._navigation_buttons.append(button)
        if panel is window.report_tab:
            window.details_button = button
    footer = ttk.Frame(shell, padding=(30, 8, 30, 10), style="Manager.TFrame")
    footer.grid(row=4, column=0, sticky="ew")
    footer.columnconfigure(0, weight=1)
    window.progress = Progressbar(footer, mode="indeterminate", takefocus=False)
    window.progress.grid(row=0, column=0, sticky="ew", pady=(0, 6))
    window.progress.grid_remove()
    controls = ttk.Frame(footer, style="Manager.TFrame")
    controls.grid(row=1, column=0, sticky="ew")
    controls.columnconfigure(0, weight=1)
    _label(window, controls, textvariable=window.status_var, style="Manager.Muted.TLabel").grid(row=0, column=0, sticky="ew", padx=(0, 12))
    ttk.Button(controls, text='Çıkış', command=lambda: window.on_exit() if window.on_exit else None,
               style='Manager.Footer.TButton').grid(row=0, column=1, padx=(8, 0))


def _build_tasks(window: ManagerWindow, parent):
    tasks = window.tasks_card = Card(parent, padding=12)
    tasks.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
    tasks.columnconfigure(0, weight=1)
    bar = ttk.Frame(tasks, style="Manager.Panel.TFrame")
    bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
    bar.columnconfigure(0, weight=1)
    ttk.Label(bar, text="İşlemler", style="Manager.Section.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(bar, textvariable=window.task_count_var, style="Manager.Panel.TLabel").grid(row=0, column=1, padx=12)
    window.task_tree = ttk.Treeview(tasks, columns=("id", "action", "profile", "status", "report"),
                                  displaycolumns=("action", "profile", "status", "report"),
                                  show="headings", height=1, selectmode="browse", style="Manager.Treeview")
    for key, label, width in (("id", "İşlem no", 80), ("action", "İşlem", 320), ("profile", "Profil", 120), ("status", "Durum", 160), ("report", "Rapor", 85)):
        window.task_tree.heading(key, text=label)
        window.task_tree.column(key, width=width, minwidth=60)
    window.task_tree.grid(row=1, column=0, sticky="ew")
    window.task_scrollbar = ttk.Scrollbar(tasks, orient="vertical", command=window.task_tree.yview)
    window.task_tree.configure(yscrollcommand=window.task_scrollbar.set)
    window.task_scrollbar.grid(row=1, column=1, sticky="ns")
    window.task_tree.bind("<<TreeviewSelect>>", window._select_task)
    window.task_tree.bind("<Double-1>", lambda _event: window.tabs.select(window.report_tab))
    window.task_tree.bind("<Return>", lambda _event: window.tabs.select(window.report_tab))
    window.task_tree.bind("<ButtonRelease-1>", window._open_task_report)
    window.stop_button = ttk.Button(bar, text="İşlemi durdur", command=window._stop_selected, state="disabled")
    window.stop_button.grid(row=0, column=2)
    tasks.grid_remove()


def _entry(window: ManagerWindow, parent, row, key, label, *, tab, picker=None, stacked=False):
    title = ttk.Label(parent, text=label, style="Manager.Panel.TLabel")
    title.grid(
        row=row-1 if stacked else row, column=0, columnspan=3 if stacked else 1,
        sticky="w", padx=(0, 12), pady=(0, 6) if stacked else 7)
    entry = ttk.Entry(parent, textvariable=window.variables[key], width=32)
    entry.grid(row=row, column=0 if stacked else 1, columnspan=2 if stacked else 1, sticky="ew", pady=7)
    window._fields[key] = entry
    window._field_titles[key] = label
    window._field_rows[key] = [title, entry]
    window._field_tabs[key] = tab
    window._controls.append(entry)
    if picker:
        caption = "Çevrimdışı paket seç…" if key == "offline_dir" else "Seç…"
        button = ttk.Button(parent, text=caption, command=lambda: window._pick(key, picker))
        button.grid(row=row, column=2, sticky="ew", padx=(8, 0), pady=7)
        window._pickers[key] = button
        window._field_rows[key].append(button)
        window._controls.append(button)
    parent.columnconfigure(1, weight=1)
    return entry


def _build_run(window: ManagerWindow, parent):
    parent.columnconfigure(0, weight=1)
    summary = Card(parent)
    summary.grid(row=0, column=0, sticky="ew", pady=(0, 18))
    summary.columnconfigure(1, weight=1)
    tile_size = round(42 * window._text_scale)
    window.status_tile = tk.Canvas(summary, width=tile_size, height=tile_size,
                                 borderwidth=0, highlightthickness=0, takefocus=False,
                                 background=window._palette['surface'])
    window.status_tile.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 15))
    _label(window, summary, textvariable=window.summary_title_var, style="Manager.Section.TLabel").grid(row=0, column=1, sticky="ew")
    _label(window, summary, textvariable=window.summary_context_var, style="Manager.Endpoint.TLabel").grid(row=1, column=1, sticky="ew", pady=(5, 0))
    window.banner_actions = ttk.Frame(summary, style="Manager.Panel.TFrame")
    window.banner_actions.grid(row=2, column=1, sticky="w", pady=(14, 0))
    window.banner_stop_button = ttk.Button(window.banner_actions, text="Durdur", command=window._stop_profile,
                                         style="Manager.TButton", state="disabled")
    window.banner_stop_button.grid(row=0, column=1, padx=(8, 0))
    window.copy_address_button = ttk.Button(window.banner_actions, command=window._copy_ready_address)
    window.copy_address_button.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
    profile = ttk.Frame(summary, style="Manager.Segment.TFrame", padding=3)
    profile.grid(row=0, column=2, rowspan=2, sticky="ne")
    for column, (value, label) in enumerate((("dev", "Geliştirme"), ("prod", "Üretim"))):
        button = ttk.Radiobutton(profile, text=label, value=value, variable=window.variables["profile"], style="Manager.TRadiobutton")
        button.grid(row=0, column=column)
        window._controls.append(button)
    paths = window.run_settings = Card(parent, padding=20)
    paths.grid(row=3, column=0, sticky="ew")
    paths.columnconfigure(0, weight=1)
    ttk.Label(paths, text="Çalışma ayarları", style="Manager.Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
    source = ttk.Frame(paths, style="Manager.Panel.TFrame")
    source.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
    source.columnconfigure(1, weight=1)
    window.source_path_label = _label(window, source, textvariable=window.source_path_var, style='Manager.Muted.TLabel')
    window.source_path_label.grid(row=3, column=0, columnspan=3, sticky='ew')
    _entry(window, source, 1, "source_root", "Proje kaynak dizini", tab=window.run_tab, picker="directory", stacked=True)
    _label(window, source, "Kayıtlı kurulumu kullanmak için boş bırakın. Git deposunu seçmek depodaki sürümü seçer; kurulu prod'u otomatik güncellemez.",
                style="Manager.Muted.TLabel").grid(row=2, column=0, columnspan=3, sticky="ew")
    connection = ttk.Frame(paths, style="Manager.Panel.TFrame")
    connection.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
    for column, (key, title) in enumerate((("host", "Sunucu adresi"), ("backend_port", "Sunucu portu"))):
        connection.columnconfigure(column, weight=1, uniform="connection")
        field = ttk.Frame(connection, style="Manager.Panel.TFrame")
        field.grid(row=0, column=column, sticky="ew", padx=(0, 8) if column == 0 else (8, 0))
        field.columnconfigure(0, weight=1)
        label = ttk.Label(field, text=title, style="Manager.Panel.TLabel")
        label.grid(row=0, column=0, sticky="w", pady=(0, 6))
        if key == 'host':
            window.host_label = label
        entry = ttk.Entry(field, textvariable=window.variables[key], width=12)
        entry.grid(row=1, column=0, sticky="ew")
        window._fields[key], window._field_titles[key], window._field_tabs[key] = entry, title, window.run_tab
        window._controls.append(entry)
    connection_help = _label(window, paths, "Boş alanlarda .env veya profil varsayılanları kullanılır. Geliştirme portu için auto girebilirsiniz.", style="Manager.PanelMuted.TLabel")
    connection_help.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 0))
    window.tls_frame = ttk.Frame(paths, style='Manager.Panel.TFrame')
    window.tls_frame.grid(row=4, column=0, columnspan=3, sticky='ew')
    _entry(window, window.tls_frame, 0, 'tls_cert_file', 'TLS sertifikası', tab=window.run_tab, picker='certificate')
    _entry(window, window.tls_frame, 1, 'tls_key_file', 'TLS özel anahtarı', tab=window.run_tab, picker='key')
    window.advanced_button = ttk.Button(parent, text="Ayarlar", command=window._toggle_advanced,
                                      style="Manager.Link.TButton")
    window.advanced_button.grid(row=2, column=0, sticky="w", pady=(0, 12))
    window.advanced_frame = ttk.Frame(paths, style="Manager.Panel.TFrame")
    window.advanced_frame.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(12, 0))
    _build_advanced(window, window.advanced_frame)
    window._optional_rows = (profile, source, window._fields['backend_port'].master, connection_help, window.advanced_frame)


def _build_advanced(window: ManagerWindow, parent):
    window.validation_selector = ttk.Checkbutton(
        parent, text='Açılışta kapsamlı denetimleri çalıştır',
        variable=window.variables['validation_policy'], onvalue='managed', offvalue='developer',
        style='Manager.TCheckbutton')
    window.validation_selector.grid(row=18, column=0, columnspan=3, sticky='w', pady=(8, 0))
    window._controls.append(window.validation_selector)
    window._fields['validation_policy'] = window.validation_selector
    window._field_tabs['validation_policy'] = window.run_tab
    _entry(window, parent, 0, "frontend_port", "Frontend portu (dev)", tab=window.run_tab)
    window.production_help = _label(window, parent, "Yeni prod profili için makineye atanmış sabit IPv4 ve kaynak dizini dışındaki TLS dosyaları gerekir.")
    window.production_help.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 12))
    python = ttk.Checkbutton(parent, text="Her durumda yönetilen Python kurulumunu kullan",
                             variable=window.variables['install_python'], style="Manager.TCheckbutton")
    python.grid(row=5, column=0, columnspan=3, sticky="w", pady=(8, 0))
    window._controls.append(python)
    _label(window, parent, "Varsayılan olarak önce sistemdeki CPython 3.11 x64 aranır; bulunamazsa yönetilen Python otomatik indirilir veya çevrimdışı paketten kurulur. Bu seçim yönetilen kurulumu zorlar. pip paketleri ayrı sanal ortama kurulur.").grid(row=6, column=0, columnspan=3, sticky="ew", pady=(4, 12))
    _entry(window, parent, 7, 'python_command', 'Python komutu / yolu (isteğe bağlı)', tab=window.run_tab, picker='python')
    python_help = _label(window, parent, 'Boşsa otomatik aranır. python, py -3.11, python.exe dosyasının tam yolu veya kurulum dizini girilebilir. Başlat ve durum kontrolü kayıtlı profilin Python seçimini kullanır.')
    python_help.grid(row=8, column=0, columnspan=3, sticky='ew', pady=(4, 12))
    window._field_rows['python_command'].append(python_help)
    _entry(window, parent, 9, 'node_command', 'Node.js komutu / yolu (isteğe bağlı)', tab=window.run_tab, picker='node')
    managed_node = ttk.Checkbutton(parent, text='Her durumda yönetilen Node.js kurulumunu kullan',
                                  variable=window.variables['install_node'], style='Manager.TCheckbutton')
    managed_node.grid(row=14, column=0, columnspan=3, sticky='w', pady=(8, 0))
    window._controls.append(managed_node)
    node_help = _label(window, parent, 'Boşsa önce uygun sistem Node.js aranır; bulunamazsa yönetilen Node.js kurulur. node, node.exe dosyasının tam yolu veya kurulum dizini girilebilir. Başlat ve durum kontrolü kayıtlı profilin Node.js seçimini kullanır.')
    node_help.grid(row=10, column=0, columnspan=3, sticky='ew', pady=(4, 12))
    window._field_rows['node_command'].append(node_help)
    _entry(window, parent, 11, 'env_file', '.env dosyası (isteğe bağlı)', tab=window.run_tab, picker='environment')
    _label(window, parent, 'AW Center’ı aç seçilen dosyadaki uygulama ayarlarını her açılışta okur; kaynak dosyayı değiştirmez. Manager’a girdiğiniz değerler .env değişse de geçerlidir. Alanı temizlemek .env değerini, orada da yoksa varsayılanı kullanır.').grid(row=12, column=0, columnspan=3, sticky='ew', pady=(4, 0))


def _build_sources(window: ManagerWindow, parent):
    parent.columnconfigure(0, weight=1)
    modes = Card(parent)
    modes.grid(row=0, column=0, sticky="ew")
    ttk.Label(modes, text="Paket kaynakları", style="Manager.Section.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
    for column, (value, label) in enumerate((('restricted', 'Otomatik (önerilen)'), ("online", "Önce internet"), ("corporate", "Yalnız kurumsal"), ("offline", "Çevrimdışı"))):
        button = ttk.Radiobutton(modes, text=label, value=value, variable=window.variables["source_mode"], style="Manager.Source.TRadiobutton")
        button.grid(row=1 + column // 2, column=column % 2, sticky="w", padx=(0, 12), pady=4)
        window._controls.append(button)
    _label(window, modes, textvariable=window.source_help_var).grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    fields = Card(parent)
    fields.grid(row=1, column=0, sticky="ew", pady=(16, 0))
    for row, (key, label, picker) in enumerate((
        ("repository", "Arşiv deposu / yerel dizin", "directory"),
        ("offline_dir", "Çevrimdışı paket klasörü", "directory"),
        ("bundle_import", "Runtime arşivi · Dosyadan ekle", "archive"),
        ("python_index_url", "Python paket indeksi (pip)", None),
        ("npm_registry_url", "JavaScript paket deposu (npm)", None),
        ("ca_file", "Kurumsal CA dosyası (PEM)", "certificate"),
        ("assets", "Onaylı asset dizini (isteğe bağlı)", "directory"),
        ("feature_catalog", "Native araç kataloğu (isteğe bağlı)", "catalog"),
        ("output", "Paket çıktı klasörü (boşsa otomatik)", "directory"),
        ('manager_distribution', 'Hazır Windows Manager paketi (isteğe bağlı)', 'directory'),
    )):
        _entry(window, fields, row, key, label, tab=window.source_tab, picker=picker)
    options = Card(parent)
    options.grid(row=2, column=0, sticky="ew", pady=(12, 0))
    ttk.Label(options, text="Paket türü · Varsayılan tam offline paket").grid(row=0, column=0, sticky="w")
    for row, (field, label) in enumerate((("bundle_host_python", "Hedefte kurulu Python’u kullan"),
                                          ("bundle_host_node", "Hedefte kurulu Node.js ve npm’i kullan")), 1):
        button = ttk.Checkbutton(options, text=label, variable=window.variables[field])
        button.grid(row=row, column=0, sticky="w")
        window._controls.append(button)


def _build_report(window: ManagerWindow, parent):
    parent.columnconfigure(0, weight=1)
    parent.rowconfigure(2, weight=1)
    _build_tasks(window, parent)
    window.report_text = tk.Text(parent, wrap="word", width=60, height=12, state="disabled", font=window._body_font, takefocus=True, borderwidth=0, padx=12, pady=12)
    scrollbar = ttk.Scrollbar(parent, command=window.report_text.yview)
    window.report_text.configure(yscrollcommand=scrollbar.set)
    window.report_text.grid(row=2, column=0, sticky="nsew")
    scrollbar.grid(row=2, column=1, sticky="ns")
    # A native Text is needed for selectable reports; derive its appearance from ttk.
    style = ttk.Style(parent)
    for option, style_option in (("background", "fieldbackground"), ("foreground", "foreground")):
        color = style.lookup("TEntry", style_option)
        if color:
            window.report_text.configure(**{option: color})
    bar = window.report_actions = ttk.Frame(parent, style="Manager.Panel.TFrame")
    bar.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    ttk.Button(bar, text="Güvenli raporu kopyala", command=window._copy_report).grid(row=0, column=0, sticky="w")
    window.report_open_button = ttk.Button(bar, text="Tarayıcıda aç", command=window._open_ready, state="disabled")
    window.report_open_button.grid(row=0, column=1, sticky="w", padx=(12, 0))
    ttk.Button(bar, text='Bildirimler', command=window._show_general).grid(row=0, column=2, padx=(12, 0))


def _build_actions(window: ManagerWindow):
    """Place each operation with its inputs; stopping remains task-scoped."""
    window.action_buttons = {"start": ttk.Button(window.banner_actions, text="Başlat", style="Manager.Primary.TButton",
                                               command=window._primary_action)}
    window.action_buttons["start"].grid(row=0, column=0)
    doctor = ttk.Button(window.report_actions, text=DISPLAY_ACTION_LABELS['doctor'], command=lambda: window._dispatch('doctor'))
    doctor.grid(row=0, column=3, padx=(12, 0))
    window.action_buttons['doctor'] = doctor
    actions = ttk.Frame(window.source_tab.body, style="Manager.Panel.TFrame")
    actions.grid(row=3, column=0, columnspan=3, sticky="e", pady=(16, 0))
    for column, action in enumerate(("test-sources", "bundle")):
        style = "Manager.Primary.TButton" if action == "test-sources" else "Manager.TButton"
        button = ttk.Button(actions, text=DISPLAY_ACTION_LABELS[action], style=style,
                            command=lambda selected=action: window._dispatch(selected))
        button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 8, 0))
        actions.columnconfigure(column, weight=1)
        window.action_buttons[action] = button


def _build_error(window: ManagerWindow, parent):
    window.error_frame = ttk.LabelFrame(parent, text="İşlem tamamlanamadı", padding=10)
    window.error_frame.grid(row=3, column=0, sticky="ew", pady=(10, 0))
    window.error_frame.columnconfigure(0, weight=1)
    # Keep the controls reachable at large system font sizes. The entire
    # explanation remains selectable and scrollable even on a small screen.
    description = ttk.Frame(window.error_frame)
    description.grid(row=0, column=0, sticky='ew')
    description.columnconfigure(0, weight=1)
    window.error_text = tk.Text(description, height=3, width=1, wrap='word', state='disabled',
                              font=window._body_font, borderwidth=0, highlightthickness=0,
                              background=window._palette['background'], foreground=window._palette['foreground'])
    window.error_text.grid(row=0, column=0, sticky='ew')
    scroll = ttk.Scrollbar(description, command=window.error_text.yview, orient='vertical')
    scroll.grid(row=0, column=1, sticky='ns')
    window.error_text.configure(yscrollcommand=scroll.set)
    window.error_field_frame = ttk.Frame(window.error_frame)
    window.error_field_frame.grid(row=2, column=0, sticky='ew', pady=(8, 0))
    window.error_field_frame.columnconfigure(1, weight=1)
    window.error_field_label = ttk.Label(window.error_field_frame)
    window.error_field_label.grid(row=0, column=0, sticky='w', padx=(0, 8))
    window.error_entry = ttk.Entry(window.error_field_frame)
    window.error_entry.grid(row=0, column=1, sticky='ew')
    window.error_picker = ttk.Button(window.error_field_frame, text='Seç…')
    window.error_picker.grid(row=0, column=2, padx=(8, 0))
    window.error_field_frame.grid_remove()
    bar = ttk.Frame(window.error_frame)
    bar.grid(row=3, column=0, sticky="ew", pady=(8, 0))
    window.retry_button = ttk.Button(bar, text="Yeniden dene", command=window._retry)
    window.retry_button.grid(row=0, column=0, sticky="w")
    window.support_button = ttk.Button(bar, text="Destek bilgisini kopyala", command=window._copy_support)
    window.support_button.grid(row=0, column=1, padx=(8, 0))
    window.error_frame.grid_remove()
