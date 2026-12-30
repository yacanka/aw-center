"""Acceptance checks for the database source and browser session of the local viewer."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPConnection
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import Mock, patch
import unittest
from urllib.parse import urlencode
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'backend'))

from scripts.certification_viewer.source import DatabaseSource, SourceError
from scripts.certification_viewer import preferences
from scripts.certification_viewer.server import ViewerHandler, ViewerServer
from scripts.verify_certification_exe import seed


class SampleReader:
    """Exercise real file and transaction handling with a small, synthetic schema."""

    def __init__(self, path, *, immutable=False):
        self.path = path

    def projects(self):
        db = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)
        try:
            return [{'slug': 'test', 'name': db.execute('SELECT name FROM project').fetchone()[0]}]
        finally:
            db.close()

    def documents(self, slug):
        return self.projects()


class ViewerSchemaTests(unittest.TestCase):
    def test_legacy_and_current_columns_produce_the_same_canonical_payloads(self):
        from compliance.offline_reader import DashboardReader

        now = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
        with TemporaryDirectory() as directory:
            legacy = Path(directory) / 'legacy.db'
            current = Path(directory) / 'current.db'
            seed(legacy, 1, legacy=True)
            seed(current, 1)
            with patch('compliance.offline_reader.datetime', wraps=datetime) as clock:
                clock.now.side_effect = now.astimezone
                current_reader = DashboardReader(current)
                legacy_reader = DashboardReader(legacy)
                documents = current_reader.documents('demo_tc')
                self.assertEqual(legacy_reader.documents('demo_tc'), documents)
                dashboard = current_reader.dashboard('demo_tc')
                self.assertEqual(legacy_reader.dashboard('demo_tc'), dashboard)

        self.assertEqual(dashboard['risk']['priorities'][0]['document_name'], 'Test document 1')

        document, = documents
        self.assertEqual(document['document_name'], 'Test document 1')
        self.assertEqual(document['document_no'], '1')
        self.assertEqual(document['document_issue'], '2')
        self.assertEqual(document['cover_page_issue'], '1')
        self.assertFalse({'name', 'number', 'issue', 'path'}.intersection(document))

    def test_schema_prefers_a_complete_current_trio_and_rejects_a_mixed_trio(self):
        from compliance.offline_reader import DashboardReadError, DashboardReader

        with TemporaryDirectory() as directory:
            path = Path(directory) / 'schema.db'
            seed(path, 1)
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript("""
                    ALTER TABLE compliance_compliancedocument ADD COLUMN name TEXT DEFAULT 'old name';
                    ALTER TABLE compliance_compliancedocument ADD COLUMN number TEXT DEFAULT 'old number';
                    ALTER TABLE compliance_compliancedocument ADD COLUMN issue TEXT DEFAULT 'old issue';
                """)
            reader = DashboardReader(path)
            document, = reader.documents('demo_tc')
            self.assertEqual(document['document_name'], 'Test document 1')
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript("""
                    ALTER TABLE compliance_compliancedocument DROP COLUMN document_name;
                    ALTER TABLE compliance_compliancedocument DROP COLUMN number;
                """)
            with self.assertRaises(DashboardReadError):
                reader.projects()


class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.file = self.root / 'örnek proje.db'
        db = sqlite3.connect(self.file)
        db.execute('CREATE TABLE project(name TEXT)')
        db.execute("INSERT INTO project VALUES ('Bir')")
        db.commit()
        db.close()
        self.source = DatabaseSource(self.root, SampleReader, network_path=lambda _: True)

    def test_failed_refresh_retains_validated_snapshot_and_read_time(self):
        initial = self.source.select(self.file)
        self.assertEqual(initial['source_kind'], 'backup')
        self.file.write_bytes(b'incomplete backup')
        with self.assertRaises(SourceError):
            self.source.refresh()
        current = self.source.status()
        self.assertEqual(current['projects'], initial['projects'])
        self.assertEqual(current['read_at'], initial['read_at'])
        self.assertTrue(current['warning'])
        self.assertEqual(self.source.read('documents', 'test'), initial['projects'])

    def test_concurrent_refresh_keeps_original_untouched(self):
        original = self.file.read_bytes()
        self.source.select(self.file)
        with ThreadPoolExecutor(max_workers=2) as executor:
            states = list(executor.map(lambda _: self.source.refresh(), range(2)))
        self.assertEqual(states[0]['projects'], states[1]['projects'])
        self.assertEqual(self.file.read_bytes(), original)

    def test_available_snapshot_remains_readable_during_replacement(self):
        self.source.select(self.file)
        started, release = Event(), Event()

        def stalled_backup(*args):
            started.set()
            release.wait(2)
            raise SourceError('Simulated interruption')

        with patch('scripts.certification_viewer.source._copy_backup', stalled_backup), ThreadPoolExecutor(2) as pool:
            refresh = pool.submit(self.source.refresh)
            self.assertTrue(started.wait(1))
            try:
                read = pool.submit(self.source.read, 'documents', 'test')
                self.assertEqual(read.result(timeout=1)[0]['name'], 'Bir')
            finally:
                release.set()
            with self.assertRaises(SourceError):
                refresh.result()
        self.source.close()
        self.assertEqual(list(self.root.glob('*.db')), [self.file])
        with self.assertRaises(SourceError):
            self.source.refresh()

    def test_network_journal_rejected(self):
        Path(str(self.file) + '-wal').write_bytes(b'pending')
        with self.assertRaises(SourceError):
            self.source.select(self.file)

    def test_rejected_post_drains_only_a_bounded_body_before_close(self):
        server = ViewerServer(self.source, self.root, settings_directory=self.root / 'settings')
        self.addCleanup(server.server_close)
        limit = preferences.MAX_BYTES + 1
        for length in (17, limit, limit * 2):
            with self.subTest(length=length):
                headers = (f'POST /viewer/theme HTTP/1.1\r\nHost: other.example\r\n'
                           f'Content-Length: {length}\r\n\r\n').encode()
                request = Mock()
                with BytesIO(headers + b'x' * length) as stream, patch.object(stream, 'close'):
                    request.makefile.return_value = stream
                    ViewerHandler(request, ('127.0.0.1', 0), server)
                    self.assertIn(b' 403 ', request.sendall.call_args_list[0].args[0])
                    self.assertEqual(len(stream.read()), max(0, length - limit))
        self.assertFalse(server.settings_directory.exists())

    def test_dashboard_preferences_survive_port_change_without_touching_source(self):
        original = self.file.read_bytes()
        self.source.select(self.file)
        directory = self.root / 'settings'

        def start():
            server = ViewerServer(self.source, self.root, settings_directory=directory)
            self.addCleanup(server.server_close)
            Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            return server

        def settings(server, body=None, slug='test', **headers):
            auth = {'X-Dashboard-Session': server.session, 'Content-Type': 'application/json',
                    'Origin': server.origin, **headers}
            with closing(HTTPConnection(*server.server_address, timeout=3)) as conn:
                path = f'/viewer/projects/{slug}/settings' if slug else '/viewer/theme'
                conn.request('GET' if body is None else 'POST', path, body, auth)
                response = conn.getresponse()
                payload = response.read()
                return response.status, json.loads(payload) if payload else None

        server = start()
        enabled = {'show_slice_labels': True}
        disabled = {'show_slice_labels': False}
        self.assertEqual(settings(server), (200, disabled))
        self.assertFalse(directory.exists())
        for body in (None, json.dumps(enabled)):
            self.assertEqual(settings(server, body, **{'X-Dashboard-Session': ''})[0], 403)
            self.assertEqual(settings(server, body, Origin='https://other.example')[0], 403)
            self.assertEqual(settings(server, body, Host='other.example')[0], 403)
            self.assertEqual(settings(server, body, 'another')[0], 404)
        for body in ('{}', '[]', '{', '{"show_slice_labels":1}', '{"show_slice_labels":true,"extra":2}', 'x' * 1025):
            self.assertEqual(settings(server, body)[0], 400)
        enabled.update(show_tc=False, show_stc=True, show_remaining=False, month_interval=6)
        for invalid in ({'month_interval': True}, {'month_interval': 5}, {'show_stc': 'yes'}):
            self.assertEqual(settings(server, json.dumps({**enabled, **invalid}))[0], 400)
        self.assertEqual(settings(server, json.dumps(enabled)), (200, enabled))
        other = start()
        self.assertNotEqual(other.origin, server.origin)
        self.assertEqual(settings(other), (200, enabled))
        self.assertEqual(settings(other, json.dumps(disabled)), (200, disabled))
        self.assertEqual(settings(server), (200, disabled))
        path, = directory.glob('*.json')
        path.write_bytes(b'invalid')
        self.assertEqual(settings(server), (200, disabled))
        self.assertEqual(settings(server, slug=None), (200, {'theme': 'system'}))
        self.assertEqual(settings(server, '{"theme":"light"}', None, Origin='https://other.example')[0], 403)
        self.assertEqual(settings(server, '{"theme":"invalid"}', None)[0], 400)
        self.assertEqual(settings(server, '{"theme":"dark"}', None), (200, {'theme': 'dark'}))
        self.assertEqual(settings(other, slug=None), (200, {'theme': 'dark'}))
        self.assertEqual(settings(other), (200, disabled))
        self.assertEqual(self.file.read_bytes(), original)

    def test_browser_handoff_is_single_use_and_private(self):
        self.source.select(self.file)
        (self.root / 'index.html').write_text('<meta name="dashboard-session" content="__DASHBOARD_SESSION__">')
        pdf = b'%PDF-1.4\n%%EOF\n'
        certificate = self.root / 'private-tc.pdf'
        certificate.write_bytes(pdf)
        server = ViewerServer(self.source, self.root, embedded_certificates={'test': pdf, 'another': pdf})
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)

        def request(method, path, body=None, headers=None):
            conn = HTTPConnection(*server.server_address, timeout=3)
            try:
                conn.request(method, path, body, headers or {})
                response = conn.getresponse()
                return response.status, dict(response.getheaders()), response.read()
            finally:
                conn.close()

        self.assertEqual(request('GET', '/viewer/projects')[0], 403)
        token = server.new_ticket()
        body = urlencode({'ticket': token})
        status, headers, _ = request('POST', '/open', body)
        self.assertEqual(status, 303)
        self.assertEqual(request('POST', '/open', body)[0], 403)
        self.assertEqual(request('GET', headers['Location'])[0], 403)
        status, _, page = request('GET', headers['Location'], headers={'Cookie': headers['Set-Cookie'].split(';')[0]})
        self.assertEqual(status, 200)
        self.assertIn(server.session.encode(), page)
        auth = {'X-Dashboard-Session': server.session}
        payload = request('GET', '/viewer/projects', headers=auth)[2]
        self.assertEqual(json.loads(payload)['projects'], [{'slug': 'test', 'name': 'Bir', 'has_tc_certificate': True}])
        self.assertNotIn(certificate.name.encode(), payload)
        image_url = '/viewer/projects/test/artwork'
        self.assertEqual(request('GET', image_url)[0], 403)
        self.assertEqual(request('GET', image_url, headers=auth)[0], 404)
        image = b'RIFF0000WEBPtest'
        key = 'img-' + 'a' * 28
        server.embedded_certificates[f'artwork:test:{key}'] = image
        with patch.object(self.source, 'status', return_value={
            'projects': [{'slug': 'test', 'selection': {'artwork': key}}],
        }):
            code, metadata, data = request('GET', image_url, headers=auth)
            self.assertEqual((code, metadata['Content-Type'], data), (200, 'image/webp', image))
            self.assertEqual(request('GET', image_url.replace('test', 'other'), headers=auth)[0], 404)
        cert_url = '/viewer/projects/test/tc-certificate'
        self.assertEqual(request('GET', cert_url)[0], 403)
        self.assertEqual(request('GET', '/viewer/projects/another/tc-certificate', headers=auth)[0], 404)
        status, headers, body = request('GET', cert_url, headers=auth)
        self.assertEqual((status, headers['Content-Type'], body), (200, 'application/pdf', pdf))
        self.assertEqual(headers['Content-Disposition'], 'attachment; filename="test-tc-certificate.pdf"')
        # A local PDF is never a fallback for a missing authorized attachment.
        server.embedded_certificates.clear()
        self.assertEqual(request('GET', cert_url, headers=auth)[0], 404)
        self.assertNotIn(b'has_tc_certificate', request('GET', '/viewer/projects', headers=auth)[2])
        server.embedded_certificates.update(test=pdf, another=pdf)
        self.assertEqual(request('GET', cert_url, headers=auth)[2], pdf)
        self.assertIn(b'has_tc_certificate', request('GET', '/viewer/projects', headers=auth)[2])
        self.assertEqual(request('GET', '/viewer/projects/another/tc-certificate', headers=auth)[0], 404)
        self.assertEqual(request('GET', '/viewer/projects', headers={**auth, 'Host': 'other.example'})[0], 403)
        self.assertEqual(request('POST', '/viewer/refresh', headers={**auth, 'Origin': 'https://other.example'})[0], 403)
        self.assertEqual(request('GET', '/assets/../index.html', headers=auth)[0], 404)


@unittest.skipUnless(os.name == 'nt', 'Uses native Windows path selection and Tk.')
class WindowsFileSelectionTests(unittest.TestCase):
    def test_frozen_tk_probe_reports_the_missing_startup_script(self):
        from scripts.certification_viewer import entrypoint

        with TemporaryDirectory() as work:
            bundle = Path(work)
            executable = bundle / 'CertificationDashboard.exe'
            with (patch.object(sys, '_MEIPASS', work, create=True),
                  patch.object(sys, 'executable', str(executable)),
                  patch.object(sys, 'argv', [str(executable), '--check-tk'])):
                with self.assertRaises(SystemExit) as failure:
                    entrypoint.main()

            self.assertEqual(failure.exception.code, 1)
            self.assertIn('_tcl_data/init.tcl', (bundle / 'tk-startup-error.txt').read_text(encoding='utf-8'))

    def test_frozen_tk_probe_recovers_missing_extracted_libraries(self):
        import tkinter as tk

        from scripts.certification_viewer import entrypoint

        root = tk.Tk()
        try:
            tcl_library = root.tk.eval('set tcl_library')
            tk_library = root.tk.eval('set tk_library')
        finally:
            root.destroy()

        with TemporaryDirectory(prefix='aw-tcl-ğ-') as work:
            bundle = Path(work).resolve()
            icon = Path(__file__).resolve().parents[3] / 'frontend/public/app/icons/favicon.ico'
            (bundle / 'favicon.ico').write_bytes(icon.read_bytes())
            with ZipFile(bundle / 'viewer-tk.zip', 'w') as archive:
                for source, destination in ((tcl_library, '_tcl_data'), (tk_library, '_tk_data')):
                    library = Path(source)
                    for file in library.rglob('*'):
                        if file.is_file():
                            archive.write(file, Path(destination) / file.relative_to(library))
            missing = str(bundle / 'missing')
            with (patch.dict(os.environ, TCL_LIBRARY=missing, TK_LIBRARY=missing),
                  patch.object(sys, '_MEIPASS', work, create=True),
                  patch.object(sys, 'executable', str(bundle / 'CertificationDashboard.exe')),
                  patch.object(sys, 'argv', ['CertificationDashboard.exe', '--check-tk']),
                  patch.object(entrypoint, 'embedded_viewer_configuration', return_value=('unused', False, {})),
                  patch.object(entrypoint, 'run_desktop') as open_dashboard):
                entrypoint.main()
                self.assertEqual(Path(tk.Tcl().eval('set tcl_library')), bundle / 'viewer-tk' / '_tcl_data')
                self.assertEqual(Path(os.environ['TK_LIBRARY']), bundle / 'viewer-tk' / '_tk_data')
                open_dashboard.assert_not_called()

    def test_valid_sources_start_without_any_network_confirmation(self):
        from scripts.certification_viewer import desktop

        embedded = r"\\files\reports\first.sqlite3"
        for selected, remembered in (
            (embedded, None),
            (embedded, embedded),
            (r"\\files\reports\second.sqlite3", embedded),
            (r"\\other\backups\another.db", None),
            (r"Z:\reports\mapped.sqlite", None),
            (r"C:\reports\local.db", None),
        ):
            with self.subTest(selected=selected, remembered=remembered):
                window = Mock(busy=False, remembered=remembered, trusted_network=False, embedded=embedded)
                window.closing.is_set.return_value = False
                window.path.get.return_value = selected
                with (patch("tkinter.messagebox.askyesno", return_value=False) as ask,
                      patch.object(desktop, "DatabaseSource") as source,
                      patch.object(desktop, "Thread") as thread):
                    desktop.ViewerWindow.open(window)
                ask.assert_not_called()
                source.assert_called_once_with(window.directory, desktop.DashboardReader)
                thread.assert_called_once_with(target=window.load, args=(selected, source.return_value), daemon=True)
                thread.return_value.start.assert_called_once_with()

    def test_invalid_source_stays_in_path_editor_without_opening(self):
        from scripts.certification_viewer import desktop

        window = Mock(busy=False)
        window.closing.is_set.return_value = False
        window.path.get.return_value = r"\\files\reports\..\other.db"
        with patch.object(desktop, "DatabaseSource") as source:
            desktop.ViewerWindow.open(window)
        source.assert_not_called()
        window.status.set.assert_called_once()

    def test_missing_embedded_path_can_be_replaced_and_remembered(self):
        import tkinter as tk
        from time import monotonic, sleep

        from scripts.certification_viewer.desktop import ViewerWindow, remembered_source

        with TemporaryDirectory() as work, patch.dict(os.environ, LOCALAPPDATA=work):
            directory = Path(work)
            embedded = str(directory / 'missing.sqlite3')
            alternate = directory / 'Türkçe dosya.db'
            seed(alternate, 1)
            root = tk.Tk()
            root.withdraw()

            def wait_for(predicate):
                deadline = monotonic() + 10
                while not predicate() and monotonic() < deadline:
                    root.update()
                    sleep(.02)
                self.assertTrue(predicate())

            with patch('scripts.certification_viewer.desktop.browser_handoff', return_value=True) as handoff:
                app = ViewerWindow(root, directory, directory, embedded)
                try:
                    wait_for(lambda: 'bulunamadı' in app.status.get())
                    handoff.assert_not_called()
                    app.path.set(str(alternate))
                    app.open()
                    wait_for(lambda: handoff.called)
                    self.assertEqual(remembered_source(app.preference), str(alternate))
                    self.assertEqual(app.server.source.read('dashboard', 'demo_tc')['total'], 1)
                finally:
                    app.close()
                    root.mainloop()
