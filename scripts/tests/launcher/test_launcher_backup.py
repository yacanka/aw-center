"""Real disposable SQLite tests for Manager migration snapshots."""
from contextlib import closing
import errno
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from scripts.tests.launcher_test_support import directory_link, set_user_owned_inherited_acl
from scripts.launcher.model import LauncherError
from scripts.launcher.installation_permissions import secure_path
from scripts.launcher.installation_probe import inspect_sqlite


class MigrationDecisionTests(unittest.TestCase):
    def test_migration_action_table(self):
        from scripts.launcher.installation_backup import _migration_action

        # Only a validated interrupted upgrade can authorize a maintenance write.
        cases = (
            # schema, safe, maintenance, resume, fresh, action
            ('ready', True, False, False, False, 'verify'),
            ('ready', True, True, False, False, 'verify'),
            ('ready', False, False, False, False, None),
            ('pending', True, False, False, False, 'upgrade'),
            ('pending', True, True, False, False, 'report'),
            ('pending', True, True, True, False, 'repair'),
            ('pending', False, True, True, False, None),
            ('pending', False, False, False, False, None),
            ('missing', False, False, False, True, 'initialize'),
            ('missing', True, False, False, False, None),
            ('missing', True, True, False, True, None),
            ('error', True, False, False, False, None),
        )
        for schema, safe, maintenance, resume, fresh, expected in cases:
            with self.subTest(schema=schema, safe=safe, maintenance=maintenance, resume=resume, fresh=fresh):
                state = {'schema': schema, 'auto_migrate_safe': safe}
                options = dict(maintenance=maintenance, resume=resume, fresh=fresh)
                if expected is None:
                    with self.assertRaises(LauncherError):
                        _migration_action(state, **options)
                else:
                    self.assertEqual(_migration_action(state, **options), expected)


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / 'source'
        self.source.mkdir()
        migration = self.source / 'backend' / 'sample' / 'migrations'
        migration.mkdir(parents=True)
        (migration / '0001_initial.py').write_text('# initial')
        self.home = self.root / 'home'
        self.home.mkdir()
        secure_path(self.home)
        self.db = self.home / 'db.sqlite3'
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute('CREATE TABLE django_migrations (app TEXT, name TEXT)')
            connection.execute("INSERT INTO django_migrations VALUES ('sample', '0001_initial')")
        secure_path(self.db)
        self.media = self.home / 'private_media'
        self.media.mkdir()
        secure_path(self.media)
        (self.media / 'artifact').write_bytes(b'private artifact')
        secure_path(self.media / 'artifact')
        self.env = self.home / 'dev.env'
        self.env.write_text(f'DATABASE_URL=sqlite:///{self.db}\nPRIVATE_MEDIA_ROOT={self.media}\nSECRET_KEY=secret-never-manifest\n')
        secure_path(self.env)
        self.profile = {'name': 'dev', 'installation_home': str(self.home), 'env_file': str(self.env), 'source_root': str(self.source)}
        self.project = SimpleNamespace(root=self.source)
        self.required = {('sample', '0001_initial'), ('sample', '0002_next')}

    def run_migration(self, migrate=None, **kwargs):
        from scripts.launcher.installation_backup import run_backed_up_migrations
        def apply():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")
        return run_backed_up_migrations(self.project, self.profile,
            lambda: inspect_sqlite(self.db, self.required), migrate or apply,
            lambda: None, **kwargs)

    def test_regular_upgrade_rehearses_verified_snapshot_before_confirmation(self):
        events = []

        def rehearse(directory, inventory, check):
            self.assertEqual(json.loads((directory / 'receipt.json').read_text())['status'], 'snapshot_verified')
            self.assertTrue((directory / 'database.sqlite3').is_file())
            self.assertIn('artifact', inventory)
            events.append('rehearse')

        self.run_migration(rehearse_pending=rehearse, before_migrate=lambda: events.append('confirm'))
        self.assertEqual(events, ['rehearse', 'confirm'])

    def test_interrupted_pending_recovery_decision_table(self):
        from unittest.mock import Mock
        from scripts.launcher.installation_backup import run_backed_up_migrations

        with self.assertRaises(LauncherError):
            self.run_migration(Mock(side_effect=RuntimeError('interrupted')))
        original, = (self.home / 'backups/dev').glob('*/receipt.json')
        before = self.db.read_bytes(), original.read_bytes()
        for maintenance, rehearsal, atomic, history_intact in (
            (False, True, True, True),
            (True, False, True, True),
            (True, True, False, True),
            (True, True, True, False),
        ):
            with self.subTest(maintenance=maintenance, rehearsal=rehearsal, atomic=atomic, intact=history_intact):
                state = dict(inspect_sqlite(self.db, self.required), atomic_resume_safe=atomic)
                if not history_intact:
                    state['migration_plan']['applied'] = []
                migrate, rehearse, approve = Mock(), Mock(), Mock()
                with self.assertRaises(LauncherError):
                    run_backed_up_migrations(
                        self.project, self.profile, lambda: state, migrate, Mock(),
                        maintenance_check=Mock() if maintenance else None,
                        rehearse_pending=rehearse if rehearsal else None, before_migrate=approve,
                    )
                for callback in (migrate, rehearse, approve):
                    callback.assert_not_called()
                self.assertEqual((self.db.read_bytes(), original.read_bytes()), before)

    def test_repair_reserves_until_recheck_and_closes_receipts_after_postcheck(self):
        from unittest.mock import Mock
        from scripts.launcher.installation_backup import run_backed_up_migrations

        with self.assertRaises(LauncherError):
            self.run_migration(Mock(side_effect=RuntimeError('interrupted')))
        original, = (self.home / 'backups/dev').glob('*/receipt.json')
        events = []

        def observe(stage):
            with closing(sqlite3.connect(self.db, timeout=0)) as writer:
                try:
                    writer.execute('BEGIN IMMEDIATE')
                except sqlite3.OperationalError as error:
                    self.assertEqual(error.sqlite_errorcode, sqlite3.SQLITE_BUSY)
                    locked = True
                else:
                    writer.rollback()
                    locked = False
            statuses = sorted(json.loads(p.read_text())['status'] for p in original.parent.parent.glob('*/receipt.json'))
            events.append((stage, locked, statuses))

        def inspect():
            observe('inspect')
            return dict(inspect_sqlite(self.db, self.required), atomic_resume_safe=True)

        def migrate():
            observe('migrate')
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")

        result = run_backed_up_migrations(
            self.project, self.profile, inspect, migrate, lambda: observe('postcheck'),
            maintenance_check=lambda: observe('maintenance'), rehearse_pending=lambda *_: observe('rehearse'),
            before_migrate=lambda: observe('approve'),
        )
        self.assertEqual(events, [
            ('maintenance', False, ['failed']),
            ('inspect', False, ['failed']),
            ('rehearse', True, ['failed', 'snapshot_verified']),
            ('approve', True, ['failed', 'snapshot_verified']),
            ('inspect', True, ['failed', 'snapshot_verified']),
            ('migrate', False, ['failed', 'started']),
            ('inspect', False, ['failed', 'started']),
            ('postcheck', False, ['failed', 'started']),
        ])
        closed = json.loads(original.read_text())
        self.assertEqual(closed['completed_by'], Path(result['backup_directory']).name)
        self.assertEqual((closed['status'], result['status']), ('verified', 'verified'))

    def test_confirmation_changes_prevent_migration(self):
        from unittest.mock import Mock

        source = self.source / 'backend/sample/migrations/0001_initial.py'
        for path in (source, self.env, self.media / 'artifact'):
            with self.subTest(path=path.name):
                before = path.read_bytes()
                migrate = Mock()
                try:
                    with self.assertRaises(LauncherError):
                        self.run_migration(migrate, before_migrate=lambda: path.write_bytes(before + b'changed'))
                finally:
                    path.write_bytes(before)
                migrate.assert_not_called()
        receipts = list((self.home / 'backups/dev').glob('*/receipt.json'))
        self.assertEqual([json.loads(p.read_text())['status'] for p in receipts], ['snapshot_failed'] * 3)

    def test_confirmation_tampering_blocks_both_snapshot_and_initialization(self):
        from unittest.mock import Mock

        def corrupt_backup():
            backup, = (self.home / 'backups/dev').glob('*/database.sqlite3')
            backup.write_bytes(b'changed')

        migrate = Mock()
        with self.assertRaises(LauncherError):
            self.run_migration(migrate, before_migrate=corrupt_backup)
        self.db.write_bytes(b'')
        with self.assertRaises(LauncherError):
            self.run_migration(migrate, before_migrate=lambda: self.db.write_bytes(b'changed'))
        migrate.assert_not_called()

    def test_confirmation_plan_change_aborts_before_start(self):
        from unittest.mock import Mock

        migrate = Mock()
        with self.assertRaises(LauncherError):
            self.run_migration(migrate, before_migrate=lambda: self.required.add(('sample', '0003_more')))
        migrate.assert_not_called()
        receipt, = (self.home / 'backups/dev').glob('*/receipt.json')
        self.assertEqual(json.loads(receipt.read_text())['status'], 'snapshot_failed')

    def test_cancellation_after_start_keeps_failed_receipt_until_postcheck(self):
        from unittest.mock import Mock
        from scripts.launcher.installation_backup import run_backed_up_migrations
        from scripts.launcher.process import OperationCancelled

        def migrate():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")

        with self.assertRaises(OperationCancelled):
            run_backed_up_migrations(
                self.project, self.profile, lambda: inspect_sqlite(self.db, self.required),
                migrate, Mock(side_effect=OperationCancelled()),
            )
        path, = (self.home / 'backups/dev').glob('*/receipt.json')
        self.assertEqual(json.loads(path.read_text())['status'], 'failed')
        self.run_migration(lambda: self.fail('migration repeated'))
        self.assertEqual(json.loads(path.read_text())['status'], 'verified')

    def test_verified_backup_precedes_migration(self):
        receipt = self.run_migration()
        self.assertEqual(receipt['status'], 'verified')
        directory = Path(receipt['backup_directory'])
        with closing(sqlite3.connect(directory / 'database.sqlite3')) as connection, connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM django_migrations').fetchone()[0], 1)
        self.assertEqual((directory / 'private_media' / 'artifact').read_bytes(), b'private artifact')
        self.assertNotIn('secret-never-manifest', (directory / 'manifest.json').read_text())

    def test_verified_migrations_keep_two_complete_snapshots(self):
        snapshots = []
        for _ in range(3):
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("DELETE FROM django_migrations WHERE name = '0002_next'")
            snapshots.append(Path(self.run_migration()['backup_directory']))
        self.assertEqual([path.exists() for path in snapshots], [False, True, True])
        for directory in snapshots[1:]:
            self.assertEqual((directory / 'private_media/artifact').read_bytes(), b'private artifact')

    def test_older_manager_backup_requires_explicit_retirement(self):
        from scripts.launcher.installation_backup import prune_verified_backups
        directory = Path(self.run_migration()['backup_directory'])
        receipt_path = directory / 'receipt.json'
        receipt = json.loads(receipt_path.read_text())
        receipt.pop('retention')
        receipt_path.write_text(json.dumps(receipt))
        for _ in range(2):
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("DELETE FROM django_migrations WHERE name = '0002_next'")
            self.run_migration()
        self.assertTrue(directory.is_dir())
        self.assertEqual(prune_verified_backups(directory.parent, lambda: None, include_legacy=True), 1)
        self.assertFalse(directory.exists())

    def test_v2_checks_sizes_and_legacy_manifest_still_verifies(self):
        from scripts.launcher.installation_backup import _verify_backup
        directory = Path(self.run_migration()['backup_directory'])
        manifest = json.loads((directory / 'manifest.json').read_text())
        self.assertEqual(manifest['purpose'], 'pre_migration')
        self.assertEqual(manifest['format_version'], 2)
        self.assertEqual(manifest['media_sizes'], {'artifact': len(b'private artifact')})
        legacy = {key: value for key, value in manifest.items()
                  if key not in {'purpose', 'format_version', 'media_sizes', 'database_size'}}
        _verify_backup(directory, legacy, lambda: None)
        manifest['media_sizes']['artifact'] += 1
        with self.assertRaises(LauncherError):
            _verify_backup(directory, manifest, lambda: None)

    def test_rehearsal_restores_real_django_schema_and_private_download_in_an_isolated_clone(self):
        import subprocess
        import sys
        from scripts.launcher.restore_rehearsal import rehearse_snapshot, rehearsal_environment, latest_success

        self.db.unlink()
        env = rehearsal_environment(self.home)
        env['DATABASE_URL'] = 'sqlite:///' + self.db.as_posix()
        manage_py = Path(__file__).resolve().parents[3] / 'backend' / 'manage.py'
        command = [sys.executable, str(manage_py), 'migrate', 'contenttypes']
        subprocess.run([*command, '0001', '--noinput', '-v0'], env=env, check=True, capture_output=True)
        secure_path(self.db)
        self.required = {('contenttypes', '0001_initial'), ('contenttypes', '0002_remove_content_type_name')}
        receipt = self.run_migration(lambda: subprocess.run(
            [*command, '0002', '--noinput', '-v0'], env=env, check=True, capture_output=True))
        source = Path(receipt['backup_directory'])
        before = (source / 'database.sqlite3').read_bytes()
        report = rehearse_snapshot(self.home, 'dev', source.name, Path(sys.executable))
        self.assertEqual(report['checks'], ['schema', 'login', 'local_job', 'private_download'])
        self.assertGreater(report['elapsed_ms'], 0)
        self.assertEqual(report, latest_success(self.home, 'dev'))
        self.assertEqual(before, (source / 'database.sqlite3').read_bytes())
        self.assertEqual(list((self.home / 'restore-rehearsals/dev').glob('restore-probe-*')), [])
        (source / 'private_media/artifact').write_bytes(b'tampered')
        with self.assertRaises(LauncherError):
            rehearse_snapshot(self.home, 'dev', source.name, Path(sys.executable))
        self.assertEqual(report, latest_success(self.home, 'dev'))
        self.assertEqual((self.media / 'artifact').read_bytes(), b'private artifact')

    def test_resolved_storage_can_be_used_without_a_profile_env_file(self):
        self.profile.pop('env_file')
        receipt = self.run_migration(storage=(self.db, self.media))
        self.assertEqual(receipt['status'], 'verified')
        directory = Path(receipt['backup_directory'])
        self.assertEqual((directory / 'private_media' / 'artifact').read_bytes(), b'private artifact')
        self.assertNotIn('secret-never-manifest', (directory / 'manifest.json').read_text())

    def test_unknown_existing_database_rejected(self):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("INSERT INTO django_migrations VALUES ('legacy', '0001_old')")
        with self.assertRaises(LauncherError):
            self.run_migration()

    def test_unrecognized_nonempty_database_rejected(self):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute('DROP TABLE django_migrations')
        with self.assertRaises(LauncherError):
            self.run_migration()

    def _rollback_run(self, migrate, postcheck=lambda: None):
        from scripts.launcher.installation_backup import run_backed_up_migrations
        from scripts.manager.database_repair import restore_failed_migration
        return run_backed_up_migrations(
            self.project, self.profile, lambda: inspect_sqlite(self.db, self.required),
            migrate, postcheck, storage=(self.db, self.media),
            rehearse_pending=lambda *_: None, before_migrate=lambda: None,
            restore_failed=lambda directory, receipt: restore_failed_migration(
                self.db, self.media, directory, receipt, profile_name=self.profile['name']))

    def _commit_step(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")
            db.execute("CREATE TABLE new_data(id INTEGER)")

    def test_automatic_restore_on_postcheck_failure_preserves_failed_copy_and_allows_retry(self):
        from scripts.launcher.installation_backup import has_unresolved_migration
        from unittest.mock import Mock
        migrate = Mock(side_effect=self._commit_step)
        identity = self.db.stat().st_ino
        with self.assertRaisesRegex(LauncherError, 'geri yüklendi') as failure:
            self._rollback_run(migrate, Mock(side_effect=RuntimeError('private details')))
        self.assertNotIn('private details', str(failure.exception))
        migrate.assert_called_once()
        self.assertEqual(self.db.stat().st_ino, identity)
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')
        self.assertFalse(has_unresolved_migration(self.profile, self.db))
        directory, = (self.home / 'backups/dev').iterdir()
        self.assertEqual(json.loads((directory / 'receipt.json').read_text())['rollback'], 'verified')
        self.assertEqual(inspect_sqlite(directory / 'database.sqlite3', self.required)['schema'], 'pending')
        self.assertEqual(inspect_sqlite(directory / 'failed-state' / self.db.name, self.required)['schema'], 'ready')
        self.assertEqual((self.media / 'artifact').read_bytes(), b'private artifact')
        self.assertEqual(self._rollback_run(self._commit_step)['status'], 'verified')

    def test_automatic_restore_rejects_tampered_backup(self):
        def fail():
            self._commit_step()
            backup, = (self.home / 'backups/dev').glob('*/database.sqlite3')
            backup.write_bytes(b'changed')
            raise RuntimeError()
        self._assert_restore_blocked(fail)

    def test_invalid_committed_relationship_triggers_rollback_before_success(self):
        def broken_step():
            self._commit_step()
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
                db.execute('CREATE TABLE child(parent_id INTEGER REFERENCES parent(id))')
                db.execute('INSERT INTO child VALUES(123)')

        with self.assertRaisesRegex(LauncherError, 'Güncelleme sonrası.*ilişki.*geri yüklendi'):
            self._rollback_run(broken_step)
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='child'").fetchone())

    def test_committed_but_interrupted_upgrade_cannot_bypass_relationship_check(self):
        from scripts.launcher.process import OperationCancelled
        from scripts.launcher.installation_backup import has_unresolved_migration

        def interrupted():
            self._commit_step()
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
                db.execute('CREATE TABLE child(parent_id INTEGER REFERENCES parent(id))')
                db.execute('INSERT INTO child VALUES(123)')
            raise OperationCancelled()

        with self.assertRaises(OperationCancelled):
            self._rollback_run(interrupted)
        with self.assertRaisesRegex(LauncherError, 'ilişki'):
            self._rollback_run(lambda: self.fail('migration repeated'))
        self.assertTrue(has_unresolved_migration(self.profile, self.db))

    def test_unwritable_first_receipt_does_not_block_retry(self):
        from unittest.mock import Mock, patch
        from scripts.launcher.installation_backup import has_unresolved_migration

        migrate = Mock()
        with patch('scripts.launcher.installation_backup._write_json', side_effect=OSError(errno.ENOSPC, 'private')), \
             self.assertRaisesRegex(LauncherError, 'işlem kaydı.*disk'):
            self.run_migration(migrate)
        migrate.assert_not_called()
        self.assertFalse(has_unresolved_migration(self.profile, self.db))
        self.assertEqual(self.run_migration()['status'], 'verified')

    def test_automatic_restore_rejects_changed_private_files(self):
        def fail():
            self._commit_step()
            (self.media / 'artifact').write_bytes(b'new')
            raise RuntimeError()
        self._assert_restore_blocked(fail)
        self.assertEqual((self.media / 'artifact').read_bytes(), b'new')
        with self.assertRaisesRegex(LauncherError, 'Özel dosyalar yedekle eşleşmiyor'):
            self.run_migration(maintenance_check=lambda: None, storage=(self.db, self.media))

    def test_automatic_restore_rejects_another_database_at_the_same_path(self):
        def fail():
            self._commit_step()
            original = self.db.with_suffix('.original')
            self.db.rename(original)
            self.db.write_bytes(original.read_bytes())
            secure_path(self.db)
            raise RuntimeError()

        self._assert_restore_blocked(fail)
        self.assertEqual(self.db.read_bytes(), self.db.with_suffix('.original').read_bytes())

    def test_automatic_restore_rejects_busy_database(self):
        with closing(sqlite3.connect(self.db)) as other:
            def fail():
                self._commit_step()
                other.execute('BEGIN IMMEDIATE')
                raise RuntimeError()
            self._assert_restore_blocked(fail)

    def test_automatic_restore_rejects_concurrent_write_during_verification(self):
        from unittest.mock import patch
        from scripts.manager import database_repair
        verify = database_repair._verify_interrupted_backup

        def change_after_failure(*args):
            manifest = verify(*args)
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute('INSERT INTO new_data VALUES (123)')
            return manifest

        def fail():
            self._commit_step()
            raise RuntimeError()

        with patch.object(database_repair, '_verify_interrupted_backup', side_effect=change_after_failure):
            self._assert_restore_blocked(fail)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT id FROM new_data').fetchall(), [(123,)])

    def _assert_restore_blocked(self, fail):
        from scripts.launcher.installation_backup import has_unresolved_migration
        with self.assertRaisesRegex(LauncherError, 'Geri yükleme doğrulanamadı'):
            self._rollback_run(fail)
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'ready')
        self.assertTrue(has_unresolved_migration(self.profile, self.db))
        with self.assertRaisesRegex(LauncherError, 'geri yükleme doğrulanamadı'):
            self.run_migration()

    def test_failed_migration_never_automatically_repeats(self):
        def fail():
            raise RuntimeError('private vendor detail')
        with self.assertRaises(LauncherError):
            self.run_migration(fail)
        with self.assertRaises(LauncherError):
            self.run_migration()
        receipts = list((self.home / 'backups' / 'dev').glob('*/receipt.json'))
        self.assertEqual(len(receipts), 1)
        self.assertNotIn('private vendor detail', receipts[0].read_text())
        with self.assertRaisesRegex(LauncherError, 'Önceki migration tamamlanmamış'):
            self.run_migration(maintenance_check=lambda: None)
        self.assertEqual(json.loads(receipts[0].read_text())['status'], 'failed')

    def test_maintenance_reports_pending_plan_without_applying_it(self):
        messages = []
        result = self.run_migration(maintenance_check=lambda: None, progress=messages.append)
        self.assertEqual(result['status'], 'pending')
        self.assertIn('sample.0002_next', messages[-1])
        self.assertIn('Bekleyen migration’ları uygula', messages[-1])
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

    def test_maintenance_can_rehearse_and_confirm_a_new_upgrade(self):
        from scripts.launcher.process import OperationCancelled

        events = []

        def rehearse(directory, inventory, check):
            self.assertEqual(inspect_sqlite(directory / 'database.sqlite3', self.required)['schema'], 'pending')
            events.append('rehearsed')

        def decline():
            self.assertEqual(events, ['rehearsed'])
            raise OperationCancelled()

        options = dict(maintenance_check=lambda: None, rehearse_pending=rehearse, upgrade_pending=True)
        with self.assertRaises(OperationCancelled):
            self.run_migration(before_migrate=decline, **options)
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')
        events.clear()
        receipt = self.run_migration(before_migrate=lambda: events.append('confirmed'), **options)
        self.assertEqual(events, ['rehearsed', 'confirmed'])
        self.assertEqual(receipt['status'], 'verified')
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'ready')

    def test_maintenance_handles_legacy_and_untrusted_failure_details_without_replaying_them(self):
        from unittest.mock import Mock
        with self.assertRaises(LauncherError) as failure:
            self.run_migration(rehearse_pending=Mock(side_effect=RuntimeError('private-value')))
        self.assertNotIn('private-value', str(failure.exception))
        path, = (self.home / 'backups/dev').glob('*/receipt.json')
        record = json.loads(path.read_text())
        for key in ('failure_stage', 'failure_code'):
            record.pop(key)
        for diagnostic, reason in (({}, 'Eski kayıtta hata nedeni yok'),
                                   ({'failure_stage': 'private-value', 'failure_code': 'private-value'},
                                    'İlk denemenin hata ayrıntılarını')):
            path.write_text(json.dumps({**record, **diagnostic}))
            messages, migrate, approve = [], Mock(), Mock()
            result = self.run_migration(migrate, maintenance_check=Mock(), before_migrate=approve, progress=messages.append)
            self.assertEqual(result['status'], 'pending')
            self.assertIn(reason, messages[-1])
            self.assertNotIn('private-value', messages[-1])
            self.assertNotIn('Bekleyen migration’ları uygula', messages[-1])
            migrate.assert_not_called()
            approve.assert_not_called()

    def test_repair_without_interrupted_receipt_never_starts_an_atomic_upgrade(self):
        from unittest.mock import Mock
        from scripts.launcher.installation_backup import run_backed_up_migrations

        migrate, rehearse = Mock(), Mock()
        before = self.db.read_bytes()
        result = run_backed_up_migrations(
            self.project, self.profile,
            lambda: dict(inspect_sqlite(self.db, self.required), atomic_resume_safe=True),
            migrate, Mock(), storage=(self.db, self.media),
            maintenance_check=lambda: None, rehearse_pending=rehearse,
        )
        self.assertEqual(result['status'], 'pending')
        self.assertEqual(self.db.read_bytes(), before)
        migrate.assert_not_called()
        rehearse.assert_not_called()

    def test_failed_rehearsal_preserves_interrupted_receipt_and_live_data(self):
        from unittest.mock import Mock
        from scripts.launcher.installation_backup import run_backed_up_migrations

        with self.assertRaises(LauncherError):
            self.run_migration(Mock(side_effect=RuntimeError('interrupted')))
        original, = (self.home / 'backups/dev').glob('*/receipt.json')
        before = self.db.read_bytes(), original.read_bytes()
        migrate = Mock()
        def inspection():
            return dict(inspect_sqlite(self.db, self.required), atomic_resume_safe=True)
        def reject(snapshot, inventory, check):
            self.assertTrue((snapshot / 'database.sqlite3').is_file())
            self.assertIn('artifact', inventory)
            raise LauncherError('Rehearsal failed')
        for _ in range(2):
            with self.assertRaisesRegex(LauncherError, 'Kurtarma tamamlanamadı'):
                run_backed_up_migrations(self.project, self.profile, inspection, migrate, Mock(),
                                         maintenance_check=lambda: None, rehearse_pending=reject)
        self.assertEqual((self.db.read_bytes(), original.read_bytes()), before)
        self.assertEqual(len(list((self.home / 'backups/dev').glob('*/receipt.json'))), 2)
        migrate.assert_not_called()

    def test_cancelled_snapshot_does_not_migrate(self):
        with self.assertRaises(LauncherError):
            self.run_migration(cancelled=lambda: True)
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

    def test_existing_wal_rejected(self):
        Path(str(self.db) + '-wal').touch()
        with self.assertRaises(LauncherError):
            self.run_migration()

    def test_probe_marks_known_pending_and_unknown_schema(self):
        state = inspect_sqlite(self.db, self.required)
        self.assertTrue(state.get('auto_migrate_safe'))
        self.assertEqual(state['migration_plan']['pending'], [['sample', '0002_next']])
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("INSERT INTO django_migrations VALUES ('legacy', 'old')")
        self.assertFalse(inspect_sqlite(self.db, self.required)['auto_migrate_safe'])

    def test_concurrent_writer_blocks_snapshot(self):
        with closing(sqlite3.connect(self.db)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            with self.assertRaisesRegex(LauncherError, 'kilit.*bağlantı') as failure:
                self.run_migration()
        self.assertNotIn('denetle ve onar', str(failure.exception))
        self.assertIn('Asıl veritabanına migration uygulanmadı', str(failure.exception))

    def test_copy_failure_reports_stage_and_repair_keeps_actionable_reason(self):
        from unittest.mock import Mock, patch
        before = self.db.read_bytes()
        migrate, messages = Mock(), []
        with patch('scripts.launcher.installation_backup._copy_database',
                   side_effect=OSError(errno.ENOSPC, 'private-value')), self.assertRaises(LauncherError) as failure:
            self.run_migration(migrate)
        message = str(failure.exception)
        self.assertIn('SQLite yedeği', message)
        self.assertIn('disk', message)
        self.assertIn('alan', message)
        self.assertNotIn('denetle ve onar', message)
        self.assertNotIn('private-value', message)
        receipt, = (self.home / 'backups/dev').glob('*/receipt.json')
        self.assertNotIn('private-value', receipt.read_text())
        self.assertEqual(json.loads(receipt.read_text())['status'], 'snapshot_failed')
        result = self.run_migration(migrate, maintenance_check=Mock(), progress=messages.append)
        self.assertEqual(result['status'], 'pending')
        self.assertIn('SQLite yedeği', messages[-1])
        self.assertIn('disk', messages[-1])
        self.assertNotIn('seçeneğiyle profili çalıştırın', messages[-1])
        self.assertEqual(self.db.read_bytes(), before)
        migrate.assert_not_called()
        self.assertEqual(self.run_migration()['status'], 'verified')

    def test_inaccessible_private_subtree_stops_upgrade_and_maintenance(self):
        from unittest.mock import Mock, patch
        original = os.scandir
        hidden = self.media / 'confidential-name'
        hidden.mkdir()
        secure_path(hidden)

        def scan(path):
            if path == hidden or str(path) == str(hidden):
                raise PermissionError(errno.EACCES, 'private-value', str(hidden))
            return original(path)

        migrate = Mock()
        for maintenance in (None, Mock()):
            with self.subTest(maintenance=bool(maintenance)), patch('os.scandir', side_effect=scan), \
                 self.assertRaisesRegex(LauncherError, 'Özel dosya.*erişim') as failure:
                self.run_migration(migrate, maintenance_check=maintenance)
            self.assertNotIn('confidential-name', str(failure.exception))
            self.assertNotIn('private-value', str(failure.exception))
            self.assertNotIn('denetle ve onar', str(failure.exception))
        migrate.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_local_windows_uses_existing_access_for_repair_upgrade_and_restore(self):
        import subprocess
        from unittest.mock import Mock
        from scripts.launcher.installation_permissions import require_private

        paths = (self.db, self.media, self.media / 'artifact')
        for path in paths:
            subprocess.run(['icacls', str(path), '/grant', '*S-1-1-0:R'], check=True, capture_output=True)

        def permissions():
            return [subprocess.check_output(['icacls', str(path)]) for path in paths]

        before = permissions()
        result = self.run_migration(maintenance_check=Mock(), storage=(self.db, self.media))
        self.assertEqual(result['status'], 'pending')
        with self.assertRaisesRegex(LauncherError, 'geri yüklendi'):
            self._rollback_run(self._commit_step, Mock(side_effect=RuntimeError('after commit')))
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')
        self.assertEqual(permissions(), before)
        receipt = self._rollback_run(self._commit_step)
        self.assertEqual(receipt['status'], 'verified')
        self.assertEqual(permissions(), before)
        backup = Path(receipt['backup_directory'])
        require_private(backup / 'database.sqlite3')
        require_private(backup / 'private_media' / 'artifact')
        self.assertEqual((backup / 'private_media' / 'artifact').read_bytes(), paths[-1].read_bytes())

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_trusted_system_grants_on_live_media_survive_repair_and_upgrade(self):
        import subprocess
        from unittest.mock import Mock
        from scripts.launcher.installation_permissions import require_private, PermissionCheckError
        self.profile['name'] = 'prod'
        artifact = self.media / 'artifact'
        for path in (self.media, artifact):
            subprocess.run(['icacls', str(path), '/grant', '*S-1-5-18:F', '*S-1-5-32-544:F'],
                           check=True, capture_output=True)
            with self.assertRaises(PermissionCheckError):
                require_private(path)
        storage = self.db, self.media
        result = self.run_migration(maintenance_check=Mock(), storage=storage)
        self.assertEqual(result['status'], 'pending')
        receipt = self.run_migration(storage=storage)
        copy = Path(receipt['backup_directory']) / 'private_media' / 'artifact'
        require_private(copy)
        self.assertEqual(copy.read_bytes(), artifact.read_bytes())
        for path in (self.media, artifact):
            with self.assertRaises(PermissionCheckError):
                require_private(path)

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_untrusted_additional_media_grant_blocks_upgrade_with_actionable_diagnostic(self):
        import subprocess
        from unittest.mock import Mock
        self.profile['name'] = 'prod'
        artifact = self.media / 'artifact'
        subprocess.run(['icacls', str(artifact), '/grant', '*S-1-1-0:R'], check=True, capture_output=True)
        migrate = Mock()
        for maintenance in (None, Mock()):
            with self.assertRaisesRegex(LauncherError, 'dosya.*başka.*Güvenlik') as failure:
                self.run_migration(migrate, maintenance_check=maintenance, storage=(self.db, self.media))
            self.assertNotIn('denetle ve onar', str(failure.exception))
            self.assertNotIn('artifact', str(failure.exception))
        migrate.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_repair_can_isolate_managed_media_root_but_never_arbitrary_directories(self):
        from unittest.mock import Mock
        from scripts.launcher.installation_permissions import PermissionCheckError, require_private
        self.profile['name'] = 'prod'
        external = self.home / 'other'
        external.mkdir()
        with self.assertRaisesRegex(LauncherError, 'Özel dosya.*izin'):
            self.run_migration(maintenance_check=Mock(), storage=(self.db, external))
        with self.assertRaises(PermissionCheckError):
            require_private(external)
        import subprocess
        subprocess.run(['icacls', str(self.media), '/inheritance:e'], check=True, capture_output=True)
        new_file = self.media / 'application-created'
        new_file.write_bytes(b'keep')
        set_user_owned_inherited_acl(new_file)
        before = self.db.read_bytes()
        with self.assertRaisesRegex(LauncherError, 'Özel dosya.*denetle ve onar'):
            self.run_migration(storage=(self.db, self.media))
        with self.assertRaises(PermissionCheckError):
            require_private(self.media)
        messages = []
        result = self.run_migration(maintenance_check=Mock(), storage=(self.db, self.media), progress=messages.append)
        require_private(self.media)
        self.assertEqual(result['status'], 'pending')
        self.assertEqual(self.db.read_bytes(), before)
        self.assertIn('düzenlendi', ' '.join(messages))
        receipt = self.run_migration(storage=(self.db, self.media))
        self.assertEqual(receipt['status'], 'verified')
        self.assertEqual((Path(receipt['backup_directory']) / 'private_media' / new_file.name).read_bytes(), b'keep')

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_windows_application_created_private_files_upgrade_and_restore(self):
        from unittest.mock import Mock
        folder = self.media / 'jobs'
        folder.mkdir()
        (folder / 'new.data').write_bytes(b'new job')
        with self.assertRaisesRegex(LauncherError, 'geri yüklendi'):
            self._rollback_run(self._commit_step, Mock(side_effect=RuntimeError('after commit')))
        receipt = self._rollback_run(self._commit_step)
        backup = Path(receipt['backup_directory']) / 'private_media/jobs/new.data'
        self.assertEqual(backup.read_bytes(), b'new job')
        self.assertEqual((folder / 'new.data').read_bytes(), b'new job')

    def test_media_changes_abort_before_migration(self):
        from unittest.mock import patch
        from scripts.launcher import installation_backup
        original = installation_backup._copy_media
        def changing_copy(*args):
            original(*args)
            (self.media / 'artifact').write_bytes(b'changed concurrently')
        with patch.object(installation_backup, '_copy_media', side_effect=changing_copy):
            with self.assertRaises(LauncherError):
                self.run_migration()
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

    def test_completed_interrupted_migration_finishes_postcheck_without_repeat(self):
        def applied_then_crashed():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")
            raise RuntimeError('process lost')
        with self.assertRaises(LauncherError):
            self.run_migration(applied_then_crashed)
        receipt = self.run_migration(lambda: self.fail('migration repeated'))
        self.assertEqual(receipt['status'], 'verified')
        stored = json.loads(next((self.home / 'backups' / 'dev').glob('*/receipt.json')).read_text())
        self.assertEqual(stored['status'], 'verified')

    def test_interrupted_snapshot_tamper_blocks_completion(self):
        def applied_then_crashed():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")
            raise RuntimeError('process lost')
        with self.assertRaises(LauncherError):
            self.run_migration(applied_then_crashed)
        backup = next((self.home / 'backups' / 'dev').glob('*/database.sqlite3'))
        backup.write_bytes(b'corrupt')
        with self.assertRaises(LauncherError):
            self.run_migration()

    def test_empty_database_initialization_needs_no_snapshot(self):
        self.db.unlink()
        def initialize():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute('CREATE TABLE django_migrations (app TEXT, name TEXT)')
                connection.executemany('INSERT INTO django_migrations VALUES (?, ?)', sorted(self.required))
        receipt = self.run_migration(initialize)
        self.assertTrue(receipt['initialized'])
        self.assertFalse(list((self.home / 'backups' / 'dev').glob('*/database.sqlite3')))

    def test_interrupted_initialization_never_automatically_repeats(self):
        self.db.unlink()
        def partial_initialize():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute('CREATE TABLE django_migrations (app TEXT, name TEXT)')
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0001_initial')")
            raise RuntimeError('stopped')
        with self.assertRaises(LauncherError):
            self.run_migration(partial_initialize)
        with self.assertRaises(LauncherError):
            self.run_migration()

    def test_snapshot_preserves_empty_private_directories(self):
        (self.media / 'empty').mkdir()
        secure_path(self.media / 'empty')
        receipt = self.run_migration()
        self.assertTrue((Path(receipt['backup_directory']) / 'private_media' / 'empty').is_dir())

    def test_completed_initialization_can_finish_postcheck_after_crash(self):
        self.db.unlink()
        def initialize_then_crash():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute('CREATE TABLE django_migrations (app TEXT, name TEXT)')
                connection.executemany('INSERT INTO django_migrations VALUES (?, ?)', sorted(self.required))
            raise RuntimeError('stopped')
        with self.assertRaises(LauncherError):
            self.run_migration(initialize_then_crash)
        self.assertEqual(self.run_migration(lambda: self.fail('repeated'))['status'], 'verified')

    def test_local_upgrade_rejects_hard_links_to_live_data(self):
        from unittest.mock import Mock
        migrate = Mock()
        for source in (self.media / 'artifact', self.db):
            with self.subTest(source=source.name), tempfile.TemporaryDirectory(dir=self.root) as temp:
                os.link(source, Path(temp) / source.name)
                with self.assertRaisesRegex(LauncherError, 'Bağlantı|hard link'):
                    self.run_migration(migrate, storage=(self.db, self.media))
        migrate.assert_not_called()

    def test_symlinked_artifact_never_copied(self):
        try:
            (self.media / 'link').symlink_to(self.env)
        except OSError as error:
            if getattr(error, 'winerror', None) != 1314:
                raise
            # Unprivileged Windows accounts can create junctions, which exercise
            # the same reparse-point rejection before directory traversal.
            directory_link(self.media / 'link', self.source)
        with self.assertRaises(LauncherError):
            self.run_migration()
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

    def test_changed_migration_source_prevents_interrupted_completion(self):
        def applied_then_crashed():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")
            raise RuntimeError('process lost')
        with self.assertRaises(LauncherError):
            self.run_migration(applied_then_crashed)
        (self.source / 'backend/sample/migrations/0001_initial.py').write_text('# changed')
        with self.assertRaises(LauncherError):
            self.run_migration()

    def test_snapshot_timeout_never_migrates(self):
        with self.assertRaises(LauncherError):
            self.run_migration(timeout=0)
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

    def test_unresolved_receipt_query_is_read_only_and_tracks_failure(self):
        from scripts.launcher.installation_backup import has_unresolved_migration
        self.assertFalse(has_unresolved_migration(self.profile))
        self.assertFalse((self.home / 'backups').exists())
        def fail():
            raise RuntimeError('stopped')
        with self.assertRaises(LauncherError):
            self.run_migration(fail)
        self.assertTrue(has_unresolved_migration(self.profile))

    def test_malformed_receipt_is_safely_rejected(self):
        def fail():
            raise RuntimeError('stopped')
        with self.assertRaises(LauncherError):
            self.run_migration(fail)
        receipt = next((self.home / 'backups/dev').glob('*/receipt.json'))
        receipt.write_text('{}')
        with self.assertRaises(LauncherError):
            self.run_migration()

    def test_real_backend_probe_binds_installed_migration_sources(self):
        import os
        import subprocess
        import sys
        environment = os.environ.copy()
        environment.update(AWCENTER_ENV_FILE=os.devnull, SECRET_KEY='isolated-probe-fixture',
                           DEBUG='True', DATABASE_URL='sqlite:///' + str(self.home / 'absent.sqlite3'),
                           PRIVATE_MEDIA_ROOT=str(self.media), PYTHONDONTWRITEBYTECODE='1')
        completed = subprocess.run([sys.executable, '-m', 'scripts.launcher.installation_probe', 'inspect'],
                                   cwd=Path(__file__).resolve().parents[3], env=environment,
                                   capture_output=True, text=True, check=True)
        state = json.loads(completed.stdout)
        self.assertEqual(len(state['migration_plan'].get('source_sha256', '')), 64)

    def test_confirmation_after_snapshot_can_decline_without_blocking_retry(self):
        from scripts.launcher.installation_backup import has_unresolved_migration
        def decline():
            directory = next((self.home / 'backups/dev').iterdir())
            self.assertTrue((directory / 'manifest.json').is_file())
            self.assertFalse(has_unresolved_migration(self.profile))
            raise InterruptedError('declined')
        with self.assertRaises(InterruptedError):
            self.run_migration(before_migrate=decline)
        self.assertFalse(has_unresolved_migration(self.profile))
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')
        self.assertEqual(self.run_migration()['status'], 'verified')

    def test_ready_database_with_unknown_migrations_is_rejected(self):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.executemany('INSERT INTO django_migrations VALUES (?, ?)',
                                   [('sample', '0002_next'), ('legacy', '0001_old')])
        state = inspect_sqlite(self.db, self.required)
        self.assertEqual(state['schema'], 'ready')
        self.assertFalse(state['auto_migrate_safe'])
        before = self.db.read_bytes()
        for maintenance in (None, lambda: None):
            with self.assertRaisesRegex(LauncherError, 'tanımadığı migration.*sıfırlama yapmayın') as failure:
                self.run_migration(lambda: self.fail('unexpected migration'), maintenance_check=maintenance)
            self.assertNotIn('legacy', str(failure.exception))
            self.assertEqual(self.db.read_bytes(), before)

    def test_media_cannot_enclose_backup_namespace(self):
        self.env.write_text(f'DATABASE_URL=sqlite:///{self.db}\nPRIVATE_MEDIA_ROOT={self.home / "backups"}\n')
        with self.assertRaises(LauncherError):
            self.run_migration()
        self.assertFalse((self.home / 'backups').exists())

    def test_media_cannot_enclose_private_environment(self):
        old_env = self.env
        self.env = self.media / 'private.env'
        self.env.write_bytes(old_env.read_bytes())
        secure_path(self.env)
        self.profile['env_file'] = str(self.env)
        with self.assertRaises(LauncherError):
            self.run_migration()
        self.assertFalse((self.home / 'backups').exists())

    def test_cancellation_exception_during_snapshot_preserves_type(self):
        from scripts.launcher.process import OperationCancelled
        checks = 0
        def cancel_mid_snapshot():
            nonlocal checks
            checks += 1
            if checks > 7:
                raise OperationCancelled('stopped')
            return False
        with self.assertRaises(OperationCancelled):
            self.run_migration(cancelled=cancel_mid_snapshot)
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

    def test_windows_publication_requires_write_through_and_reports_failure(self):
        from unittest.mock import Mock, patch
        from scripts.launcher import installation_backup
        native = Mock()
        native.MoveFileExW.return_value = 1
        with patch('ctypes.WinDLL', return_value=native, create=True):
            installation_backup._windows_publish(self.env, self.home / 'target', replace=True)
        self.assertEqual(native.MoveFileExW.call_args.args[2], 0x9)
        native.MoveFileExW.return_value = 0
        with patch('ctypes.WinDLL', return_value=native, create=True):
            with self.assertRaises(LauncherError):
                installation_backup._windows_publish(self.env, self.home / 'target', replace=False)

    def test_durability_failure_prevents_migration(self):
        from unittest.mock import patch
        from scripts.launcher import installation_backup
        original = installation_backup._flush_snapshot
        def fail_flush(*args):
            original(*args)
            raise LauncherError('directory publication unavailable')
        with patch.object(installation_backup, '_flush_snapshot', side_effect=fail_flush):
            with self.assertRaises(LauncherError):
                self.run_migration(lambda: self.fail('migration ran before durable publication'))
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

    def test_posix_parent_and_nested_media_are_synced_before_migration(self):
        import os
        if os.name == 'nt':
            self.skipTest('POSIX fsync contract')
        from unittest.mock import patch
        from scripts.launcher import installation_backup
        nested = self.media / 'nested'
        nested.mkdir()
        secure_path(nested)
        (nested / 'item').write_bytes(b'nested artifact')
        secure_path(nested / 'item')
        synchronized = []
        original = installation_backup._sync_directory
        def sync(path):
            original(path)
            synchronized.append(Path(path))
        def migrate():
            directory = next((self.home / 'backups/dev').iterdir())
            self.assertIn(directory.parent, synchronized)
            self.assertIn(directory / 'private_media/nested', synchronized)
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.execute("INSERT INTO django_migrations VALUES ('sample', '0002_next')")
        with patch.object(installation_backup, '_sync_directory', side_effect=sync):
            self.run_migration(migrate)

    def test_migration_result_with_unknown_history_never_verified(self):
        def unexpected_history():
            with closing(sqlite3.connect(self.db)) as connection, connection:
                connection.executemany('INSERT INTO django_migrations VALUES (?, ?)',
                                       [('sample', '0002_next'), ('legacy', 'old')])
        with self.assertRaises(LauncherError):
            self.run_migration(unexpected_history)
        receipt = json.loads(next((self.home / 'backups/dev').glob('*/receipt.json')).read_text())
        self.assertEqual(receipt['status'], 'failed')
