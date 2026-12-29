from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from scripts.launcher.installation_permissions import secure_path
from scripts.launcher.restore_rehearsal import rehearsal_environment


@unittest.skipUnless(importlib.util.find_spec('django'), 'requires application dependencies')
class LegacyLocalTransferTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.destination = self.root / 'destination'
        self.destination.mkdir()
        secure_path(self.destination)
        self.snapshot = self.root / 'source'
        self.snapshot.mkdir()
        self.source = self.snapshot / 'database.sqlite3'
        with closing(sqlite3.connect(self.source)) as source:
            source.executescript('''
                CREATE TABLE auth_user(id, password, last_login, is_superuser, username, first_name, last_name,
                    email, is_staff, is_active, date_joined);
                INSERT INTO auth_user VALUES(10,'!',NULL,1,'A12345','Fixture','','fixture@example.invalid',1,1,'2026-12-20 00:00:00');
                CREATE TABLE auth_group(id, name);
                INSERT INTO auth_group VALUES(44,'Fixture editors');
                CREATE TABLE django_content_type(id, app_label, model);
                INSERT INTO django_content_type VALUES (210,'orgs','project');
                CREATE TABLE auth_permission(id, content_type_id, codename);
                INSERT INTO auth_permission VALUES (240,210,'view_project');
                CREATE TABLE auth_user_groups(user_id, group_id);
                INSERT INTO auth_user_groups VALUES(10,44);
                CREATE TABLE auth_group_permissions(group_id, permission_id);
                INSERT INTO auth_group_permissions VALUES(44,240);
                CREATE TABLE auth_user_user_permissions(user_id, permission_id);
                INSERT INTO auth_user_user_permissions VALUES(10,240);
                CREATE TABLE orgs_project(id, slug, name, enabled);
                INSERT INTO orgs_project VALUES(71,'fixture_project','Fixture Project',1);
                CREATE TABLE orgs_projectroleassignment(project_id, domain, role, user_id, group_id);
                INSERT INTO orgs_projectroleassignment VALUES(71,'compliance','editor',NULL,44);
                INSERT INTO orgs_projectroleassignment VALUES(71,'organization','manager',10,NULL);
                CREATE TABLE compliance_documentstatus(id, project_id, value, label, created_at);
                INSERT INTO compliance_documentstatus VALUES('d5a98664-d734-49e1-ab97-38dd37b4cc34',71,'unknown','Unknown','2026-12-20 00:00:00');
                CREATE TABLE integrations_jirasavedtoken(owner_id, ciphertext);
                INSERT INTO integrations_jirasavedtoken VALUES(10,'fixture-ciphertext');
                CREATE TABLE user_preferences(user_id, theme, has_particles, language, timezone, email_notifications,
                    push_notifications, sms_notifications, newsletter_subscribed, profile_visible, show_online_status,
                    show_activity, items_per_page, compact_view, extra_settings, created_at, updated_at, version);
                INSERT INTO user_preferences VALUES(10,'dark',0,'en','UTC',1,1,0,0,1,1,1,25,0,'{}',
                    '2026-12-20 00:00:00','2026-12-20 00:00:00',0);
            ''')
        self.catalog = self.root / 'catalog.json'
        self.catalog.write_text(json.dumps({'fixture_project': {'capabilities': ['compliance', 'organization']}}), encoding='utf-8')
        self.output = self.destination / 'database.sqlite3'
        self.output.touch()

    def transfer(self):
        path = Path(__file__).resolve().parents[3] / 'scripts/launcher/legacy_local_transfer.py'
        return subprocess.run([sys.executable, '-I', '-B', str(path), 'transfer', str(self.snapshot), str(self.catalog)],
                              cwd=self.destination, env=rehearsal_environment(self.destination), timeout=90,
                              capture_output=True, text=True, encoding='utf-8')

    def test_project_account_group_grants_and_owner_relations_are_preserved(self):
        original = self.source.read_bytes()
        result = self.transfer()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(result.stdout), {
            'projects': 1, 'accounts': 1, 'groups': 1, 'roles': 2, 'memberships': 1, 'statuses': 1,
        })
        with closing(sqlite3.connect(self.output)) as destination:
            roles = destination.execute('''SELECT p.slug, r.domain, r.role, r.user_id, g.name
                FROM orgs_projectroleassignment r JOIN orgs_project p ON p.id=r.project_id
                LEFT JOIN auth_group g ON g.id=r.group_id ORDER BY r.domain''').fetchall()
            self.assertEqual(roles, [('fixture_project', 'compliance', 'editor', None, 'Fixture editors'),
                                     ('fixture_project', 'organization', 'manager', 10, None)])
            self.assertEqual(destination.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(self.source.read_bytes(), original)

    def test_nonempty_unmapped_business_table_stops_before_initializing_target(self):
        with closing(sqlite3.connect(self.source)) as source:
            source.executescript('CREATE TABLE orgs_panel(id); INSERT INTO orgs_panel VALUES(1);')
        result = self.transfer()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), 'unsupported_records')
        self.assertEqual(self.output.stat().st_size, 0)
