"""Real disposable SQLite tests for Manager migration snapshots."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from scripts.launcher_test_support import directory_link
from scripts.launcher.model import LauncherError
from scripts.launcher.installation_permissions import secure_path
from scripts.launcher.installation_probe import inspect_sqlite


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
        manage_py = Path(__file__).resolve().parents[1] / 'backend' / 'manage.py'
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
        result = self.run_migration(maintenance_check=lambda: None)
        self.assertEqual(result['status'], 'pending')
        self.assertEqual(inspect_sqlite(self.db, self.required)['schema'], 'pending')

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
            with self.assertRaises(LauncherError):
                self.run_migration()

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
                                   cwd=Path(__file__).resolve().parents[1], env=environment,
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
        with self.assertRaises(LauncherError):
            self.run_migration(lambda: self.fail('unexpected migration'))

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
