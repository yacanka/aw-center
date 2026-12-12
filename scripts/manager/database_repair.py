"""Offline SQLite checks and recovery for a locked Manager profile."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import time
import shutil

from scripts.launcher.installation_backup import _copy_media, _digest_json, _hash, _publish
from scripts.launcher.installation_permissions import ensure_maintenance_private, require_private, require_unlinked, secure_path
from scripts.launcher.installation_state import private_directory
from scripts.launcher.model import LauncherError
from scripts.launcher.process import check_cancelled


def _inventory(database, check):
    files = {}
    for suffix in ('', '-journal', '-wal'):
        path = Path(str(database) + suffix)
        require_unlinked(path)
        if path.exists():
            files[path.name] = _hash(path, check)
    return files


def _verify(database, check):
    # mode=rw never creates the main file. SQLite itself owns recovery and locking.
    try:
        with closing(sqlite3.connect(database.as_uri() + '?mode=rw', uri=True, timeout=1)) as db:
            db.set_progress_handler(lambda: (check() or 0), 2000)
            db.execute('PRAGMA locking_mode=EXCLUSIVE')
            db.execute('BEGIN EXCLUSIVE')
            if db.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',):
                raise LauncherError('SQLite bütünlük kontrolü başarısız. Veritabanı ve günlük dosyalarını saklayın.')
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise LauncherError('Veritabanında eksik bir kayda başvuru bulundu. İlişkili kayıtlar incelenmeli.')
            # A cold rollback journal may persist even after a successful read.
            # A real transaction in DELETE mode lets SQLite retire it atomically.
            if Path(str(database) + '-journal').exists() and db.execute('PRAGMA journal_mode').fetchone() == ('delete',):
                version, = db.execute('PRAGMA user_version').fetchone()
                db.execute(f'PRAGMA user_version={int(version)}')
            db.commit()
            if db.execute('PRAGMA journal_mode').fetchone() == ('wal',):
                busy, _, _ = db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
                if busy:
                    raise LauncherError('WAL başka bir işlem tarafından kullanılıyor. Profili ve SQLite araçlarını kapatın.')
    except sqlite3.Error as error:
        check()
        primary_code = getattr(error, 'sqlite_errorcode', 0) & 255
        if primary_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise LauncherError('Veritabanı kullanımda. Profili ve açık SQLite araçlarını kapatıp yeniden deneyin.') from None
        raise LauncherError('SQLite denetimi tamamlanamadı. Dosya bütünlüğünü, erişim izinlerini ve boş disk alanını kontrol edin.') from None


def check_and_recover(database, recovery_root, notify):
    deadline = time.monotonic() + 1800

    def check():
        check_cancelled()
        if time.monotonic() >= deadline:
            raise LauncherError('Veritabanı denetimi zaman aşımına uğradı.')

    require_unlinked(database)
    if not database.is_file() or not database.stat().st_size:
        raise LauncherError('Seçili profilde denetlenecek bir SQLite veritabanı bulunamadı.')
    if database.stat().st_nlink != 1:
        raise LauncherError('Veritabanının birden fazla dosya bağlantısı var.')
    ensure_maintenance_private(database, lambda message: notify('phase', message))
    for suffix in ('-shm', '-wal', '-journal'):
        sidecar = Path(str(database) + suffix)
        require_unlinked(sidecar)
        if sidecar.exists() and (not sidecar.is_file() or sidecar.stat().st_nlink != 1):
            raise LauncherError('SQLite günlük yolu güvenli bir dosya olmalıdır.')
    journal = Path(str(database) + '-journal')
    directory = None
    if journal.exists() or Path(str(database) + '-wal').exists():
        notify('phase', 'SQLite günlükleri bulundu. Kurtarma öncesi kopya doğrulanıyor.')
        files = _inventory(database, check)
        prefix = _digest_json(str(database))[:24] + '-'
        directory = private_directory(recovery_root / (prefix + _digest_json(files)))
        original = directory / 'original'
        require_unlinked(original)
        if original.exists():
            require_private(original)
            if _inventory(original / database.name, check) != files:
                raise LauncherError('Mevcut kurtarma kopyası doğrulanamadı.')
        else:
            with tempfile.TemporaryDirectory(dir=directory) as staging:
                staged = Path(staging) / 'original'
                _copy_media(database.parent, staged, files, check)
                _publish(staged, original)
        notify('phase', 'Kurtarma öncesi dosyalar saklandı. ' + str(original))
        # A multi-database journal can refer to a master journal outside our copy.
        backup_journal = original / journal.name
        if backup_journal.exists() and backup_journal.stat().st_size >= 8:
            with backup_journal.open('rb') as stream:
                stream.seek(-8, 2)
                if stream.read() == bytes.fromhex('d9d505f920a163d7'):
                    raise LauncherError('Birden fazla veritabanını içeren SQLite işlemi uzman incelemesi gerektiriyor.')
        with tempfile.TemporaryDirectory(dir=directory) as trial:
            work = Path(trial) / 'work'
            _copy_media(original, work, files, check)
            _verify(work / database.name, check)
        if _inventory(database, check) != files:
            raise LauncherError('Denetim sırasında veritabanı değişti. Diğer veritabanı bağlantılarını kapatın.')
    check()
    _verify(database, check)
    if journal.exists() or Path(str(database) + '-wal').exists():
        raise LauncherError('SQLite günlüğü hâlâ açık. Diğer bağlantıları kapatıp yeniden denetleyin.')
    if directory:
        marker = directory / 'verified'
        require_unlinked(marker)
        if not marker.exists():
            marker.touch(exist_ok=False)
            secure_path(marker)
        for previous in recovery_root.glob(prefix + '*'):
            if previous == directory:
                continue
            require_unlinked(previous)
            completed = previous / 'verified'
            if not completed.is_file() or {p.name for p in previous.iterdir()} != {'original', 'verified'}:
                continue
            require_private(completed)
            prior = previous / 'original'
            require_private(prior)
            inventory = _inventory(prior / database.name, check)
            if (previous.name == prefix + _digest_json(inventory)
                    and previous.resolve().parent == recovery_root.resolve()
                    and {p.name for p in prior.iterdir()} == set(inventory)):
                shutil.rmtree(previous)
    notify('phase', 'SQLite bütünlüğü ve yabancı anahtar ilişkileri doğrulandı.')
