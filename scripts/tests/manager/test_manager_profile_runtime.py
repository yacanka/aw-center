"""Public desktop actions preserve selected inputs and existing SQLite data."""
from contextlib import closing, nullcontext
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts.launcher.installation_permissions import secure_path
from scripts.launcher.model import LauncherError
from scripts.tests.launcher_test_support import create_project
from scripts.manager import profile_runtime as runner


class ProfileRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = create_project(self.root)
        self.project.python.parent.mkdir(parents=True)
        self.project.python.touch()
        self.home = self.root / 'manager'
        self.enterContext(patch.object(runner.profiles, 'installation_home', return_value=self.home))
        self.enterContext(patch('scripts.manager.profile_resources.selected_project', return_value=self.project))
        self.values = dict(profile='dev', source_root=str(self.root), backend_port='8200', host='localhost')
        self.ask = Mock(return_value=('A12345', 'fixture-password'))
        self.notify = Mock()

    def test_repair_preserves_incompatible_database_and_media_without_applying_migrations(self):
        runner.private_directory(self.home)
        database, media, _ = runner.storage_paths(self.values)
        database.parent.mkdir(parents=True, exist_ok=True)
        media.mkdir(parents=True, exist_ok=True)
        (media / 'document.txt').write_text('keep', encoding='utf-8')
        with closing(sqlite3.connect(database)) as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.executescript("CREATE TABLE django_migrations(app, name);"
                               "INSERT INTO django_migrations VALUES ('orgs', '0001_previous');"
                               "CREATE TABLE example(value TEXT); INSERT INTO example VALUES ('keep');")
        before = database.read_bytes()
        state = {'schema': 'pending', 'auto_migrate_safe': False, 'migration_plan': {
            'applied': [['orgs', '0001_previous']], 'required': [['orgs', '0001_current']]}}
        with patch('scripts.launcher.installation.backend_inspection', return_value=state), \
                patch.object(runner, '_identity'), patch.object(runner, '_django') as django:
            with self.assertRaisesRegex(LauncherError, 'orgs.0001_previous'):
                runner.execute('repair', self.values, self.notify, self.ask)
            archive = self.root / 'source.zip'
            with patch('scripts.manager.database_repair.prepare_migration_source', return_value=('f' * 40, archive)), \
                    patch('scripts.manager.database_repair.rehearse_migration_source',
                          return_value={'projects': 2, 'accounts': 1, 'session': True}) as rehearse:
                runner.execute('repair', self.values, self.notify, self.ask)
            rehearse.assert_called_once()
            self.assertIn('Kurtarma provası tamamlandı.', self.notify.call_args.args[1])
            django.assert_not_called()
        self.ask.assert_not_called()
        self.assertEqual(database.read_bytes(), before)
        snapshots = list((self.home / 'recovery' / 'dev').glob('schema-*'))
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(rehearse.call_args.args[:4], (self.project, snapshots[0], 'f' * 40, archive))
        with closing(sqlite3.connect(snapshots[0] / 'database.sqlite3')) as backup:
            self.assertEqual(backup.execute('SELECT value FROM example').fetchall(), [('keep',)])
        self.assertEqual((snapshots[0] / 'private_media' / 'document.txt').read_text(encoding='utf-8'), 'keep')

    def test_repair_checks_selected_recovery_pair_without_creating_a_copy(self):
        snapshot = runner.private_directory(self.root / ('schema-' + 'a' * 64))
        media = runner.private_directory(snapshot / 'private_media')
        database = snapshot / 'database.sqlite3'
        with closing(sqlite3.connect(database)) as conn:
            conn.executescript("CREATE TABLE django_migrations(app, name);"
                               "INSERT INTO django_migrations VALUES ('orgs', '0001_previous');")
        secure_path(database)
        manifest = snapshot / 'manifest.json'
        manifest.write_text(json.dumps({'database_sha256': hashlib.sha256(database.read_bytes()).hexdigest(),
                                        'media': {}}), encoding='utf-8')
        secure_path(manifest)
        env = self.root / 'verify.env'
        env.write_text(f'DATABASE_URL={runner._sqlite_url(database)}\nPRIVATE_MEDIA_ROOT="{media.as_posix()}"\n', encoding='utf-8')
        files = {path.name: path.read_bytes() for path in snapshot.iterdir() if path.is_file()}
        with patch('scripts.manager.database_repair._copy_database') as copy, \
                patch.object(runner, 'claim_storage') as claim, patch.object(runner, '_django') as django:
            runner.execute('repair', {**self.values, 'env_file': str(env)}, self.notify, self.ask)
            copy.assert_not_called()
            claim.assert_not_called()
            django.assert_not_called()
        self.assertEqual({path.name: path.read_bytes() for path in snapshot.iterdir() if path.is_file()}, files)
        self.notify.assert_any_call('phase', f'Mevcut kurtarma kopyası salt okunur doğrulandı. {snapshot}')

    def test_approved_transfer_selection_overrides_only_its_original_local_paths(self):
        original, private, _ = runner.storage_paths(self.values)
        config = runner.private_directory(self.home / 'config')
        target = runner.private_directory(self.home / 'state' / 'local-transfers' / ('a' * 32))
        media = runner.private_directory(target / 'private_media')
        database = target / 'database.sqlite3'
        database.touch()
        marker = config / 'dev-transfer.json'
        marker.write_text(json.dumps({'original': str(original), 'media': str(private), 'id': target.name}),
                          encoding='utf-8')
        secure_path(marker)
        self.assertEqual(runner.storage_paths(self.values)[:2], (database, media))
        other = self.root / 'different-local-data'
        self.assertEqual(runner.storage_paths({**self.values, 'data_dir': str(other)})[0], other / 'db.sqlite3')
        with self.assertRaisesRegex(LauncherError, 'ayrı'):
            runner.claim_storage(self.project, 'prod', database, self.root / 'prod-media')
        self.assertFalse(original.exists())

    def test_run_rejects_storage_changes_after_desktop_reservation(self):
        options = runner.run_options(self.values)
        values = dict(self.values, run_storage=[str(options.database), str(options.media)],
                      data_dir=str(self.root / 'different'))
        with patch.object(runner.runtime, 'require_port'), patch.object(runner, 'claim_storage') as claim, \
                patch.object(runner, '_identity'), patch.object(runner, '_first_database'), \
                patch.object(runner, '_serve') as serve:
            with self.assertRaisesRegex(LauncherError, 'veri yolları değişti'):
                runner.execute('run', values, self.notify, self.ask)
            claim.assert_not_called()
            serve.assert_not_called()

    def test_profile_data_directory_selects_database_and_private_files_together(self):
        for name in ('dev', 'prod'):
            folder = self.root.parent / ('Data + ' + name)
            values = dict(self.values, profile=name, data_dir=str(folder))
            settings, database, _ = runner._settings(self.project, values, runner.effective_connection(values), {})
            self.assertEqual(database, folder / 'db.sqlite3')
            self.assertEqual(Path(settings['PRIVATE_MEDIA_ROOT']), folder / 'private_media')
            self.assertEqual(runner.storage_paths(values)[:2], (database, folder / 'private_media'))
            self.assertFalse(folder.exists())

    def test_excluded_profile_clears_doors_targets_and_credentials_before_server_and_workers(self):
        values = dict(self.values, profile='prod', exclude_doors=True)
        selected = {'DOORS_EXECUTABLE': 'doors.exe', 'DOORS_DATABASE': 'fixture',
                    'DOORS_USERNAME': 'fixture', 'DOORS_PASSWORD': 'fixture'}
        connection = runner.effective_connection(values)
        settings, *_ = runner._settings(self.project, values, connection, selected)
        with patch.dict(os.environ, selected):
            self.assertTrue(all(runner.process.environment(settings)[key] == '' for key in selected))
        with patch.object(runner.process, 'server_console', return_value=nullcontext()), \
             patch.object(runner.runtime, 'start_production_backend'), \
             patch.object(runner, 'start_job_workers', return_value=[]) as workers, \
             patch.object(runner, '_ready'), patch.object(runner.process, 'supervise'):
            runner._serve(self.project, values, connection, settings, self.notify)
        self.assertFalse(workers.call_args.kwargs['include_doors_if_enabled'])

    def test_short_parallel_installation_write_waits_without_weakening_cli_lock(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        started = Event()

        def reserve():
            started.set()
            with runner.installation_lock(self.home, wait_seconds=2):
                return True

        with ThreadPoolExecutor(max_workers=1) as pool:
            with runner.installation_lock(self.home):
                with self.assertRaises(LauncherError):
                    with runner.installation_lock(self.home):
                        self.fail('An active writer must not share its lock')
                future = pool.submit(reserve)
                self.assertTrue(started.wait(1))
                self.assertRaises(TimeoutError, future.result, timeout=0.1)
            self.assertTrue(future.result(timeout=3))

    def test_first_launch_profiles_share_read_leases_but_exclude_source_writers(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from scripts.launcher.resource_locks import ResourceLockError, path_claims
        from scripts.manager.profile_tasks import profile_locks

        ready = Barrier(3, timeout=5)

        def run(profile):
            claims = {**path_claims(self.root), 'runtime': False, 'profile:' + profile: True}
            ready.wait()
            with profile_locks(self.home, claims):
                # Both leases must be held simultaneously, including on a fresh install.
                ready.wait()
                ready.wait()

        with ThreadPoolExecutor(max_workers=2) as pool:
            sessions = [pool.submit(run, name) for name in ('dev', 'prod')]
            ready.wait()
            ready.wait()
            with self.assertRaises(ResourceLockError) as conflict:
                with profile_locks(self.home, path_claims(self.root, write=True)):
                    self.fail('Cannot install while a profile is running')
            self.assertEqual(conflict.exception.code, 'resource_busy')
            ready.wait()
            for session in sessions:
                session.result()
        with profile_locks(self.home, path_claims(self.root, write=True)):
            pass

    def test_profile_actions_can_use_their_own_outputs_while_the_other_profile_is_running(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from scripts.launcher.resource_locks import path_claims
        from scripts.manager.profile_tasks import execute_profile, profile_locks

        with ThreadPoolExecutor(max_workers=1) as pool, \
                patch('scripts.manager.profile_tasks.worker_directory', return_value=self.root), \
                patch.object(runner, 'execute') as dispatch:
            for active, profile, action in (('dev', 'prod', 'build'), ('prod', 'dev', 'reset'),
                                            ('prod', 'dev', 'run'), ('dev', 'prod', 'run')):
                with self.subTest(active=active, action=action):
                    claims = {**path_claims(self.root), 'runtime': False, 'profile:' + active: True}
                    if active == 'prod':
                        claims.update(path_claims(self.project.frontend / 'dist', write=True))
                    messages = []
                    request = {'profile_action': action, 'values': {'profile': profile}}
                    with profile_locks(self.home, claims):
                        job = pool.submit(execute_profile, request, messages.append, self.ask, Event())
                        job.result(timeout=10)
                    self.assertEqual(messages, [{'type': 'done', 'ok': True}])
                    self.assertEqual(dispatch.call_args.args[:2], (action, {'profile': profile, 'source_root': str(self.root)}))

    def test_run_waits_for_a_shared_package_update_and_can_be_cancelled(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from scripts.launcher.resource_locks import path_claims
        from scripts.manager.profile_tasks import execute_profile, profile_locks

        request = {'profile_action': 'run', 'values': {'profile': 'prod'}}
        claims = {**path_claims(self.root, write=True), 'profile:dev': True, 'runtime': True}
        with ThreadPoolExecutor(max_workers=1) as pool, \
                patch('scripts.manager.profile_tasks.worker_directory', return_value=self.root), \
                patch.object(runner, 'execute') as dispatch:
            for cancel in (True, False):
                with self.subTest(cancel=cancel):
                    messages = []
                    stop, waiting = Event(), Event()

                    def emit(event):
                        messages.append(event)
                        if event['type'] == 'status':
                            waiting.set()

                    with profile_locks(self.home, claims):
                        job = pool.submit(execute_profile, request, emit, self.ask, stop)
                        self.assertTrue(waiting.wait(5))
                        dispatch.assert_not_called()
                        if cancel:
                            stop.set()
                            job.result(timeout=5)
                    job.result(timeout=5)
                    done = {'type': 'done', 'ok': True}
                    if cancel:
                        done['cancelled'] = True
                        dispatch.assert_not_called()
                    else:
                        dispatch.assert_called_once()
                    self.assertEqual(messages[-1], done)
            dispatch.reset_mock()
            duplicate = []
            with profile_locks(self.home, {'profile:prod': True}):
                job = pool.submit(execute_profile, request, duplicate.append, self.ask, Event())
                job.result(timeout=5)
            dispatch.assert_not_called()
            self.assertIn('Prod profilini kullanıyor', duplicate[0]['message'])
            self.assertEqual(duplicate[-1], {'type': 'done', 'ok': False})

    def _reset_fixture(self):
        db = self.project.backend / 'db.sqlite3'
        with closing(sqlite3.connect(db)) as conn:
            conn.executescript("CREATE TABLE django_migrations(app, name); CREATE TABLE orgs_project(id);"
                               "INSERT INTO django_migrations VALUES ('orgs', '0001_initial');")
        secure_path(db)
        self.values['reset_target'] = str(db)
        self.enterContext(patch.object(runner, '_identity'))
        return db

    def test_reset_confirms_only_after_verified_backup_and_cancel_preserves_database(self):
        db = self._reset_fixture()
        before = db.read_bytes()

        def decline(*, reset):
            self.assertEqual(Path(reset['database']), db)
            self.assertEqual(Path(reset['backup']).read_bytes(), before)
            self.assertEqual(db.read_bytes(), before)
            return False

        with self.assertRaises(runner.process.OperationCancelled):
            runner.execute('reset', self.values, self.notify, decline)
        self.assertEqual(db.read_bytes(), before)

    def test_reset_refuses_orphan_logs_and_other_profile_before_asking(self):
        db = self._reset_fixture()
        before = db.read_bytes()
        with self.assertRaises(LauncherError):
            runner.execute('reset', dict(self.values, profile='prod', data_dir=str(db.parent)), self.notify, self.ask)
        Path(str(db) + '-wal').touch()
        with self.assertRaises(LauncherError):
            runner.execute('reset', self.values, self.notify, self.ask)
        self.ask.assert_not_called()
        self.assertEqual(db.read_bytes(), before)

    def test_reset_rechecks_source_and_backup_after_confirmation(self):
        db = self._reset_fixture()
        for field in ('backup', 'database'):
            def tamper(*, reset):
                with Path(reset[field]).open('ab') as out:
                    out.write(b'changed')
                return True

            def answers(**kwargs):
                return tamper(**kwargs) if kwargs else ('A11111', 'fixture')

            with patch.object(runner, '_django'), patch.object(runner, '_command'), self.assertRaises(LauncherError):
                runner.execute('reset', self.values, self.notify, answers)
            self.assertTrue(db.read_bytes().startswith(b'SQLite format 3'))

    def test_reset_never_publishes_on_failed_backup_admin_cancel_or_migration_error(self):
        db = self._reset_fixture()
        before = db.read_bytes()
        with patch('scripts.manager.database_repair._copy_media', side_effect=OSError('full')), \
                self.assertRaises(OSError):
            runner.execute('reset', self.values, self.notify, self.ask)
        self.ask.assert_not_called()
        for admin in (None, ('A12345', 'fixture')):
            with patch.object(runner, '_django', side_effect=LauncherError('failed')), self.assertRaises(LauncherError):
                runner.execute('reset', self.values, self.notify, Mock(side_effect=[True, admin]))
            self.assertEqual(db.read_bytes(), before)

    def test_reset_blocks_busy_database_and_unrelated_sqlite_before_confirmation(self):
        db = self._reset_fixture()
        with closing(sqlite3.connect(db)) as writer:
            writer.execute('BEGIN IMMEDIATE')
            with self.assertRaisesRegex(LauncherError, 'kullanımda'):
                runner.execute('reset', self.values, self.notify, self.ask)
            writer.rollback()
            writer.execute('DROP TABLE orgs_project')
        with self.assertRaisesRegex(LauncherError, 'AW Center'):
            runner.execute('reset', self.values, self.notify, self.ask)
        self.ask.assert_not_called()

    def test_tls_key_publication_failure_restores_previous_state(self):
        cert = self.root / 'server.crt'
        key = self.root / 'server.key'
        original_replace = os.replace

        def fail_key(source, target):
            if target == key:
                raise PermissionError('key in use')
            original_replace(source, target)

        for existing_cert in (False, True):
            with self.subTest(existing_cert=existing_cert):
                if existing_cert:
                    cert.write_bytes(b'previous certificate')
                key.write_bytes(b'previous key')
                with patch.object(runner.os, 'replace', side_effect=fail_key), self.assertRaises(PermissionError):
                    runner._publish_tls_pair(cert, key, 'new certificate', 'new key')
                self.assertEqual(key.read_bytes(), b'previous key')
                self.assertEqual(cert.exists(), existing_cert)
                if existing_cert:
                    self.assertEqual(cert.read_bytes(), b'previous certificate')

    def test_tls_generation_completes_partial_pair_in_separate_directories(self):
        cert = self.root / 'certs' / 'server.crt'
        key = self.root / 'keys' / 'server.key'
        key.parent.mkdir()
        key.write_text('old key')
        other = key.with_name('other.key')
        other.write_text('unrelated')
        output = Mock(stdout=json.dumps(['new certificate', 'new key']))
        with patch.object(runner, '_command', return_value=output):
            runner.execute('tls', dict(self.values, profile='prod', tls_cert_file=str(cert),
                                       tls_key_file=str(key)), self.notify, self.ask)
        self.assertEqual(cert.read_text(), 'new certificate')
        self.assertEqual(key.read_text(), 'new key')
        self.assertEqual(other.read_text(), 'unrelated')

    def test_tls_same_or_linked_paths_cannot_replace_existing_file(self):
        cert = self.root / 'original'
        cert.write_bytes(b'preserve')
        linked = self.root / 'linked'
        os.link(cert, linked)
        output = Mock(stdout=json.dumps(['certificate', 'key']))
        with patch.object(runner, '_command', return_value=output):
            for key in (cert, linked):
                with self.subTest(key=key), self.assertRaises(LauncherError):
                    runner.execute('tls', dict(self.values, profile='prod', tls_cert_file=str(cert),
                                               tls_key_file=str(key)), self.notify, self.ask)
        self.assertEqual(cert.read_bytes(), b'preserve')

    def test_env_wins_without_profile_or_source_location_requirement(self):
        path = self.project.backend / 'unrelated.local.env'
        content = ('AWCENTER_DEPLOYMENT_MODE=development\nPORT=8101\nDEV_BACKEND_PORT=8302\n'
                   'TLS_KEY_FILE=keys/elsewhere.key\nDEBUG=True\nSECRET_KEY=fixture\n')
        path.write_text(content)
        values = {**self.values, 'profile': 'prod', 'env_file': str(path)}
        self.assertEqual(runner.env_fields(values), {'backend_port': '8101', 'tls_key_file': 'keys/elsewhere.key'})
        connection = runner.effective_connection(values)
        self.assertEqual(connection['backend_port'], 8101)
        self.assertEqual(Path(connection['tls_key_file']), self.project.backend / 'keys/elsewhere.key')
        settings, *_ = runner._settings(self.project, values, connection, runner._selected(values))
        self.assertEqual(settings['AWCENTER_DEPLOYMENT_MODE'], 'windows-native')
        self.assertNotIn('DEBUG', settings)
        self.assertEqual(path.read_text(), content)

    def test_account_links_are_not_profile_overrides(self):
        legacy = {'FRONTEND_RESET_URL': 'https://old.example/app/login',
                  'FRONTEND_INVITATION_URL': 'https://old.example/app/invite'}
        for name in ('dev', 'prod'):
            with self.subTest(profile=name):
                values = {**self.values, 'profile': name, 'host': '192.0.2.22'}
                connection = runner.effective_connection(values)
                settings, *_ = runner._settings(self.project, values, connection, legacy)
                self.assertTrue(legacy.keys().isdisjoint(settings))
                self.assertEqual(settings['IPV4_ADDRESS'], '192.0.2.22')
                self.assertEqual(settings['PORT'], '8200')

    def test_existing_database_with_no_users_never_opens_admin_or_applies_migrations(self):
        database = self.project.backend / 'existing.sqlite3'
        database.write_bytes(b'preserved data')
        path = self.project.backend / 'selected.env'
        path.write_text('DATABASE_URL=sqlite:///existing.sqlite3\nSECRET_KEY=existing-db-key\n')
        with patch.object(runner.runtime, 'require_port'), patch.object(runner, '_django') as django, \
             patch.object(runner, '_serve') as serve:
            runner.execute('run', {**self.values, 'env_file': str(path)}, self.notify, self.ask)
        self.ask.assert_not_called()
        django.assert_not_called()
        self.assertEqual(serve.call_args.args[3]['SECRET_KEY'], 'existing-db-key')
        self.assertEqual(database.read_bytes(), b'preserved data')

    def test_selected_migration_precedes_checks_and_server_in_both_profiles(self):
        steps = Mock()
        tls = runner.private_directory(self.home / 'tls/prod')
        (tls / 'server.crt').touch()
        (tls / 'server.key').touch()
        with patch.object(runner.runtime, 'require_port'), \
             patch.object(runner, '_migrate_existing_database', steps.migrate, create=True), \
             patch.object(runner, '_gates', steps.gates), patch.object(runner, '_serve', steps.serve), \
             patch.object(ssl, 'SSLContext'):
            for profile, expected in [('dev', ['migrate', 'serve']), ('prod', ['migrate', 'gates', 'serve'])]:
                with self.subTest(profile=profile):
                    steps.reset_mock()
                    database = self.root / (profile + '.sqlite3')
                    database.touch()
                    env = self.project.backend / (profile + '.env')
                    env.write_text(f'DATABASE_URL={runner._sqlite_url(database)}\nSECRET_KEY=fixture\n')
                    runner.execute('run', {**self.values, 'profile': profile, 'env_file': str(env),
                                           'migrate_on_start': True, 'migration_check': True}, self.notify, self.ask)
                    self.assertEqual([call[0] for call in steps.mock_calls], expected)
                    self.assertEqual(steps.migrate.call_args.args[2], database)
        self.ask.assert_not_called()

    def test_failed_selected_migration_prevents_server_start(self):
        database = self.project.backend / 'existing.sqlite3'
        database.touch()
        env = self.project.backend / 'local.env'
        env.write_text('DATABASE_URL=sqlite:///existing.sqlite3\nSECRET_KEY=fixture\n')
        with patch.object(runner.runtime, 'require_port'), patch.object(runner, '_serve') as serve, \
             patch.object(runner, '_migrate_existing_database', create=True, side_effect=LauncherError('migration failed')):
            with self.assertRaisesRegex(LauncherError, 'migration failed'):
                runner.execute('run', {**self.values, 'env_file': str(env), 'migrate_on_start': True},
                               self.notify, self.ask)
        serve.assert_not_called()

    def test_selected_migration_initializes_a_new_database_once(self):
        with patch.object(runner.runtime, 'require_port'), patch.object(runner, '_serve'), \
             patch.object(runner, '_command'), patch.object(runner, '_django') as django, \
             patch.object(runner, '_migrate_existing_database', create=True) as migrate:
            runner.execute('run', {**self.values, 'migrate_on_start': True}, self.notify, self.ask)
        self.ask.assert_called_once()
        self.assertEqual(django.call_args.args[2], ['migrate', '--noinput'])
        django.assert_called_once()
        migrate.assert_not_called()

    def test_empty_selected_value_remains_locked_and_control_keys_do_not_reach_children(self):
        path = self.project.backend / 'application.env'
        path.write_text('IPV4_ADDRESS=\nDEV_FRONTEND_PORT=unused\nAWCENTER_ENV_FILE=some-other-file\nPATH=untrusted\n')
        values = {**self.values, 'profile': 'prod', 'env_file': str(path)}
        self.assertEqual(runner.env_fields(values)['host'], '')
        self.assertNotIn('PATH', runner._selected(values))
        self.assertNotIn('AWCENTER_ENV_FILE', runner._selected(values))
        self.assertEqual(runner.effective_connection(values)['frontend_port'], 5173)
        with self.assertRaisesRegex(LauncherError, 'IPV4_ADDRESS'):
            runner.execute('run', values, self.notify, self.ask)

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_new_local_database_keeps_windows_inheritance_and_prod_is_private(self):
        from scripts.launcher.installation_permissions import _WindowsAcl, require_private

        with patch.object(runner, '_django'), patch.object(runner, '_command'):
            for name in ('dev', 'prod'):
                database = self.root / (name + '.sqlite3')
                profile = {'name': name, 'installation_home': str(self.home)}
                runner._first_database(self.project, database, {}, self.ask, self.notify, profile)
                if name == 'prod':
                    require_private(database)
                else:
                    # Local uses the token's default owner, which can be a group
                    # on elevated runners. Inspect the actual inherited grants.
                    acl = _WindowsAcl(configuration_file=False, maintenance=False)
                    with acl.open(database, apply=False, repair_inheritance=False, file_descriptor=None):
                        dacl, protected = acl.read_acl(initializing=True)
                        self.assertFalse(protected)
                        count = acl.ace_count(dacl)
                        self.assertGreater(count, 0)
                        for index in range(count):
                            ace, _ = acl.read_ace(dacl, index)
                            self.assertTrue(ace.flags & 0x10)  # INHERITED_ACE

    def test_failed_first_admin_keeps_final_database_absent_and_retryable(self):
        database = self.project.backend / 'new.sqlite3'
        with patch.object(runner, '_django') as django, patch.object(runner, '_command', side_effect=LauncherError('admin')):
            with self.assertRaisesRegex(LauncherError, 'admin'):
                runner._first_database(self.project, database, {}, self.ask, self.notify)
        self.assertFalse(database.exists())
        self.assertNotEqual(django.call_args.args[1]['DATABASE_URL'], 'sqlite:///' + database.as_posix())
        with patch.object(runner, '_django'), patch.object(runner, '_command') as admin:
            runner._first_database(self.project, database, {}, self.ask, self.notify)
        self.assertTrue(database.is_file())
        self.assertEqual(json.loads(admin.call_args.kwargs['payload'])['username'], 'A12345')
        self.assertEqual(admin.call_args.args[0][-1], 'initial-admin-json')
        self.assertNotIn('fixture-password', str(admin.call_args.args))

    def test_missing_database_with_surviving_sqlite_journal_is_not_initialized(self):
        database = self.project.backend / 'existing.sqlite3'
        journal = database.with_name(database.name + '-wal')
        journal.write_bytes(b'existing-journal')
        with self.assertRaisesRegex(LauncherError, 'SQLite günlük'):
            runner._first_database(self.project, database, {}, self.ask, self.notify)
        self.ask.assert_not_called()
        self.assertFalse(database.exists())
        self.assertEqual(journal.read_bytes(), b'existing-journal')

    def test_each_gate_runs_only_its_selected_command(self):
        for field, args in [('deploy_check', ['check', '--deploy']), ('migration_check', ['migrate', '--check']),
                           ('collectstatic', ['collectstatic', '--noinput']), ('verify_frontend', ['verify_frontend_artifact'])]:
            with self.subTest(field=field), patch.object(runner, '_django') as django:
                runner._gates(self.project, {}, {}, self.notify)
                django.assert_not_called()
                runner._gates(self.project, {field: True}, {}, self.notify)
                django.assert_called_once_with(self.project, {}, args)

    def test_run_without_env_uses_separate_defaults_and_prepares_prod_only_once(self):
        def build(project, notify):
            (project.frontend / 'dist').mkdir()
            (project.frontend / 'dist/index.html').touch()

        def django(project, settings, args, **kwargs):
            if args[0] == 'collectstatic':
                (Path(settings['STATIC_ROOT']) / 'assets').mkdir(parents=True)

        with patch.object(runner.runtime, 'require_port'), patch.object(runner, '_serve') as serve, \
             patch.object(runner, '_build_frontend', side_effect=build) as compile_web, \
             patch.object(runner, '_django', side_effect=django) as commands, patch.object(ssl, 'SSLContext'), \
             patch.object(runner, '_command', return_value=Mock(stdout=json.dumps(['certificate', 'private key']))):
            for profile, port, db in [('dev', 8000, self.project.backend / 'db.sqlite3'),
                                      ('prod', 443, self.home / 'state/production/db.sqlite3')]:
                with self.subTest(profile=profile):
                    values = {'profile': profile, 'source_root': str(self.root)}
                    runner.execute('run', values, self.notify, self.ask)
                    _, _, connection, settings, _ = serve.call_args.args
                    self.assertEqual((connection['host'], connection['backend_port']), ('127.0.0.1', port))
                    self.assertEqual(settings['DATABASE_URL'], runner._sqlite_url(db))
                    self.assertTrue(db.is_file())
                    if profile == 'dev':
                        compile_web.assert_not_called()
                        self.assertFalse(Path(connection['tls_key_file']).exists())
                    else:
                        self.assertEqual(Path(connection['tls_cert_file']).read_text(), 'certificate')
                        self.assertEqual(Path(connection['tls_key_file']).read_text(), 'private key')
                    env = self.root / 'extra.env'
                    env.write_text('PORT=9443\nTEAMCENTER_BASE_URL=https://teamcenter.example.test\n')
                    runner.execute('run', dict(values, env_file=str(env)), self.notify, self.ask)
                    restarted = serve.call_args.args[3]
                    self.assertEqual(restarted['PORT'], '9443')
                    self.assertEqual(restarted['TEAMCENTER_BASE_URL'], 'https://teamcenter.example.test')
                    for field in ('DATABASE_URL', 'SECRET_KEY', 'INTEGRATION_CREDENTIAL_ENCRYPTION_KEY'):
                        self.assertEqual(restarted[field], settings[field])
        self.assertEqual(self.ask.call_count, 2)
        compile_web.assert_called_once()
        self.assertEqual([call.args[2][0] for call in commands.call_args_list], ['migrate', 'migrate', 'collectstatic'])

    def test_prod_start_never_creates_custom_or_replaces_partial_tls_files(self):
        values = dict(self.values, profile='prod')
        with patch.object(runner, '_create_tls') as generate, patch.object(runner.runtime, 'require_port'):
            with self.assertRaisesRegex(LauncherError, 'TLS'):
                runner.execute('run', dict(values, tls_cert_file=str(self.root / 'custom.crt')), self.notify, self.ask)
            key = Path(runner.effective_connection(values)['tls_key_file'])
            key.parent.mkdir(parents=True)
            key.write_bytes(b'preserve')
            with self.assertRaisesRegex(LauncherError, 'TLS'):
                runner.execute('run', values, self.notify, self.ask)
            self.assertEqual(key.read_bytes(), b'preserve')
            generate.assert_not_called()
        self.ask.assert_not_called()

    def test_frontend_build_failure_identifies_only_locked_imports_and_safe_remedies(self):
        lock = self.project.frontend / 'package-lock.json'
        lock.write_text(json.dumps({'packages': {'node_modules/pptxgenjs': {'version': '4.0.1'}}}))
        cases = [
            ('Rolldown failed to resolve import "pptxgenjs" from "private-value"', 'pptxgenjs.*Paketleri kur'),
            ("Cannot find package 'private-value' imported from file:///secret", 'Eksik paketleri listele'),
            ('Error: EPERM: operation not permitted', 'EPERM.*izin'),
            ('Error: ENOSPC: no space left on device', 'Diskte'),
            ('Error: Cannot find native binding', 'Windows.*Paketleri kur'),
            ('FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory', 'bellek'),
            ('unrecognized error', 'belirlenemedi'),
        ]
        with patch('scripts.manager.profile_resources.node_environment', return_value={}), \
             patch.object(runner.process, 'npm_command', return_value=['npm']), \
             patch.object(runner.process, 'controlled_run') as run:
            for error, expected in cases:
                with self.subTest(error=error):
                    run.return_value = subprocess.CompletedProcess([], 1, 'token=private-value',
                                                                  error + '\nhttps://secret.invalid')
                    with self.assertRaisesRegex(LauncherError, expected) as failure:
                        runner._build_frontend(self.project, self.notify)
                    message = str(failure.exception)
                    self.assertIn('Çıkış kodu: 1', message)
                    self.assertNotIn('private-value', message)
                    self.assertNotIn('secret', message)
        self.assertEqual(run.call_count, len(cases))

    def test_build_diagnostics_preserve_failure_when_lock_is_unreadable(self):
        from scripts.manager.profile_diagnostics import frontend_build_failure

        lock = self.project.frontend / 'package-lock.json'
        lock.write_text('{')
        result = subprocess.CompletedProcess([], 2, "Cannot find module 'private-value'", '')
        message = frontend_build_failure(self.project.frontend, result)
        self.assertIn('Eksik paketleri listele', message)
        self.assertIn('Çıkış kodu: 2', message)
        self.assertNotIn('private-value', message)

    def test_failed_gates_report_only_actionable_safe_fields(self):
        with patch.object(runner.process, 'controlled_run') as run:
            run.side_effect = [subprocess.CompletedProcess([], 1, '', ''),
                               subprocess.CompletedProcess([], 0, '[X] auth.0001_old\n[ ] users.0012_example\n', '')]
            with self.assertRaisesRegex(LauncherError, 'users.0012_example'):
                runner._django(self.project, {}, ['migrate', '--check'])
            run.side_effect = None
            run.return_value = subprocess.CompletedProcess([], 1, '', '(awcenter.E040) secret=raw-private-value\n')
            with self.assertRaisesRegex(LauncherError, 'awcenter.E040.*DEBUG=False') as failure:
                runner._django(self.project, {'EMAIL_HOST_PASSWORD': 'private'}, ['check', '--deploy'])
            self.assertNotIn('raw-private-value', str(failure.exception))
            self.assertEqual(run.call_args.kwargs['env']['EMAIL_HOST_PASSWORD'], '')
            run.return_value = subprocess.CompletedProcess([], 1, '', 'Collected frontend asset is missing or empty: assets/main.js\n')
            with self.assertRaisesRegex(LauncherError, 'assets/main.js'):
                runner._django(self.project, {}, ['verify_frontend_artifact'])

    def test_migration_diagnostics_distinguish_startup_and_storage_failures(self):
        cases = [
            ('ImproperlyConfigured: DOORS_PASSWORD must contain a Base64-encoded UTF-8 value.',
             'DOORS_PASSWORD.*Base64'),
            ("ValueError: Unknown level: 'private-value'", 'LOG_LEVEL'),
            ('ImportError: DLL load failed while importing _sqlite3: private-value', 'SQLite.*Python'),
            ('OperationalError: unable to open database file', 'SQLite.*klasör'),
            ('OperationalError: attempt to write a readonly database', 'yazma izni'),
            ('OperationalError: database or disk is full', 'disk'),
            ('OperationalError: disk I/O error', 'disk'),
            ('OperationalError: no such column: private-value', 'sütun.*şema.*migration'),
            ('OperationalError: no such table: private-value', 'tablo.*şema.*migration'),
            ('InconsistentMigrationHistory: private-value', 'migration geçmişi.*sürüm'),
            ('IntegrityError: UNIQUE constraint failed: private-value', 'yinelenen'),
            ('IntegrityError: FOREIGN KEY constraint failed', 'ilişkili'),
        ]
        with patch.object(runner.process, 'controlled_run') as run:
            for error, expected in cases:
                with self.subTest(error=error):
                    run.return_value = subprocess.CompletedProcess([], 1, '', 'private-value\n' + error)
                    with self.assertRaisesRegex(LauncherError, expected) as failure:
                        runner._django(self.project, {}, ['migrate', '--noinput'])
                    self.assertNotIn('private-value', str(failure.exception))
                    self.assertNotIn('denetle ve onar', str(failure.exception))
                    self.assertNotIn('migration geçmişini', str(failure.exception))

    def test_migration_error_reports_only_the_last_step_and_exit_code(self):
        output = ('  Applying auth.0001_initial... OK\nprivate-value\n'
                  '  Applying users.0002_account_setup_20261228...')
        with patch.object(runner.process, 'controlled_run') as run:
            run.return_value = subprocess.CompletedProcess([], 17, output, 'RuntimeError: private-value')
            with self.assertRaisesRegex(LauncherError, 'users.0002_account_setup_20261228') as failure:
                runner._django(self.project, {}, ['migrate', '--noinput'])
            message = str(failure.exception)
            self.assertIn('17', message)
            self.assertNotIn('private-value', message)
            self.assertNotIn('auth.0001', message)

    def test_selected_profile_settings_are_preserved_when_isolating_django(self):
        selected = {'TEAMCENTER_USERNAME': 'explicit', 'DOORS_PASSWORD': 'explicit',
                    'LOG_LEVEL': 'WARNING', 'TEAMCENTER_BASE_URL': 'https://teamcenter.example.test'}
        with patch.dict(os.environ, {'TEAMCENTER_USERNAME': 'external', 'DOORS_PASSWORD': 'external',
                                    'LOG_LEVEL': 'debug', 'PYTHONHOME': 'external'}):
            settings, *_ = runner._settings(self.project, self.values, runner.effective_connection(self.values), selected)
            env = runner.process.environment(settings)
        self.assertEqual(env['TEAMCENTER_USERNAME'], '')
        for key, value in selected.items():
            if key != 'TEAMCENTER_USERNAME':
                self.assertEqual(env[key], value)
        self.assertFalse(env.get('PYTHONHOME'))

    def test_local_reload_controls_both_actual_start_commands(self):
        values = {**self.values, 'live_reload': False}
        vite_entry = self.project.frontend / 'node_modules/vite/bin/vite.js'
        vite_entry.parent.mkdir(parents=True)
        vite_entry.touch()
        with patch('scripts.manager.profile_resources.node_environment', return_value={'AWCENTER_MANAGED_NODE': 'node.exe'}), \
             patch.object(runner.process, 'server_console', return_value=nullcontext()), \
             patch.object(runner.process, 'start') as start, patch.object(runner, 'start_job_workers', return_value=[]), \
             patch.object(runner, '_ready'), patch.object(runner.process, 'supervise') as supervise:
            runner._serve(self.project, values, runner.effective_connection(values), {}, self.notify)
            health = supervise.call_args.kwargs['health']
            self.notify.assert_called_once_with('ready', 'http://localhost:5173/app/')
            backend_url = 'http://localhost:8200/health/ready/'
            vite_url = 'http://localhost:5173/app/'
            failures = {backend_url: 'HTTP 503: önbellek'}

            def probe(url, certificate=None, *, diagnostic):
                if url in failures:
                    diagnostic(failures[url])
                    return False
                return True

            clock = Mock(monotonic=Mock(return_value=1))
            with patch.object(runner, 'time', clock), \
                 patch.object(runner, 'probe_http', side_effect=probe) as http:
                health()
                clock.monotonic.return_value = 2
                health()
                clock.monotonic.return_value = 12
                health()
                failures = {vite_url: 'bağlantı reddedildi'}
                clock.monotonic.return_value = 23
                health()
                failures = {}
                clock.monotonic.return_value = 34
                health()
            self.assertEqual([item.args[0] for item in http.call_args_list], [backend_url, vite_url] * 4)
            phases = [call.args[1] for call in self.notify.call_args_list if call.args[0] == 'phase']
            self.assertEqual(len(phases), 3)
            self.assertIn('önbellek', phases[0])
            self.assertIn('hizmet hazır değil', phases[1].lower())
            self.assertIn('Vite', phases[1])
            self.assertIn('hazır.', phases[2])
        web, vite = start.call_args_list
        self.assertIn('--noreload', web.args[0])
        self.assertEqual(web.kwargs['extra_env']['AWCENTER_VITE_DEV_SERVER'], '1')
        self.assertEqual(vite.args[0][0], 'node.exe')
        self.assertEqual(vite.args[0][1].name, 'vite.js')
        self.assertEqual(vite.kwargs['extra_env']['AWCENTER_VITE_RELOAD'], '0')
        self.assertEqual(start.call_count, 2)

    def test_prod_health_requires_django_readiness_without_a_vite_probe(self):
        values = dict(self.values, profile='prod', host='127.0.0.1')
        connection = runner.effective_connection(values)
        with patch.object(runner.process, 'server_console', return_value=nullcontext()), \
             patch.object(runner.runtime, 'start_production_backend') as start, \
             patch.object(runner, 'start_job_workers', return_value=[]), \
             patch.object(runner, '_ready'), patch.object(runner.process, 'supervise') as supervise, \
             patch.object(runner, 'probe_http', return_value=True) as http:
            runner._serve(self.project, values, connection, {'AWCENTER_VITE_DEV_SERVER': '1'}, self.notify)
            supervise.call_args.kwargs['health']()

        self.assertEqual(start.call_args.args[5]['AWCENTER_VITE_DEV_SERVER'], '0')
        self.assertEqual(http.call_args.args, ('https://127.0.0.1:8200/health/ready/', connection['tls_cert_file']))
        self.assertEqual(http.call_count, 1)

    def test_prod_readiness_accepts_startup_marker_before_notification_scan(self):
        markers = self.root / 'markers'
        markers.mkdir()
        for name in ('job', 'notification-ready', 'cleanup'):
            (markers / name).touch()
        children = [Mock(**{'poll.return_value': None}) for _ in range(4)]
        with patch.object(runner, 'probe_http', return_value=True), \
             patch.object(runner.time, 'monotonic', side_effect=(0, 0, 90)), \
             patch.object(runner.time, 'sleep'):
            runner._ready(children, 'https://127.0.0.1', 'server.crt', None, markers, Mock())

    def test_startup_diagnostic_returns_missing_module_and_withholds_other_output(self):
        failure = subprocess.CompletedProcess([], 1, '', "ModuleNotFoundError: No module named 'django'\npassword=private")
        with patch.object(runner.process, 'controlled_run', return_value=failure):
            message = runner._startup_diagnostic(self.project, {}, True)
        self.assertIn('Eksik Python modülü: django', message)
        self.assertNotIn('private', message)

    def test_relative_legacy_data_keys_and_new_database_defaults(self):
        home = runner.private_directory(self.home / 'config')
        legacy = {'DATABASE_URL': 'sqlite:///previous.sqlite3', 'SECRET_KEY': 'previous-db-key',
                  'JIRA_SESSION_ENCRYPTION_KEY': 'previous-jira-key'}
        runner.profiles._write_new(home / 'dev.env', runner.profiles._environment_content(legacy))
        path = self.project.backend / 'previous.sqlite3'
        path.touch()
        connection = runner.effective_connection(self.values)
        settings, database, stored = runner._settings(self.project, self.values, connection, {})
        runner._identity(self.project, self.home, database, settings, stored)
        self.assertEqual(path, database)
        self.assertEqual(settings['SECRET_KEY'], 'previous-db-key')
        self.assertNotIn('JIRA_SESSION_ENCRYPTION_KEY', settings)
        key = settings['INTEGRATION_CREDENTIAL_ENCRYPTION_KEY']
        runner.profiles._validate_identity_keys(settings)
        restarted, _, stored = runner._settings(self.project, self.values, connection, {})
        runner._identity(self.project, self.home, database, restarted, stored)
        self.assertEqual(restarted['INTEGRATION_CREDENTIAL_ENCRYPTION_KEY'], key)
        prod = {**self.values, 'profile': 'prod'}
        _, prod_db, _ = runner._settings(self.project, prod, runner.effective_connection(prod), {})
        self.assertEqual(prod_db, self.home / 'state' / 'production' / 'db.sqlite3')

    def test_default_and_current_opposite_storage_are_reserved(self):
        custom_db = self.root / 'team+one.sqlite3'
        custom_media = self.root / 'documents'
        self.assertEqual(runner._sqlite_path(self.project.backend, runner._sqlite_url(custom_db)), custom_db)
        runner.claim_storage(self.project, 'prod', custom_db, custom_media)
        for db, media in [(custom_db, self.root / 'local-artifacts'), (self.root / 'local.sqlite3', custom_media / 'nested'),
                          (self.home / 'state/production/db.sqlite3', self.root / 'local-artifacts')]:
            with self.subTest(db=db, media=media), self.assertRaisesRegex(LauncherError, 'ayrı DATABASE_URL'):
                runner.claim_storage(self.project, 'dev', db, media)
        runner.claim_storage(self.project, 'prod', self.root / 'new.sqlite3', self.root / 'other-documents')
        runner.claim_storage(self.project, 'dev', custom_db, custom_media)

    def test_role_environments_preserve_notification_mail_without_vendor_credentials(self):
        from scripts.tests.launcher.test_launcher_jobs import add_worker_command, add_auxiliary_worker_commands
        add_worker_command(self.project)
        add_auxiliary_worker_commands(self.project)
        targets = {
            'JIRA_URL': 'https://jira.example.test', 'DOCPROOF_URL': 'https://docproof.example.test',
            'TEAMCENTER_BASE_URL': 'https://teamcenter.example.test',
            'NUMARATOR_BASE_URL': 'https://numarator.example.test', 'DOORS_EXECUTABLE': 'doors.exe',
            'DOORS_DATABASE': '36677@doors.example.test',
        }
        config = {**targets, 'AWCENTER_MAIL_TRANSPORT': 'django', 'AWCENTER_PASSWORD': 'shared-fixture', 'EMAIL_HOST_PASSWORD': 'smtp-fixture',
                  'TEAMCENTER_PASSWORD': 'vendor-fixture', 'INTEGRATION_CREDENTIAL_ENCRYPTION_KEY': 'jira-fixture'}
        with patch('scripts.launcher.job_worker.start') as start:
            runner.start_job_workers(self.project, config, protect_credentials=True, isolate_integrations=True)
        job, notification, cleanup = [call.kwargs['extra_env'] for call in start.call_args_list]
        self.assertEqual(job['EMAIL_HOST_PASSWORD'], '')
        self.assertEqual(notification['EMAIL_HOST_PASSWORD'], 'smtp-fixture')
        self.assertEqual(cleanup['EMAIL_HOST_PASSWORD'], '')
        for env in (notification, cleanup):
            self.assertEqual(env['AWCENTER_PASSWORD'], '')
            self.assertEqual(env['TEAMCENTER_PASSWORD'], '')
            self.assertEqual(env['INTEGRATION_CREDENTIAL_ENCRYPTION_KEY'], '')
            self.assertEqual({key: env[key] for key in targets}, dict.fromkeys(targets, ''))
        self.assertEqual({key: job[key] for key in targets}, targets)


@unittest.skipUnless(importlib.util.find_spec('django') and importlib.util.find_spec('cryptography'),
                     'requires the installed AW Center application dependencies')
class ProfileFirstStartIntegrationTests(unittest.TestCase):
    def test_prod_reset_preserves_local_and_private_files_and_restarts_on_new_schema(self):
        from scripts.manager.profile_resources import ProfileProject
        source = Path(__file__).resolve().parents[3]
        project = ProfileProject(source, source / 'backend/manage.py', source / 'frontend/package.json',
                                 source / 'requirements.txt', Path(sys.prefix))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            home = root / 'manager'
            values = dict(profile='prod', host='127.0.0.1', source_root=str(source), data_dir=str(root / 'prod'))
            admin = Mock(return_value=('A12345', 'Fixture-qG!13479'))
            with patch.object(runner.profiles, 'installation_home', return_value=home), \
                    patch('scripts.manager.profile_resources.selected_project', return_value=project), \
                    patch.object(runner.runtime, 'require_port'), patch.object(runner, '_prepare_tls'), \
                    patch.object(runner, '_gates'), patch.object(runner, '_serve') as serve:
                runner.execute('run', values, Mock(), admin)
                db, media, _ = runner.storage_paths(values)
                media.mkdir(exist_ok=True)
                (media / 'keep').write_text('keep')
                other = root / 'local'
                other.mkdir()
                local = other / 'db.sqlite3'
                local.write_bytes(b'local')
                runner.claim_storage(project, 'dev', local, other / 'private_media')
                with closing(sqlite3.connect(db)) as conn:
                    conn.execute("INSERT INTO django_migrations (app,name,applied) VALUES ('old','legacy',CURRENT_TIMESTAMP)")
                    conn.commit()
                before = db.read_bytes()
                confirm = Mock(side_effect=[True, ('B12345', 'Fixture-qG!13479')])
                runner.execute('reset', dict(values, reset_target=str(db)), Mock(), confirm)
                serve.assert_called_once()
                backup = Path(confirm.call_args_list[0].kwargs['reset']['backup'])
                self.assertEqual(backup.read_bytes(), before)
                self.assertEqual(local.read_bytes(), b'local')
                self.assertEqual((media / 'keep').read_text(), 'keep')
                with closing(sqlite3.connect(db)) as conn:
                    self.assertEqual(conn.execute('SELECT username FROM auth_user').fetchall(), [('B12345',)])
                runner.execute('run', dict(values, migrate_on_start=True), Mock(), admin)
                admin.assert_called_once()
                self.assertEqual(serve.call_count, 2)

    def test_local_first_start_uses_project_python_and_ignores_inactive_service_credentials(self):
        from scripts.manager.profile_resources import ProfileProject

        source = Path(__file__).resolve().parents[3]
        project = ProfileProject(source, source / 'backend/manage.py', source / 'frontend/package.json',
                                 source / 'requirements.txt', Path(sys.prefix))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            database = root / 'Yerel kurulum + #1' / 'db.sqlite3'
            env = root / 'local.env'
            env.write_text(f'DATABASE_URL={runner._sqlite_url(database)}\n', encoding='utf-8')
            values = dict(profile='dev', source_root=str(source), env_file=str(env))
            (root / 'sqlite3.py').write_text('raise ImportError("foreign sqlite3")', encoding='utf-8')
            inherited = {'PYTHONPATH': str(root), 'LOG_LEVEL': 'debug',
                         'TEAMCENTER_USERNAME': 'not-base64!', 'DOORS_PASSWORD': 'not-base64!'}
            ask = Mock(return_value=('A98765', 'Fixture-qG!13479'))
            with patch.dict(os.environ, inherited), \
                 patch.object(runner.profiles, 'installation_home', return_value=root / 'installation'), \
                 patch('scripts.manager.profile_resources.selected_project', return_value=project), \
                 patch.object(runner.runtime, 'require_port'), patch.object(runner, '_serve') as serve:
                runner.execute('run', values, Mock(), ask)
                runner._django(project, serve.call_args.args[3], ['migrate', '--check'])
                runner.execute('run', values, Mock(), ask)
            ask.assert_called_once()
            with closing(sqlite3.connect(database)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM auth_user WHERE is_superuser=1').fetchone()[0], 1)

    def test_run_repair_restart_then_replace_deleted_database(self):
        for profile_name in ('dev', 'prod'):
            with self.subTest(profile=profile_name):
                self._check_database_lifecycle(profile_name)

    def test_live_error_restores_database_after_real_commit(self):
        self._check_database_lifecycle('prod', rollback=True)

    def _check_database_lifecycle(self, profile_name, *, rollback=False):
        from scripts.manager.profile_resources import ProfileProject
        from scripts.launcher.installation_backup import has_unresolved_migration

        source = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            # Keep this database test independent of Node and the checkout's build output.
            project = ProfileProject(source, source / 'backend/manage.py', root / 'frontend/package.json',
                                     source / 'requirements.txt', Path(sys.prefix))
            (project.frontend / 'dist').mkdir(parents=True)
            (project.frontend / 'dist/index.html').touch()
            (root / 'staticfiles/assets').mkdir(parents=True)
            home = root / 'installation'
            db = root / 'data.sqlite3'
            db.touch()
            secure_path(db)
            media = runner.private_directory(root / 'media')
            env = root / 'selected.env'
            env.write_text(f'DATABASE_URL={runner._sqlite_url(db)}\nPRIVATE_MEDIA_ROOT="{media.as_posix()}"\n'
                           'SECRET_KEY=disposable-migration-test-secret-with-more-than-fifty-characters\n')
            values = dict(profile=profile_name, host='127.0.0.1', env_file=str(env),
                          source_root=str(source), migrate_on_start=True)
            profile = dict(name=profile_name, installation_home=str(home), source_root=str(source))
            notify = Mock()
            ask = Mock(return_value=('A98765', 'Fixture-qG!13479'))
            approve = Mock(return_value=True)
            django = runner._django
            with patch.object(runner.profiles, 'installation_home', return_value=home), \
                 patch('scripts.manager.profile_resources.selected_project', return_value=project), \
                 patch.object(runner.runtime, 'require_port'), patch.object(runner, '_serve') as serve:
                connection = runner.effective_connection(values)
                if profile_name == 'prod':
                    runner._create_tls(project, connection)
                settings, _, stored = runner._settings(project, values, connection, runner._selected(values))
                runner._identity(project, home, db, settings, stored)
                django(project, settings, ['migrate', 'users', '0001', '--noinput'])

                def interrupted(project, settings, args, **kwargs):
                    if args == ['migrate', '--noinput']:
                        django(project, settings, ['migrate', 'users', '0002', '--noinput'])
                        if rollback:
                            raise LauncherError('Migration command failed after commit')
                        raise runner.process.OperationCancelled('Interrupted after one committed migration')
                    return django(project, settings, args, **kwargs)

                if rollback:
                    with patch.object(runner, '_django', side_effect=interrupted), \
                         self.assertRaisesRegex(LauncherError, 'Migration command failed.*geri yüklendi'):
                        runner.execute('run', values, notify, approve)
                    approve.assert_called_once()
                    serve.assert_not_called()
                    self.assertFalse(has_unresolved_migration(profile, db))
                    directory = Path(approve.call_args.kwargs['migration']['backup'])
                    query = "SELECT name FROM django_migrations WHERE app='users' ORDER BY name"
                    with closing(sqlite3.connect(db)) as live, \
                         closing(sqlite3.connect(directory / 'database.sqlite3')) as backup, \
                         closing(sqlite3.connect(directory / 'failed-state' / db.name)) as failed:
                        self.assertEqual(live.execute(query).fetchall(), backup.execute(query).fetchall())
                        self.assertEqual(len(live.execute(query).fetchall()), 1)
                        self.assertEqual(len(failed.execute(query).fetchall()), 2)
                    runner.execute('run', values, notify, approve)
                    self.assertEqual(approve.call_count, 2)
                    serve.assert_called_once()
                    return

                with patch.object(runner, '_django', side_effect=interrupted), self.assertRaises(runner.process.OperationCancelled):
                    runner.execute('run', values, notify, approve)
                approve.assert_called_once()
                self.assertEqual(approve.call_args.kwargs['migration']['profile'], profile_name)
                values['migrate_on_start'] = False
                with self.assertRaisesRegex(LauncherError, 'denetle ve onar'):
                    runner.execute('run', values, notify, ask)
                serve.assert_not_called()
                runner.execute('repair', values, notify, approve)
                self.assertEqual(approve.call_count, 2)
                self.assertLess(approve.call_args.kwargs['migration']['count'],
                                approve.call_args_list[0].kwargs['migration']['count'])
                runner.execute('run', values, notify, ask)
                serve.assert_called_once()
                receipts = list((home / 'backups' / profile_name).glob('*/receipt.json'))
                self.assertEqual(len(receipts), 2)
                for receipt in receipts:
                    self.assertEqual(json.loads(receipt.read_text())['status'], 'verified')
                # Delete the disposable database with a previous attempt still fenced.
                record = json.loads(receipts[0].read_text())
                record['status'] = 'failed'
                receipts[0].write_text(json.dumps(record))
                db.unlink()
                with self.assertRaisesRegex(LauncherError, 'Çalıştır'):
                    runner.execute('repair', values, notify, ask)
                with self.assertRaises(runner.process.OperationCancelled):
                    runner.execute('run', values, notify, Mock(return_value=None))
                self.assertFalse(db.exists())
                runner.execute('run', values, notify, ask)
                self.assertFalse(has_unresolved_migration(profile, db))
                runner.execute('run', dict(values, migrate_on_start=True), notify, ask)
                runner.execute('repair', values, notify, ask)
                self.assertEqual(json.loads(receipts[0].read_text())['status'], 'failed')
                with closing(sqlite3.connect(db)) as connection:
                    self.assertEqual(connection.execute('SELECT username FROM auth_user WHERE is_superuser=1').fetchall(),
                                     [('A98765',)])
                ask.assert_called_once()

    def test_failed_or_declined_rehearsal_leaves_database_and_private_files_intact(self):
        from scripts.manager.profile_resources import ProfileProject

        source = Path(__file__).resolve().parents[3]
        project = ProfileProject(source, source / 'backend/manage.py', source / 'frontend/package.json',
                                 source / 'requirements.txt', Path(sys.prefix))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            home = root / 'installation'
            database = root / 'db.sqlite3'
            database.touch()
            secure_path(database)
            media = runner.private_directory(root / 'private_media')
            artifact = media / 'test.docx'
            artifact.write_bytes(b'original')
            secure_path(artifact)
            env = root / 'selected.env'
            env.write_text('SECRET_KEY=fixture\n')
            values = dict(profile='dev', source_root=str(source), data_dir=str(root),
                          env_file=str(env), migrate_on_start=True)
            with patch.object(runner.profiles, 'installation_home', return_value=home), \
                 patch('scripts.manager.profile_resources.selected_project', return_value=project), \
                 patch.object(runner.runtime, 'require_port'), patch.object(runner, '_serve') as serve:
                settings, *_ = runner._settings(project, values, runner.effective_connection(values), runner._selected(values))
                runner._django(project, settings, ['migrate', 'users', '0001', '--noinput'])
                before = database.read_bytes()
                ask = Mock(return_value=False)
                execute = runner.process.controlled_run
                trials = []

                def simulate_failure(args, **kwargs):
                    if args[-2:] == ['migrate', '--noinput']:
                        env = kwargs['env']
                        self.assertNotEqual(env['DATABASE_URL'], settings['DATABASE_URL'])
                        copy = Path(env['PRIVATE_MEDIA_ROOT']) / artifact.name
                        self.assertTrue(copy.is_relative_to(home / 'recovery/dev'))
                        self.assertEqual(copy.read_bytes(), b'original')
                        copy.write_bytes(b'changed on clone')
                        trials.append(copy)
                        return subprocess.CompletedProcess(args, 1, '', 'private-test-error')
                    return execute(args, **kwargs)

                with patch.object(runner.process, 'controlled_run', side_effect=simulate_failure):
                    with self.assertRaisesRegex(LauncherError, 'Kopyada migration başarısız') as failure:
                        runner.execute('run', values, Mock(), ask)
                self.assertNotIn('private-test-error', str(failure.exception))
                self.assertEqual(len(trials), 1)
                self.assertFalse(trials[0].exists())
                ask.assert_not_called()
                self.assertEqual(database.read_bytes(), before)
                self.assertEqual(artifact.read_bytes(), b'original')
                with self.assertRaises(runner.process.OperationCancelled):
                    runner.execute('run', values, Mock(), ask)
                ask.assert_called_once()
                prompt = ask.call_args.kwargs['migration']
                self.assertEqual(prompt['database'], str(database))
                backup = Path(prompt['backup'])
                self.assertEqual(json.loads((backup / 'receipt.json').read_text())['status'], 'snapshot_verified')
                self.assertEqual((backup / 'private_media' / artifact.name).read_bytes(), b'original')
                self.assertEqual(database.read_bytes(), before)
                self.assertEqual(artifact.read_bytes(), b'original')
                serve.assert_not_called()

    def test_run_upgrades_existing_sqlite_and_preserves_the_verified_backup(self):
        from scripts.manager.profile_resources import ProfileProject

        source = Path(__file__).resolve().parents[3]
        project = ProfileProject(source, source / 'backend/manage.py', source / 'frontend/package.json',
                                 source / 'requirements.txt', Path(sys.prefix))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            home = root / 'installation'
            database = root / 'existing data.sqlite3'
            database.touch()
            secure_path(database)
            media = runner.private_directory(root / 'private files')
            artifact = media / 'template.docx'
            artifact.write_bytes(b'fixture')
            secure_path(artifact)
            env = root / 'selected.env'
            env.write_text(f'DATABASE_URL={runner._sqlite_url(database)}\n'
                           f'PRIVATE_MEDIA_ROOT="{media.as_posix()}"\nSECRET_KEY=fixture\n')
            values = {'profile': 'dev', 'source_root': str(source), 'env_file': str(env),
                      'migrate_on_start': True}

            with patch.object(runner.profiles, 'installation_home', return_value=home), \
                 patch('scripts.manager.profile_resources.selected_project', return_value=project), \
                 patch.object(runner.runtime, 'require_port'), patch.object(runner, '_serve') as serve:
                settings, *_ = runner._settings(project, values, runner.effective_connection(values), runner._selected(values))
                runner._django(project, settings, ['migrate', 'users', '0001', '--noinput'])
                runner._django(project, settings, ['migrate', 'orgs', '0001', '--noinput'])
                with closing(sqlite3.connect(database)) as db, db:
                    db.execute('INSERT INTO orgs_project (id, name, slug, enabled, label, "order", artwork, version) '
                               "VALUES (112, 'Example', 'example', 1, '', 0, '', 1)")
                    db.execute("INSERT INTO orgs_panel (id, name, name_key, project_id, discipline, ata) "
                               "VALUES (22, 'Panel', 'panel', 112, '', '')")
                if os.name == 'nt':
                    for path in (database, media, artifact):
                        subprocess.run(['icacls', str(path), '/grant', '*S-1-1-0:R'], check=True, capture_output=True)
                    original_permissions = subprocess.check_output(['icacls', str(database)])
                approve = Mock(return_value=True)
                runner.execute('run', values, Mock(), approve)
                approve.assert_called_once()
                prompt = approve.call_args.kwargs['migration']
                self.assertEqual(prompt['database'], str(database))

                # Simulate interruption after Django applied the plan but before
                # the verified receipt was published. Maintenance must not serve.
                receipt_path, = (home / 'backups' / 'dev').glob('*/receipt.json')
                receipt = json.loads(receipt_path.read_text())
                self.assertEqual(prompt['backup'], str(receipt_path.parent))
                self.assertEqual(prompt['count'], len(receipt['plan']['pending']))
                receipt['status'] = 'failed'
                receipt_path.write_text(json.dumps(receipt))
                ask = Mock()
                runner.execute('repair', values, Mock(), ask)
                if os.name == 'nt':
                    self.assertEqual(subprocess.check_output(['icacls', str(database)]), original_permissions)
                # A historical column really missing from a copy is different from a pending AddField.
                damaged = root / 'damaged.sqlite3'
                with closing(sqlite3.connect(database)) as db, closing(sqlite3.connect(damaged)) as copy:
                    db.backup(copy)
                    copy.execute('ALTER TABLE orgs_project RENAME COLUMN artwork TO changed_name')
                secure_path(damaged)
                altered = dict(settings, DATABASE_URL=runner._sqlite_url(damaged))
                profile = dict(name='dev', installation_home=str(home), source_root=str(source))
                with self.assertRaisesRegex(LauncherError, 'orgs_project.artwork sütunu eksik') as failure:
                    runner._migrate_existing_database(project, profile, damaged, altered, Mock(), ask, repair=True)
                self.assertNotIn('denetle ve onar', str(failure.exception))

            ask.assert_not_called()
            serve.assert_called_once()
            directory, = (home / 'backups' / 'dev').iterdir()
            self.assertEqual(json.loads((directory / 'receipt.json').read_text())['status'], 'verified')
            self.assertEqual((directory / 'private_media' / artifact.name).read_bytes(), b'fixture')
            query = "SELECT count(*) FROM django_migrations WHERE app = 'users' AND name = '0002_account_setup_20261228'"
            with closing(sqlite3.connect(database)) as updated, closing(sqlite3.connect(directory / 'database.sqlite3')) as backup:
                self.assertEqual(updated.execute(query).fetchone()[0], 1)
                self.assertEqual(backup.execute(query).fetchone()[0], 0)
                linked = ('SELECT p.id, p.name, p.slug, a.id, a.name FROM orgs_project p '
                          'JOIN orgs_panel a ON a.project_id = p.id WHERE p.id = 112')
                for db in (updated, backup):
                    self.assertEqual(db.execute(linked).fetchall(), [(112, 'Example', 'example', 22, 'Panel')])
                    self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
                self.assertEqual(updated.execute('SELECT version FROM orgs_project WHERE id=112').fetchone(), (1,))
                self.assertEqual(backup.execute('SELECT version FROM orgs_project WHERE id=112').fetchone(), (1,))
                guard = "SELECT name FROM sqlite_master WHERE type='trigger' AND name='users_email_identity_insert'"
                self.assertIsNotNone(updated.execute(guard).fetchone())
                self.assertIsNone(backup.execute(guard).fetchone())
                targets = "SELECT name FROM sqlite_master WHERE type='table' AND name='compliance_certificationtargetrevision'"
                self.assertIsNotNone(updated.execute(targets).fetchone())
                self.assertIsNone(backup.execute(targets).fetchone())

    def test_actual_migrations_initial_admin_ipc_reopen_and_tls_pair(self):
        from scripts.manager.profile_resources import ProfileProject

        source = Path(__file__).resolve().parents[3]
        project = ProfileProject(source, source / 'backend/manage.py', source / 'frontend/package.json',
                                 source / 'requirements.txt', Path(sys.prefix))
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve() / 'private'
            db = Path(temp).resolve() / 'user data.sqlite3'
            with patch.object(runner.profiles, 'installation_home', return_value=home):
                values = {'profile': 'prod', 'host': '127.0.0.1', 'source_root': str(source)}
                connection = runner.effective_connection(values)
                settings, database, stored = runner._settings(project, values, connection,
                                               {'DATABASE_URL': 'sqlite:///' + db.as_posix()})
                runner._identity(project, home, database, settings, stored)
                admin = Mock(return_value=('A98765', 'Fixture-qG!13479'))
                runner._first_database(project, database, settings, admin, Mock())
                runner._first_database(project, database, settings, admin, Mock())
                admin.assert_called_once()
                with closing(sqlite3.connect(database)) as db_connection:
                    self.assertEqual(db_connection.execute('SELECT username FROM auth_user WHERE is_superuser=1').fetchall(),
                                     [('A98765',)])
                paths = runner._create_tls(project, connection)
                cert = paths['tls_cert_file']
                ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, paths['tls_key_file'])
                self.assertIn(('IP Address', '127.0.0.1'), ssl._ssl._test_decode_cert(cert)['subjectAltName'])
                key = Path(paths['tls_key_file'])
                old_cert, old_key = Path(cert).read_bytes(), key.read_bytes()
                self.assertEqual(runner._create_tls(project, connection), paths)
                self.assertNotEqual(Path(cert).read_bytes(), old_cert)
                self.assertNotEqual(key.read_bytes(), old_key)
                ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key)
                self.assertIn(('IP Address', '127.0.0.1'), ssl._ssl._test_decode_cert(cert)['subjectAltName'])
