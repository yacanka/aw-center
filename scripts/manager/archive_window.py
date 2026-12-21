"""Tk forms for exporting project sources and a prefix of local Git history."""
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, ttk

from .archive import ISTANBUL


def _save_zip(parent, name):
    stamp = datetime.now(ISTANBUL).strftime('%d.%m.%Y-%H%M%S')
    return filedialog.asksaveasfilename(parent=parent, title='ZIP dosyasını kaydet',
        initialfile=f'{name}-{stamp}.zip', defaultextension='.zip',
        filetypes=[('ZIP arşivi', '*.zip')], confirmoverwrite=False)


def show_package_options(parent, start):
    window = tk.Toplevel(parent)
    window.title('Offline paket hazırla')
    window.transient(parent)
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=16)
    frame.pack(fill='both', expand=True)
    installed = tk.BooleanVar(window, value=False)
    for value, label, detail in (
        (False, 'Doğrudan kaynaktan hazırla', 'Projeye kurulum yapmadan seçili kaynaktan paketleri hazırlar.'),
        (True, 'Kurulu paketleri kullan', 'Kurulumda saklanan wheel dosyalarını ve npm önbelleğini kullanır. '
         'Eksik dosyaları Online veya Kurumsal modda indirebilir.'),
    ):
        ttk.Radiobutton(frame, text=label, variable=installed, value=value).pack(anchor='w')
        ttk.Label(frame, text=detail, wraplength=400).pack(anchor='w', padx=22, pady=(2, 10))
    ttk.Label(frame, text='ZIP’i hedefte proje klasörüne çıkarın. Offline modunu seçip Paketleri kur '
              'düğmesine basın.', wraplength=420).pack(anchor='w')

    def save():
        output = _save_zip(window, 'AWCenter-offline')
        if output:
            options = {'output': output, 'installed': installed.get()}
            window.destroy()
            start('archive-packages', options)

    ttk.Button(frame, text='ZIP oluştur…', command=save).pack(anchor='e', pady=(12, 0))
    window.bind('<Escape>', lambda _: window.destroy())
    window.grab_set()


def show_project_options(parent, start):
    window = tk.Toplevel(parent)
    window.title('Proje ZIP’i oluştur')
    window.transient(parent)
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=16)
    frame.pack(fill='both', expand=True)
    included = tk.BooleanVar(window, value=True)
    ttk.Label(frame, text='Git’in takip ettiği dosyaların diskteki hâli alınır. Yeni dosyaları önce Git takibine alın.',
              wraplength=430).pack(anchor='w')
    checkbox = ttk.Checkbutton(frame, text='Bağımlılıkları ekle', variable=included)
    checkbox.pack(anchor='w', pady=(12, 4))
    ttk.Label(frame, text='Bağımlılıklar seçili paket kaynağından hazırlanır. Hedef Windows x64 '
              'bilgisayarda CPython 3.11.x ve uyumlu Node.js/npm kurulu olmalıdır.',
              wraplength=430).pack(anchor='w')

    def save():
        output = _save_zip(window, 'AWCenter-proje')
        if output:
            include_packages = included.get()
            window.destroy()
            start('archive-project', {'output': output, 'include_packages': include_packages})

    actions = ttk.Frame(frame)
    actions.pack(anchor='e', pady=(14, 0))
    ttk.Button(actions, text='Vazgeç', command=window.destroy).pack(side='left')
    ttk.Button(actions, text='ZIP oluştur…', command=save).pack(side='left', padx=(6, 0))
    window.bind('<Escape>', lambda _: window.destroy())
    window.grab_set()
    checkbox.focus_set()


class CommitArchiveDialog:
    def __init__(self, parent, start, stop, closed):
        self.start, self.stop, self.closed = start, stop, closed
        self.head, self.loaded, self.more, self.busy = '', 0, False, False
        self.window = window = tk.Toplevel(parent)
        window.title('Git değişikliklerini paketle')
        window.transient(parent)
        window.minsize(510, 365)
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.bind('<Escape>', lambda _: self.close())
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        ttk.Label(frame, text='En yeni commit’ten başlayarak kaç commit’in paketleneceğini seçin.',
                  wraplength=470).grid(row=0, column=0, sticky='w', pady=(0, 8))

        listing = ttk.Frame(frame)
        listing.grid(row=1, column=0, sticky='nsew')
        listing.rowconfigure(0, weight=1)
        listing.columnconfigure(0, weight=1)
        self.history = ttk.Treeview(listing, columns=('id', 'date', 'subject'), show='headings',
                                    selectmode='none', height=9)
        self.history.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(listing, orient='vertical', command=self.history.yview)
        scrollbar.grid(row=0, column=1, sticky='ns')
        self.history.configure(yscrollcommand=scrollbar.set)
        for key, label, width in (('id', 'Commit', 90), ('date', 'Tarih ve saat', 128), ('subject', 'Özet', 290)):
            self.history.heading(key, text=label, anchor='w')
            self.history.column(key, width=width, stretch=key == 'subject')

        controls = ttk.Frame(frame)
        controls.grid(row=2, column=0, sticky='ew', pady=(8, 0))
        ttk.Label(controls, text='Son commit sayısı').pack(side='left')
        self.count = tk.StringVar(window, value='1')
        self.spin = ttk.Spinbox(controls, textvariable=self.count, width=6, from_=1, to=1)
        self.spin.pack(side='left', padx=6)
        self.refresh = ttk.Button(controls, text='Yenile', command=lambda: self.request(0))
        self.refresh.pack(side='left')
        self.next_page = ttk.Button(controls, text='Daha fazla göster', command=lambda: self.request(self.loaded))
        self.next_page.pack(side='left', padx=(6, 0))
        self.status = tk.StringVar(window)
        ttk.Label(frame, textvariable=self.status, wraplength=470).grid(row=3, column=0, sticky='w', pady=(6, 0))

        actions = ttk.Frame(frame)
        actions.grid(row=4, column=0, sticky='e', pady=(8, 0))
        self.dismiss = ttk.Button(actions, text='Kapat', command=self.close)
        self.dismiss.pack(side='left')
        self.save = ttk.Button(actions, text='ZIP oluştur…', command=self.export)
        self.save.pack(side='left', padx=(6, 0))
        self.trace = self.count.trace_add('write', lambda *_: self.update_controls())
        window.grab_set()
        self.update_controls()

    def selected_count(self):
        try:
            count = int(self.count.get())
        except ValueError:
            return 0
        return count if 1 <= count <= self.loaded else 0

    def update_controls(self):
        selection = self.selected_count()
        rows = self.history.get_children()
        self.history.selection_set(rows[:selection])
        for button, enabled in ((self.refresh, not self.busy), (self.next_page, not self.busy and self.more),
                                (self.save, not self.busy and bool(selection)), (self.spin, not self.busy and bool(rows))):
            button.state(['!disabled'] if enabled else ['disabled'])
        self.dismiss.configure(text='Durdur' if self.busy else 'Kapat')

    def request(self, offset):
        if self.start('archive-history', {'offset': offset, 'head': self.head}):
            self.busy = True
            self.status.set('Git geçmişi okunuyor…')
            self.update_controls()
        else:
            self.status.set('Git geçmişi okunamadı. Listeyi yenileyin.')

    def append_page(self, page):
        if page['offset'] == 0:
            rows = self.history.get_children()
            if rows:
                self.history.delete(*rows)
            self.count.set('1')
        self.head = page['head']
        self.more = page['more']
        for commit in page['commits']:
            self.history.insert('', 'end', values=(commit['id'][:10], commit['date'], commit['subject']))
        self.loaded = len(self.history.get_children())
        self.spin.configure(to=max(1, self.loaded))
        self.spin.focus_set()
        self.status.set(f'{self.loaded} commit listelendi.' if self.loaded else 'Bu depoda henüz commit yok.')
        self.update_controls()

    def complete(self, message):
        self.busy = False
        if message:
            self.status.set(message)
        self.update_controls()

    def export(self):
        count = self.selected_count()
        if count and not self.busy:
            output = _save_zip(self.window, f'AWCenter-son-{count}-commit')
            if output:
                self.close()
                self.start('archive-commits', {'output': output, 'count': count, 'head': self.head})

    def close(self):
        if self.busy:
            self.stop()
            self.status.set('İşlem durduruluyor…')
            return
        self.count.trace_remove('write', self.trace)
        self.window.destroy()
        self.closed()
