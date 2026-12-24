"""Offline SQLite checks and recovery for a locked Manager profile."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import shutil

from scripts.launcher.installation_backup import (
    _copy_media, _digest_json, _hash, _identity, _media_inventory, _publish, _read_receipt, _require_database_file,
    _verify_interrupted_backup,
)
from scripts.launcher.installation_permissions import (
    ensure_maintenance_private, require_private, require_unlinked, secure_path, uses_windows_data_permissions,
)
from scripts.launcher.installation_state import private_directory
from scripts.launcher.migration_diagnostics import MigrationCommandError, migration_error_code, migration_error_detail
from scripts.launcher.model import LauncherError
from scripts.launcher.process import OperationCancelled, check_cancelled


def _require_idle_files(database):
    """Never recover journals or change the original while awaiting consent."""
    require_unlinked(database)
    if not database.is_file() or not database.stat().st_size or database.stat().st_nlink != 1:
        raise LauncherError('Sıfırlanacak bağımsız bir SQLite veritabanı bulunamadı.')
    for suffix in ('-wal', '-shm', '-journal'):
        path = Path(str(database) + suffix)
        require_unlinked(path)
        if path.exists():
            raise LauncherError('SQLite günlükleri var. Bağlantıları kapatıp önce “Veritabanını denetle ve onar”ı çalıştırın.')


@contextmanager
def _exclusive_reset(database):
    _require_idle_files(database)
    try:
        with closing(sqlite3.connect(database.as_uri() + '?mode=rw', uri=True, timeout=1)) as db:
            db.execute('BEGIN EXCLUSIVE')
            yield
    except sqlite3.Error as error:
        if (getattr(error, 'sqlite_errorcode', 0) & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise LauncherError('Veritabanı kullanımda. Profili ve SQLite araçlarını kapatın.') from None
        raise LauncherError('Veritabanı sıfırlama için kilitlenemedi.') from None


def _check_reset_file(path):
    """Accept historical AW Center databases without requiring today's migration graph."""
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            db.set_progress_handler(lambda: (check_cancelled() or 0), 2000)
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'django_migrations', 'orgs_project'} <= tables:
                raise LauncherError('Dosyanın AW Center veritabanı olduğu doğrulanamadı.')
            if db.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',):
                raise LauncherError('SQLite bütünlüğü doğrulanamadı. Sıfırlama durduruldu.')
    except sqlite3.Error:
        check_cancelled()
        raise LauncherError('SQLite veritabanı okunamadı. Sıfırlama durduruldu.') from None


@dataclass(frozen=True)
class ResetBackup:
    database: Path
    backup: Path
    identity: dict
    digest: str

    def verify(self):
        _require_idle_files(self.database)
        require_private(self.backup)
        if (_identity(self.database) != self.identity or _hash(self.backup, check_cancelled) != self.digest
                or _hash(self.database, check_cancelled) != self.digest):
            raise LauncherError('Veritabanı veya yedek değişti. Sıfırlama durduruldu.')


def prepare_reset(database, profile, media, notify, ask):
    """Publish a private, verified copy before asking. Even a cancelled reset keeps it."""
    name = profile['name']
    root = Path(profile['installation_home']) / 'reset-backups'
    if database.is_relative_to(root) or root.is_relative_to(media) or media.is_relative_to(root):
        raise LauncherError('Yedek konumu veritabanı ve özel dosya alanından ayrı olmalı.')
    notify('phase', 'Sıfırlama öncesi veritabanı yedekleniyor.')
    with _exclusive_reset(database):
        identity, digest = _identity(database), _hash(database, check_cancelled)
    folder = private_directory(root / name, root=root)
    stamp = datetime.now(timezone(timedelta(hours=3))).strftime('%Y%m%d-%H%M%S')
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        target = folder / (stamp + '-' + Path(tmp).name)
        staged = Path(tmp) / 'copy'
        _copy_media(database.parent, staged, {database.name: digest}, check_cancelled)
        _check_reset_file(staged / database.name)
        _publish(staged, target)
    backup = ResetBackup(database, target / database.name, identity, digest)
    backup.verify()
    notify('phase', f'Yedek doğrulandı. {backup.backup}')
    if ask(reset={'profile': name, 'database': str(database), 'backup': str(backup.backup)}) is not True:
        raise OperationCancelled('Sıfırlama iptal edildi.')
    check_cancelled()
    backup.verify()
    return backup


def publish_reset(stage, backup, profile):
    from scripts.launcher.installation_backup import record_fresh_database
    _require_idle_files(stage)
    _check_reset_file(stage)
    # Windows must close the SQLite handle immediately before the atomic rename.
    with _exclusive_reset(backup.database):
        backup.verify()
        check_cancelled()
        record_fresh_database(profile, backup.database, stage)
    _publish(stage, backup.database, replace=True)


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
                raise MigrationCommandError('SQLite bütünlük kontrolü başarısız. Veritabanı ve günlük dosyalarını saklayın.')
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise MigrationCommandError('Veritabanında eksik bir kayda başvuru bulundu. İlişkili kayıtlar incelenmeli.')
            # A cold rollback journal may persist even after a successful read.
            # A real transaction in DELETE mode lets SQLite retire it atomically.
            if Path(str(database) + '-journal').exists() and db.execute('PRAGMA journal_mode').fetchone() == ('delete',):
                version, = db.execute('PRAGMA user_version').fetchone()
                db.execute(f'PRAGMA user_version={int(version)}')
            db.commit()
            if db.execute('PRAGMA journal_mode').fetchone() == ('wal',):
                busy, _, _ = db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
                if busy:
                    raise MigrationCommandError('WAL başka bir işlem tarafından kullanılıyor. Profili ve SQLite araçlarını kapatın.')
    except sqlite3.Error as error:
        check()
        raise MigrationCommandError(migration_error_detail(error), code=migration_error_code(error)) from None


def rehearse_migrations(project, work, snapshot, inventory, check):
    """Apply Django migrations only to disposable copies of the verified backup."""
    from scripts.launcher import process
    from scripts.launcher.restore_rehearsal import rehearsal_environment
    from .profile_diagnostics import migration_failure
    from .profile_state import sqlite_url

    failure = 'Prova klasörü hazırlanamadı.'
    try:
        with tempfile.TemporaryDirectory(dir=work) as temp:
            clone = Path(temp)
            secure_path(clone)
            env = rehearsal_environment(clone)
            database = clone / 'db' / 'database.sqlite3'
            failure = 'Prova için veritabanı kopyalanamadı.'
            files = {database.name: _hash(snapshot / database.name, check)}
            _copy_media(snapshot, database.parent, files, check)
            env['DATABASE_URL'] = sqlite_url(database)
            failure = 'Prova için özel dosyalar kopyalanamadı.'
            _copy_media(snapshot / 'private_media', clone / 'private_media', inventory, check)
            for option in ('--noinput', '--check'):
                failure = f'Kopyada migration başarısız oldu (migrate {option}).'
                check()
                result = process.controlled_run(
                    [str(project.python), str(project.manage_py), 'migrate', option],
                    cwd=project.backend, env=env, capture_output=True, text=True, encoding='utf-8',
                    errors='replace', timeout=1800)
                if result.returncode:
                    raise MigrationCommandError(migration_failure(result, env), code='django')
            failure = 'Kopya doğrulanamadı.'
            _verify(database, check)
            failure = 'Geçici prova klasörü temizlenemedi.'
    except OperationCancelled:
        raise
    except (OSError, subprocess.SubprocessError, LauncherError, sqlite3.Error) as error:
        raise MigrationCommandError(f'{failure} {migration_error_detail(error)}', code=migration_error_code(error)) from None


def _require_restore_target(database, identity, profile_name):
    _require_database_file(database, profile_name)
    if _identity(database) != identity or database.stat().st_nlink != 1:
        raise MigrationCommandError('Seçili veritabanının dosya kimliği değişti. '
                                    'Profilin ilk denemedeki SQLite dosyasını kullandığını kontrol edin.')
    for suffix in ('-wal', '-shm', '-journal'):
        path = Path(str(database) + suffix)
        require_unlinked(path)
        if path.exists():
            raise MigrationCommandError('SQLite günlükleri mevcut. Önce açık bağlantıları kapatın.')


def _restore_locked(database, media, directory, manifest, failed_digest, check, profile_name):
    backup = directory / 'database.sqlite3'
    with closing(sqlite3.connect(database.as_uri() + '?mode=rw', uri=True, timeout=1)) as live, \
         closing(sqlite3.connect(backup.as_uri() + '?mode=ro', uri=True, timeout=1)) as source:
        # sqlite3_backup needs a destination outside a transaction. EXCLUSIVE
        # locking mode retains the write lock after COMMIT until this handle closes.
        if live.execute('PRAGMA locking_mode=EXCLUSIVE').fetchone() != ('exclusive',):
            raise MigrationCommandError('Veritabanı geri yükleme için kilitlenemedi. Açık SQLite araçlarını kapatın.')
        live.execute('BEGIN EXCLUSIVE')
        live.commit()
        source.execute('BEGIN')
        history = 'SELECT app, name FROM django_migrations ORDER BY app, name'
        expected = source.execute(history).fetchall()
        _require_restore_target(database, manifest['database_identity'], profile_name)
        if _hash(database, check) != failed_digest:
            raise MigrationCommandError('Doğrulama sırasında veritabanı değişti. Diğer bağlantıları kapatın.')
        _copy_media(database.parent, directory / 'failed-state', {database.name: failed_digest}, check)
        if _media_inventory(media, check, live_profile=profile_name) != manifest['media']:
            raise MigrationCommandError('Özel dosyalar değişti. Veritabanı ve özel dosyaları birlikte inceleyin.')
        if _hash(backup, check) != manifest['database_sha256']:
            raise MigrationCommandError('Yedek dosyası değişti. Kopyayı kullanmadan önce yedek bütünlüğünü kontrol edin.')
        _require_restore_target(database, manifest['database_identity'], profile_name)

        def progress(status, remaining, total):
            check()
            if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise MigrationCommandError('SQLite kullanımda. Diğer bağlantıları kapatın.')

        source.backup(live, pages=128, progress=progress, sleep=0.01)
        live.set_progress_handler(lambda: (check() or 0), 2000)
        if (live.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',)
                or live.execute('PRAGMA foreign_key_check').fetchone()
                or live.execute(history).fetchall() != expected):
            raise MigrationCommandError('Geri yüklenen veritabanının bütünlüğü veya migration kayıtları uyuşmuyor.')


def restore_failed_migration(database, media, directory, receipt, *, profile_name='prod'):
    """Restore only this attempt's verified SQLite snapshot under the profile lease."""
    deadline = time.monotonic() + 1800

    def check():
        check_cancelled()
        if time.monotonic() >= deadline:
            raise MigrationCommandError('Geri yükleme süresi doldu.')

    failure = 'Geri yükleme için işlem kaydı denetlenirken hata oluştu.'
    try:
        check()
        if (receipt.get('status') != 'failed' or receipt.get('initialized') is not False
                or str(directory) != receipt['backup_directory']
                or _read_receipt(directory / 'receipt.json') != receipt):
            raise MigrationCommandError('Güncelleme kaydı seçili yedekle eşleşmiyor. '
                                        'Kayıt ve yedeğin aynı denemeye ait olduğunu kontrol edin.')
        failure = 'Geri yükleme öncesinde hedef veritabanı doğrulanamadı.'
        _require_restore_target(database, receipt['database_identity'], profile_name)
        failed_digest = _hash(database, check)
        failure = 'Geri yükleme için yedek içeriği denetlenirken hata oluştu.'
        manifest = _verify_interrupted_backup(directory, receipt, check)
        failure = 'SQLite geri yükleme işlemi tamamlanamadı.'
        _restore_locked(database, media, directory, manifest, failed_digest, check, profile_name)
        failure = 'Geri yükleme sonrası veritabanı ve özel dosyalar doğrulanamadı.'
        _require_restore_target(database, receipt['database_identity'], profile_name)
        if _media_inventory(media, check, live_profile=profile_name) != manifest['media']:
            raise MigrationCommandError('Özel dosyalar yedekle eşleşmiyor. Veritabanı ve dosyaları birlikte inceleyin.')
    except (OperationCancelled, MigrationCommandError):
        raise
    except (ValueError, KeyError, TypeError):
        raise MigrationCommandError(f'{failure} Yedekteki receipt.json ve manifest.json kayıtlarını kontrol edin.') from None
    except (OSError, sqlite3.Error, LauncherError) as error:
        raise MigrationCommandError(f'{failure} {migration_error_detail(error)}', code=migration_error_code(error)) from None


def check_and_recover(database, recovery_root, notify, *, profile_name='prod'):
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
    if not uses_windows_data_permissions(profile_name):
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
