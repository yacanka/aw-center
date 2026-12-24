"""Migration diagnostics use disposable files and never expose raw failures."""
import errno
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts.launcher import process
from scripts.launcher.migration_diagnostics import MigrationCommandError, migration_error_code
from scripts.launcher.model import LauncherError
from scripts.manager import database_repair as repair


class MigrationDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.snapshot = repair.private_directory(self.root / 'snapshot')
        self.database = self.snapshot / 'database.sqlite3'
        self.database.write_bytes(b'private-fixture')
        repair.secure_path(self.database)
        self.project = SimpleNamespace(python='python', backend=self.root, manage_py='manage.py')
        self.work = repair.private_directory(self.root / 'work')

    def rehearse(self):
        repair.rehearse_migrations(self.project, self.work, self.snapshot, {}, Mock())

    def test_rehearsal_copy_error_precedes_django_and_keeps_backup(self):
        error = OSError(errno.ENOSPC, 'private-fixture')
        with patch.object(repair, '_copy_media', side_effect=error), patch.object(process, 'controlled_run') as run, \
             self.assertRaisesRegex(MigrationCommandError, 'Prova.*[Dd]isk') as failure:
            self.rehearse()
        self.assertNotIn('private-fixture', str(failure.exception))
        self.assertEqual(migration_error_code(failure.exception), 'full')
        run.assert_not_called()
        self.assertEqual(self.database.read_bytes(), b'private-fixture')
        self.assertEqual(list(self.work.iterdir()), [])

    def test_private_copy_failure_hides_unreviewed_error_and_skips_django(self):
        with patch.object(repair, '_copy_media', side_effect=[None, LauncherError('private-fixture')]), \
             patch.object(process, 'controlled_run') as run, \
             self.assertRaisesRegex(MigrationCommandError, 'Prova.*özel dosyalar') as failure:
            self.rehearse()
        self.assertNotIn('private-fixture', str(failure.exception))
        run.assert_not_called()
        self.assertEqual(list(self.work.iterdir()), [])

    def test_child_failure_identifies_command_and_redacts_output(self):
        success = subprocess.CompletedProcess([], 0, '', '')
        cases = (
            ([PermissionError(errno.EACCES, 'private-fixture')], 'migrate --noinput.*erişim', 'access'),
            ([success, subprocess.TimeoutExpired('private-fixture', 1800)], 'migrate --check.*süre', 'timeout'),
            ([success, subprocess.CompletedProcess([], 1, '', 'private-fixture')], 'migrate --check.*Çıkış kodu', 'django'),
        )
        for results, message, code in cases:
            with self.subTest(message=message), patch.object(process, 'controlled_run', side_effect=results):
                with self.assertRaisesRegex(MigrationCommandError, message) as failure:
                    self.rehearse()
                self.assertNotIn('private-fixture', str(failure.exception))
                self.assertEqual(migration_error_code(failure.exception), code)
                self.assertEqual(list(self.work.iterdir()), [])

    def test_corrupt_copy_is_reported_after_both_django_commands(self):
        with patch.object(process, 'controlled_run', return_value=subprocess.CompletedProcess([], 0)) as run, \
             self.assertRaisesRegex(MigrationCommandError, 'Kopya doğrulanamadı.*SQLite.*bozuk') as failure:
            self.rehearse()
        self.assertEqual(run.call_count, 2)
        self.assertEqual(migration_error_code(failure.exception), 'corrupt')
        self.assertNotIn('private-fixture', str(failure.exception))
        self.assertEqual(list(self.work.iterdir()), [])

    def test_cancellation_is_not_reported_as_rehearsal_failure(self):
        with patch.object(process, 'controlled_run', side_effect=process.OperationCancelled), \
             self.assertRaises(process.OperationCancelled):
            self.rehearse()
        self.assertEqual(list(self.work.iterdir()), [])

    def test_unreadable_restore_metadata_stops_before_database_write(self):
        live = self.root / 'live.sqlite3'
        live.write_bytes(b'unchanged')
        repair.secure_path(live)
        receipt = {'status': 'failed', 'initialized': False, 'backup_directory': str(self.snapshot),
                   'database_identity': repair._identity(live)}
        for filename, message in [('receipt.json', 'işlem kaydı'), ('manifest.json', 'yedek içeriği')]:
            with self.subTest(filename=filename):
                receipt_path = self.snapshot / 'receipt.json'
                receipt_path.write_text(json.dumps(receipt))
                repair.secure_path(receipt_path)
                path = self.snapshot / filename
                path.write_text('private-fixture')
                repair.secure_path(path)
                with patch.object(repair, '_restore_locked') as restore, \
                     self.assertRaisesRegex(MigrationCommandError, message) as failure:
                    repair.restore_failed_migration(live, self.root / 'media', self.snapshot, receipt)
                self.assertNotIn('private-fixture', str(failure.exception))
                restore.assert_not_called()
                self.assertEqual(live.read_bytes(), b'unchanged')
