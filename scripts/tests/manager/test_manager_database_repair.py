"""Exercise SQLite recovery with actual transaction files in disposable storage."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

from scripts.launcher.installation_permissions import PermissionCheckError, require_private, secure_path
from scripts.launcher.model import LauncherError
from scripts.manager.database_repair import check_and_recover


class DatabaseRepairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = self.root / 'example.sqlite3'
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('CREATE TABLE example(value TEXT)')
            db.execute("INSERT INTO example VALUES ('original')")
            db.commit()
        secure_path(self.db)

    def repair(self):
        check_and_recover(self.db, self.root / 'recovery', Mock())

    def test_abrupt_exit_replays_committed_wal_and_rolls_back_hot_journal(self):
        for mode in ('wal', 'delete'):
            with self.subTest(mode=mode):
                code = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute('PRAGMA journal_mode=' + sys.argv[2])
if sys.argv[2] == 'wal':
    db.execute("INSERT INTO example VALUES ('committed')")
    db.commit()
else:
    db.execute('PRAGMA cache_size=1')
    db.execute('UPDATE example SET value=zeroblob(200000)')
os._exit(0)
"""
                subprocess.run([sys.executable, '-c', code, str(self.db), mode], check=True)
                suffix = '-wal' if mode == 'wal' else '-journal'
                sidecar = Path(str(self.db) + suffix)
                previous = sidecar.read_bytes()
                self.repair()
                self.assertFalse(sidecar.exists())
                snapshots = (self.root / 'recovery').glob('*/original/' + sidecar.name)
                self.assertTrue(any(path.read_bytes() == previous for path in snapshots))
                with closing(sqlite3.connect(self.db)) as db:
                    self.assertEqual(db.execute('SELECT value FROM example ORDER BY rowid').fetchall(),
                                     [('original',), ('committed',)])

    def test_busy_database_and_broken_foreign_key_are_reported(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('BEGIN EXCLUSIVE')
            with self.assertRaisesRegex(LauncherError, 'kullanımda'):
                self.repair()
            db.rollback()
            db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
            db.execute('CREATE TABLE child(parent_id REFERENCES parent(id))')
            db.execute('INSERT INTO child VALUES(1)')
            db.commit()
        with self.assertRaisesRegex(LauncherError, 'eksik bir kayda'):
            self.repair()

    def test_absent_database_is_not_created(self):
        self.db.unlink()
        with self.assertRaisesRegex(LauncherError, 'bulunamadı'):
            self.repair()
        self.assertFalse(self.db.exists())

    def test_repeated_recovery_of_same_unsupported_journal_keeps_one_original(self):
        journal = Path(str(self.db) + '-journal')
        journal.write_bytes(bytes.fromhex('d9d505f920a163d7'))
        for _ in range(2):
            with self.assertRaisesRegex(LauncherError, 'uzman incelemesi'):
                self.repair()
        self.assertEqual(len(list((self.root / 'recovery').glob('*/original'))), 1)
        self.assertTrue(journal.exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_repair_isolates_inherited_database_acl_and_preserves_records(self):
        private = self.root / 'private'
        private.mkdir()
        secure_path(private)
        self.db = self.db.rename(private / self.db.name)
        subprocess.run(['icacls', str(self.db), '/inheritance:e'], check=True, capture_output=True)
        with self.assertRaises(PermissionCheckError):
            require_private(self.db)
        before = subprocess.check_output(['icacls', str(self.db)])
        check_and_recover(self.db, self.root / 'recovery', Mock(), profile_name='dev')
        self.assertEqual(subprocess.check_output(['icacls', str(self.db)]), before)
        self.repair()
        require_private(self.db)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT value FROM example').fetchall(), [('original',)])
