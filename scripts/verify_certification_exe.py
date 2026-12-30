"""Exercise an actual personalized onefile on Windows against disposable records."""

from argparse import ArgumentParser
from base64 import b64decode
from contextlib import closing
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import shutil
import sqlite3
from struct import unpack_from
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / 'frontend/public/app/icons/favicon.ico'
sys.path.insert(0, str(ROOT / 'backend'))
from compliance.executable_config import certificate_trailer, database_path_trailer


def seed(path, count, *, legacy=False):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE orgs_project (id INTEGER PRIMARY KEY, slug TEXT, name TEXT, enabled INTEGER,
                label TEXT, "order" INTEGER, artwork TEXT, group_id INTEGER);
            CREATE TABLE orgs_projectgroup (id INTEGER PRIMARY KEY, key TEXT, label TEXT);
            CREATE TABLE orgs_projectcapability (project_id INTEGER, domain TEXT);
            CREATE TABLE orgs_panel (id INTEGER PRIMARY KEY, project_id INTEGER, name TEXT, ata TEXT);
            CREATE TABLE compliance_coverpage (id INTEGER PRIMARY KEY, project_id INTEGER, number TEXT, issue TEXT);
            CREATE TABLE compliance_documentstatus (project_id INTEGER, value TEXT, label TEXT);
            CREATE TABLE compliance_workflowevent (document_id TEXT, sequence INTEGER, status TEXT, effective_date TEXT);
            CREATE TABLE compliance_compliancedocument (
                id TEXT PRIMARY KEY, project_id INTEGER, panel_id INTEGER, cover_page_id INTEGER, name TEXT,
                number TEXT, issue TEXT, status TEXT, cat TEXT, moc TEXT, target_date TEXT, revised_target_date TEXT,
                release_date TEXT, created_at TEXT, path TEXT);
            INSERT INTO orgs_projectgroup VALUES (1, 'sample', 'Sample group');
            INSERT INTO orgs_project VALUES (1, 'demo_tc', 'Test project', 1, 'TC', 3, '', 1);
            INSERT INTO orgs_project VALUES (2, 'other', 'Other', 1, '', 1, '', NULL);
            INSERT INTO orgs_projectcapability VALUES (1, 'certification'), (1, 'office'), (2, 'jira');
            INSERT INTO orgs_panel VALUES (1, 1, 'Test panel', '27');
            INSERT INTO compliance_coverpage VALUES (1, 1, 'T-1', '1');
            INSERT INTO compliance_documentstatus VALUES (1, 'to_be_issued', 'To be issued');
        """)
        db.executemany(
            "INSERT INTO compliance_compliancedocument VALUES (?,1,1,1,?,?,'2','to_be_issued','A','1',"
            "'2025-01-01',NULL,NULL,'2025-01-01','private/legacy/path')",
            ((f'{i:032x}', f'Test document {i}', str(i)) for i in range(1, count + 1)),
        )
        if not legacy:
            db.executescript("""
                ALTER TABLE compliance_compliancedocument RENAME COLUMN name TO document_name;
                ALTER TABLE compliance_compliancedocument RENAME COLUMN number TO document_no;
                ALTER TABLE compliance_compliancedocument RENAME COLUMN issue TO document_issue;
                ALTER TABLE compliance_compliancedocument DROP COLUMN path;
            """)
        db.commit()


class BrowserPage(HTMLParser):
    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == 'form':
            self.action = fields['action']
        if tag == 'input' and fields.get('name') == 'ticket':
            self.ticket = fields['value']
        if tag == 'meta' and fields.get('name') == 'dashboard-session':
            self.session = fields['content']
        if tag == 'script' and 'src' in fields:
            self.script = fields['src']
        if tag == 'link' and fields.get('rel') == 'icon':
            self.icon = fields['href']


def verify_icon_resources(executable):
    from PyInstaller.utils.win32.winresource import get_resources

    icon = ICON.read_bytes()
    _, _, count = unpack_from('<HHH', icon)
    windows_sizes = {16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256}
    sizes = {(icon[6 + 16 * index] or 256, icon[7 + 16 * index] or 256) for index in range(count)}
    assert sizes == {(size, size) for size in windows_sizes}, f'Unexpected AW Center icon sizes: {sizes}'

    # Windows stores the ICO directory and the individual images as separate PE resources.
    resources = get_resources(str(executable), types=[3, 14])
    group, = (value for languages in resources[14].values() for value in languages.values())
    assert group[:6] == icon[:6]
    for index in range(count):
        ico_entry = 6 + 16 * index
        group_entry = 6 + 14 * index
        assert group[group_entry:group_entry + 12] == icon[ico_entry:ico_entry + 12]
        resource_id, = unpack_from('<H', group, group_entry + 12)
        size, offset = unpack_from('<II', icon, ico_entry + 8)
        assert list(resources[3][resource_id].values()) == [icon[offset:offset + size]]


def publish_backup(database, destination):
    staging = destination.with_suffix('.publishing')
    with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(staging)) as copy:
        source.backup(copy)
    staging.replace(destination)


def run(directory, count, share=None, *, legacy=False):
    db = directory / 'Test kaynağı.sqlite3'
    seed(db, count, legacy=legacy)
    artwork_key = 'img-' + 'a' * 28
    artwork = b64decode('UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA==')
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute('UPDATE orgs_project SET artwork=? WHERE id=1', (artwork_key,))
        if not legacy:
            connection.execute("ALTER TABLE compliance_compliancedocument ADD COLUMN company TEXT NOT NULL DEFAULT ''")
            connection.execute("UPDATE compliance_compliancedocument SET company='Test publisher' WHERE document_no='1'")
    selected = share / 'Dashboard yedeği.db' if share else db
    if share:
        publish_backup(db, selected)
    exe = directory / 'CertificationDashboard.exe'
    shutil.copyfile(ROOT / 'packaging/dist' / exe.name, exe)
    pdf = b'%PDF-1.4\n%%EOF\n'
    with exe.open('ab') as stream:
        stream.writelines(certificate_trailer([('demo_tc', pdf), (f'artwork:demo_tc:{artwork_key}', artwork)]))
        stream.write(database_path_trailer(str(selected), auto_open_network=bool(share)))
    # Intercept the default browser for automation. Production uses the same local HTML handoff.
    env = {**os.environ, 'TEMP': str(directory), 'TMP': str(directory), 'LOCALAPPDATA': str(directory),
           'BROWSER': f'"{Path(sys.executable).as_posix()}" -c pass %s'}
    start = monotonic()
    proc = subprocess.Popen([str(exe)], env=env, cwd=directory)
    try:
        opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        page = BrowserPage()
        while monotonic() - start < 60:
            if proc.poll() is not None:
                raise RuntimeError(f'Frozen viewer exited before browser handoff ({proc.returncode}).')
            html = next(directory.glob('AW-Certification-*/open.html'), None)
            if html and html.stat().st_size:
                page.feed(html.read_text(encoding='utf-8'))
                if hasattr(page, 'ticket'):
                    break
            sleep(0.1)
        else:
            raise TimeoutError('The packaged application did not open its dashboard.')
        origin = page.action.removesuffix('/open')
        with opener.open(page.action, urlencode({'ticket': page.ticket}).encode(), timeout=10) as reply:
            page.feed(reply.read().decode())
        with opener.open(origin + page.script, timeout=10) as script:
            assert len(script.read()) > 1000
        with opener.open(origin + page.icon, timeout=10) as icon:
            assert icon.headers.get_content_type() == 'image/vnd.microsoft.icon'
            assert icon.read() == ICON.read_bytes()
        assert not any((ROOT / 'frontend/dist-viewer/assets').glob('*.webp'))
        image_request = Request(origin + '/viewer/projects/demo_tc/artwork', headers={
            'X-Dashboard-Session': page.session,
        })
        with opener.open(image_request, timeout=10) as image:
            assert image.headers.get_content_type() == 'image/webp'
            assert image.read() == artwork

        def query(path, method='GET'):
            request = Request(origin + '/viewer/' + path, method=method, headers={'X-Dashboard-Session': page.session})
            with opener.open(request, timeout=30) as response:
                return json.load(response)

        initial = query('projects')
        assert initial['source_kind'] == ('backup' if share else 'local')
        project = {
            'slug': 'demo_tc', 'name': 'Test project', 'office': True,
            'selection': {'order': 3, 'label': 'TC', 'artwork': artwork_key,
                          'group': {'key': 'sample', 'label': 'Sample group'}},
        }
        assert initial['projects'] == [{**project, 'has_tc_certificate': True}]
        settings_path = 'projects/demo_tc/settings'
        assert query(settings_path) == {'show_slice_labels': False}
        enabled = {'show_slice_labels': True}
        save_settings = Request(
            origin + '/viewer/' + settings_path, data=json.dumps(enabled).encode(),
            headers={'X-Dashboard-Session': page.session, 'Origin': origin, 'Content-Type': 'application/json'},
        )
        with opener.open(save_settings, timeout=10) as response:
            assert json.load(response) == enabled
        assert query(settings_path) == enabled
        download = Request(origin + '/viewer/projects/demo_tc/tc-certificate', headers={
            'X-Dashboard-Session': page.session,
        })
        with opener.open(download, timeout=10) as response:
            assert response.headers.get_content_type() == 'application/pdf'
            assert response.read() == pdf
        dashboard = query('projects/demo_tc/dashboard')
        assert dashboard['total'] == count
        assert dashboard['risk']['priorities'][0]['document_name'] == 'Test document 1'
        expected_company = '' if legacy else 'Test publisher'
        assert dashboard['risk']['priorities'][0]['company'] == expected_company
        risk_page = query('projects/demo_tc/risks?page=2&level=very_high')
        assert (risk_page['page'], risk_page['count'], len(risk_page['results'])) == (2, count, 25)
        assert all(row['level'] == 'very_high' for row in risk_page['results'])
        first_read = monotonic() - start
        documents = query('projects/demo_tc/documents')
        assert len(documents) == count
        document = next(item for item in documents if item['document_no'] == '1')
        assert document['document_name'] == 'Test document 1' and document['document_issue'] == '2'
        assert document['company'] == expected_company
        assert document['cover_page_no'] == 'T-1' and document['cover_page_issue'] == '1'
        assert not {'name', 'number', 'issue', 'path'}.intersection(document)
        with closing(sqlite3.connect(db)) as writer:
            writer.execute("DELETE FROM compliance_compliancedocument WHERE id=?", (f'{1:032x}',))
            writer.execute("UPDATE orgs_project SET label='Revised' WHERE id=1")
            writer.commit()
        if share:
            # Simulate a broken publication. The last verified snapshot must survive.
            selected.write_bytes(b'incomplete backup')
            try:
                query('refresh', 'POST')
            except HTTPError as error:
                assert error.code == 409
            else:
                raise AssertionError('The damaged backup was accepted.')
            assert query('projects')['read_at'] == initial['read_at']
            assert query('projects/demo_tc/dashboard')['total'] == count
            publish_backup(db, selected)
        refresh = monotonic()
        query('refresh', 'POST')
        assert query('projects')['projects'][0]['selection']['label'] == 'Revised'
        with opener.open(download, timeout=10) as response:
            assert response.read() == pdf
        latest = query('projects/demo_tc/dashboard')
        assert latest['total'] == count - 1 and 'archived' not in latest
        schema = 'legacy' if legacy else 'canonical'
        print(f'EXE {exe.stat().st_size:,} bytes; {schema} schema; {count} documents; '
              f'launch to first dashboard response {first_read:.2f}s; refresh {monotonic() - refresh:.2f}s.')
    finally:
        if proc.poll() is None:
            # Only our synthetic acceptance process and its onefile child.
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True, timeout=15)
            proc.wait(timeout=10)


if __name__ == '__main__':
    if os.name != 'nt':
        raise SystemExit('Run this smoke check on Windows.')
    parser = ArgumentParser()
    parser.add_argument('--share-root', type=Path, help='Existing disposable UNC share for the SMB acceptance test.')
    args = parser.parse_args()
    verify_icon_resources(ROOT / 'packaging/dist/CertificationDashboard.exe')
    for legacy in (False, True):
        with TemporaryDirectory(prefix='certification-smoke-', ignore_cleanup_errors=True) as temp:
            if args.share_root:
                with TemporaryDirectory(dir=args.share_root) as share:
                    run(Path(temp), 2500, Path(share), legacy=legacy)
            else:
                run(Path(temp), 2500, legacy=legacy)
