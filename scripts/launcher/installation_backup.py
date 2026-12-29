"""Manager-only verified SQLite/private-artifact snapshots before migration.

The caller owns exclusive installation lifecycle locks throughout. Django callbacks
must use the launcher's bounded, cancellable child runner. A failed or interrupted
migration never retries itself. Explicit maintenance can rehearse a verified
atomic remainder before applying it to the original database.
"""
from __future__ import annotations

from collections.abc import Callable
import contextlib
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import re
import shutil
import tempfile
import time
import uuid

from .installation_permissions import (
    PermissionCheckError, create_database_file, ensure_maintenance_private, require_private, require_private_media_entry,
    require_unlinked, secure_path, uses_windows_data_permissions,
)
from .installation_profiles import read_profile_environment
from .migration_diagnostics import (
    STAGES, MigrationCheckError, MigrationCommandError, migration_error_code, migration_error_detail,
    previous_failure_detail,
)
from .model import LauncherError, Project
from .process import OperationCancelled


def _digest_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _sync_directory(path):
    # Windows uses write-through namespace publication, not POSIX directory fsync.
    if os.name == 'nt':
        raise LauncherError('POSIX directory synchronization is unavailable on Windows')
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _windows_publish(source, target, *, replace=False):
    """Use documented write-through file/directory moves; never silently degrade."""
    import ctypes
    from ctypes import wintypes
    native = ctypes.WinDLL('kernel32', use_last_error=True)
    native.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    native.MoveFileExW.restype = wintypes.BOOL
    flags = 0x8 | (0x1 if replace else 0)  # WRITE_THROUGH | REPLACE_EXISTING
    if not native.MoveFileExW(str(source), str(target), flags):
        code = ctypes.get_last_error() if os.name == 'nt' else 0
        if code:
            error = ctypes.WinError(code)
            raise MigrationCommandError(migration_error_detail(error), code=migration_error_code(error))
        raise MigrationCheckError('publish')


def _publish(source, target, *, replace=False):
    require_unlinked(source)
    require_unlinked(target)
    if not replace and target.exists():
        raise MigrationCommandError('Yedek hedefi zaten mevcut. Aynı anda çalışan yedekleme işlemlerini kontrol edin.')
    if os.name == 'nt':
        _windows_publish(source, target, replace=replace)
        return
    os.replace(source, target)
    _sync_directory(target.parent)
    if source.parent != target.parent:
        _sync_directory(source.parent)


def _mkdir_private(path):
    temporary = path.parent / ('.pending-' + uuid.uuid4().hex)
    temporary.mkdir(mode=0o700)
    secure_path(temporary)
    if os.name != 'nt':
        _sync_directory(temporary)
    _publish(temporary, path)


def _walk_error(error):
    # os.walk otherwise silently omits unreadable subtrees from both sides of a comparison.
    raise error


def _flush_snapshot(directory, check):
    """Flush the complete tree before publishing the durable migration fence."""
    for current, _, files in os.walk(directory, topdown=False, onerror=_walk_error):
        check()
        for name in files:
            path = Path(current) / name
            require_private(path)
            with path.open('r+b') as stream:
                os.fsync(stream.fileno())
        if os.name != 'nt':
            _sync_directory(Path(current))
    if os.name == 'nt':
        # Microsoft documents WRITE_THROUGH MoveFileEx for directories and their
        # children. Stage and republish the complete tree before the start marker.
        staged = directory.parent / ('.publishing-' + uuid.uuid4().hex)
        _publish(directory, staged)
        _publish(staged, directory)
    else:
        _sync_directory(directory.parent)


def _write_json(path, value):
    temporary = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    with temporary.open('x', encoding='utf-8') as stream:
        secure_path(temporary)
        json.dump(value, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    _publish(temporary, path, replace=True)


def _read_receipt(path):
    require_private(path)
    try:
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError
        value = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(value, dict) or value.get('status') not in {'started', 'failed', 'verified', 'snapshot_started', 'snapshot_verified', 'snapshot_failed'}:
            raise ValueError
        return value
    except (ValueError, OSError, UnicodeError):
        raise MigrationCheckError('receipt') from None


def _fresh_record(home, database):
    return home / 'config' / ('fresh-' + _digest_json(str(database.absolute())) + '.json')


def record_fresh_database(profile, database, staged):
    """Under the profile lease, bind old snapshot IDs only to the staged replacement."""
    home = Path(profile['installation_home'])
    backups = home / 'backups' / profile['name']
    require_unlinked(backups)
    if not backups.exists():
        return
    require_private(backups)
    history = sorted(path.name for path in backups.iterdir())
    if not history:
        return
    identity = _identity(staged)
    identity['path_sha256'] = _digest_json(str(database.absolute()))
    _write_json(_fresh_record(home, database), {
        'profile': profile['name'], 'database_identity': identity, 'history': history})


def _prior_history(profile, database):
    if database is None or not database.is_file():
        return set()
    record = _fresh_record(Path(profile['installation_home']), database)
    require_unlinked(record)
    if not record.exists():
        return set()
    require_private(record)
    try:
        data = json.loads(record.read_text(encoding='utf-8'))
        if (not isinstance(data, dict) or not isinstance(data.get('history'), list)
                or not all(isinstance(item, str) for item in data['history'])
                or 'profile' not in data or 'database_identity' not in data):
            raise ValueError
    except ValueError:
        raise MigrationCommandError('Veritabanı kurulum kaydı bozuk. Profil ve yedek geçmişini kontrol edin.') from None
    if data['profile'] == profile['name'] and data['database_identity'] == _identity(database):
        return set(data['history'])
    return set()


def has_unresolved_migration(profile, database=None):
    """Read-only Manager routing check; never create or repair receipt storage."""
    if profile['name'] not in {'dev', 'prod'}:
        raise LauncherError('Güncelleme için Local veya Prod profilini seçin.')
    backups = Path(profile['installation_home']) / 'backups' / profile['name']
    require_unlinked(backups)
    if not backups.exists():
        return False
    require_private(backups)
    history = _prior_history(profile, database)
    for directory in backups.iterdir():
        if directory.name in history:
            continue
        require_private(directory)
        path = directory / 'receipt.json'
        if not path.exists():
            raise LauncherError(f'Yedekte işlem kaydı (receipt.json) eksik. Klasörü koruyun ve yedeği inceleyin. {directory}')
        if _read_receipt(path)['status'] in {'started', 'failed'}:
            return True
    return False


def _single_file_stat(path):
    require_unlinked(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise MigrationCheckError('link')
    return info


def _hash(path, check):
    before = _single_file_stat(path)
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while True:
            check()
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        raise MigrationCheckError('changed')
    return digest.hexdigest()


def _media_inventory(root, check, *, live_profile=None, repair_inheritance=None):
    """Without a live profile the inventory must verify a private backup."""
    def verify(path):
        if live_profile is None:
            require_private(path)
            return
        if uses_windows_data_permissions(live_profile):
            require_unlinked(path)
            return
        try:
            require_private_media_entry(path, root=path == root)
        except PermissionCheckError as error:
            if error.permission_code in {'media_foreign', 'media_unsupported', 'acl_entries'}:
                item = 'PRIVATE_MEDIA_ROOT klasörü' if path == root else (
                    'Özel dosya alt klasörü' if path.is_dir() else 'Özel dosya')
                raise MigrationCommandError(
                    f'{item} için izinler doğrulanamadı. {error} '
                    'Özellikler → Güvenlik → Gelişmiş bölümünde izin kayıtlarını BT ile kontrol edin. '
                    'Dosyaları silmeyin.', code='permissions') from None
            if not repair_inheritance or error.permission_code not in {'acl_inheritance', 'acl_entries', 'ace_permissions'}:
                raise
            # Recheck ownership, writers and link count on the handle before changing an inherited ACL.
            ensure_maintenance_private(path, repair_inheritance, include_path=False)

    require_unlinked(root)
    if not root.exists():
        return {}
    if not root.is_dir():
        raise MigrationCommandError('PRIVATE_MEDIA_ROOT bir klasör olmalıdır. Profilin özel dosya yolunu kontrol edin.')
    verify(root)
    result = {}
    for directory, folders, files in os.walk(root, followlinks=False, onerror=_walk_error):
        check()
        for name in folders:
            folder = Path(directory) / name
            verify(folder)
            result[folder.relative_to(root).as_posix() + '/'] = None
        for name in files:
            path = Path(directory) / name
            verify(path)
            result[path.relative_to(root).as_posix()] = _hash(path, check)
    return result


def _copy_media(source, destination, inventory, check):
    _mkdir_private(destination)
    for relative, expected in inventory.items():
        check()
        target = destination / relative
        if expected is None:
            if not target.exists():
                _mkdir_private(target)
            require_private(target)
            continue
        missing = []
        parent = target.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        for parent in reversed(missing):
            _mkdir_private(parent)
        temporary = target.parent / ('.artifact-' + uuid.uuid4().hex)
        with (source / relative).open('rb') as incoming, temporary.open('xb') as outgoing:
            secure_path(temporary)
            while True:
                check()
                block = incoming.read(1024 * 1024)
                if not block:
                    break
                outgoing.write(block)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        _publish(temporary, target)
        if _hash(target, check) != expected:
            raise MigrationCheckError('changed')


def _identity(database):
    require_unlinked(database)
    information = database.stat()
    return {'device': information.st_dev, 'inode': information.st_ino,
            'path_sha256': _digest_json(str(database.absolute()))}


def _source_hash(project, check):
    files = {}
    for path in sorted((project.root / 'backend').glob('**/migrations/*.py')):
        files[path.relative_to(project.root).as_posix()] = _hash(path, check)
    if not files:
        raise LauncherError('Migration dosyaları bulunamadı. Seçili kaynak klasörünü ve sürüm paketini kontrol edin.')
    return _digest_json(files)


def _reject_journals(database, *, maintenance=False):
    for suffix in ('-wal', '-journal'):
        path = Path(str(database) + suffix)
        require_unlinked(path)
        if path.exists():
            if maintenance:
                raise LauncherError('SQLite işlem günlüğü hâlâ açık. Diğer bağlantıları kapatın ve günlükleri koruyun.')
            raise LauncherError('SQLite işlem günlüğü açık. '
                                'Açık SQLite bağlantılarını kapatıp Manager’da “Veritabanını denetle ve onar” düğmesini kullanın.')


def _require_database_file(database, live_profile):
    if uses_windows_data_permissions(live_profile):
        _single_file_stat(database)
    else:
        require_private(database)


def _verify_database(database, check, *, live_profile=None, immutable=False):
    """Require both SQLite integrity and intact relationships before trusting the file."""
    _require_database_file(database, live_profile)
    try:
        options = '?mode=ro&immutable=1' if immutable else '?mode=ro'
        with contextlib.closing(sqlite3.connect(database.as_uri() + options, uri=True, timeout=1)) as connection:
            connection.set_progress_handler(lambda: (check() or 0), 1000)
            if connection.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',):
                raise MigrationCheckError('corrupt')
            if connection.execute('PRAGMA foreign_key_check').fetchone():
                raise MigrationCheckError('relation')
    except sqlite3.Error as error:
        # sqlite converts exceptions in a progress handler into SQLITE_INTERRUPT.
        # Recheck the cooperative stop signal to preserve OperationCancelled.
        check()
        raise MigrationCommandError(migration_error_detail(error), code=migration_error_code(error)) from None


def _verify_backup(directory, manifest, check, *, immutable=False):
    require_private(directory)
    database = directory / 'database.sqlite3'
    require_private(database)
    if _hash(database, check) != manifest['database_sha256']:
        raise MigrationCheckError('backup')
    _verify_database(database, check, immutable=immutable)
    media = _media_inventory(directory / 'private_media', check)
    version = manifest.get('format_version', 1)
    if version not in (1, 2):
        raise MigrationCommandError('Yedek biçimi desteklenmiyor. Yedeği oluşturan Manager sürümünü kontrol edin.')
    if version == 2:
        sizes = {name: (directory / 'private_media' / name).stat().st_size
                 for name, digest in media.items() if digest is not None}
        if (manifest.get('purpose') != 'pre_migration' or database.stat().st_size != manifest.get('database_size')
                or sizes != manifest.get('media_sizes')):
            raise MigrationCheckError('backup')
    if media != manifest['media']:
        raise MigrationCheckError('backup')


def _purge_retired(path, trash):
    require_unlinked(path)
    if path.resolve().parent != trash.resolve() or not re.fullmatch('verified-[a-f0-9]{32}', path.name):
        raise LauncherError('Geçersiz yedek temizleme yolu.')
    if any(item.name not in {'receipt.json', 'manifest.json', 'private_media', 'database.sqlite3'} for item in path.iterdir()):
        raise LauncherError('Temizlik alanında beklenmeyen içerik var.')
    for directory, folders, files in os.walk(path, followlinks=False):
        for name in folders + files:
            require_unlinked(Path(directory) / name)
    shutil.rmtree(path)


def prune_verified_backups(backups, check, *, include_legacy=False):
    """Caller holds this profile's exclusive lifecycle lease. Keep two full restore points per DB."""
    require_unlinked(backups)
    if not backups.is_dir():
        return 0
    require_private(backups)
    trash = backups.parent.parent / 'cleanup' / backups.name
    require_unlinked(trash)
    if trash.is_dir():
        require_private(trash)
        for path in trash.glob('verified-*'):
            check()
            _purge_retired(path, trash)
    groups = {}
    failed_copies = {}
    pending = set()
    for directory in backups.iterdir():
        check()
        if not re.fullmatch('[a-f0-9]{32}', directory.name):
            continue
        require_private(directory)
        receipt = _read_receipt(directory / 'receipt.json')
        identity = _digest_json(receipt['database_identity'])
        if receipt['status'] in {'started', 'failed'}:
            pending.add(identity)
        if receipt['status'] == 'snapshot_failed' and receipt.get('manifest_sha256'):
            group = failed_copies.setdefault((identity, receipt['manifest_sha256']), [])
        elif receipt['status'] == 'verified' and receipt.get('initialized') is False:
            group = groups.setdefault(identity, [])
        else:
            continue
        manifest_path = directory / 'manifest.json'
        require_private(manifest_path)
        group.append((manifest_path.stat().st_mtime_ns, directory, receipt))
    removed = 0
    batches = [(2, records) for identity, records in groups.items() if identity not in pending]
    batches.extend((1, records) for records in failed_copies.values())
    for keep, records in batches:
        if len(records) <= keep:
            continue
        records.sort(key=lambda record: (record[0], record[1].name), reverse=True)
        for index, (_, directory, receipt) in enumerate(records):
            check()
            manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
            if (_digest_json(manifest) != receipt.get('manifest_sha256')
                    or manifest.get('database_identity') != receipt['database_identity']):
                raise LauncherError('Yedek manifesti doğrulanamadı.')
            _verify_backup(directory, manifest, check)
            if index < keep:
                continue
            if not include_legacy and receipt.get('retention') != 'automatic':
                continue
            if {p.name for p in directory.iterdir()} != {'receipt.json', 'manifest.json', 'private_media', 'database.sqlite3'}:
                continue
            require_unlinked(directory)
            if directory.resolve().parent != backups.resolve():
                raise LauncherError('Yedek klasörü profil dışında.')
            # Remove from the active receipt namespace atomically; interruption
            # during deletion must not leave an incomplete migration fence.
            from .installation_state import private_directory
            private_directory(trash)
            retired = trash / ('verified-' + directory.name)
            _publish(directory, retired)
            _purge_retired(retired, trash)
            removed += 1
    return removed


@dataclass(frozen=True)
class _MigrationInputs:
    project: Project
    profile: dict
    database: Path
    media: Path
    backups: Path
    environment_file: Path | None
    explicit_storage: bool
    check: Callable[[], None]
    notify: Callable[[str], None]

    def managed_media(self):
        # An arbitrary PRIVATE_MEDIA_ROOT in an environment file never grants permission to rewrite its ACLs.
        return (self.explicit_storage and self.database.name == 'db.sqlite3'
                and self.media == self.database.with_name('private_media'))

    def media_inventory(self, *, repair_inheritance=None):
        return _media_inventory(self.media, self.check, live_profile=self.profile['name'],
                                repair_inheritance=repair_inheritance if self.managed_media() else None)

    def environment_hash(self):
        file_hash = _hash(self.environment_file, self.check) if self.environment_file is not None else None
        if self.explicit_storage:
            return _digest_json([str(self.database), str(self.media), file_hash])
        return file_hash

    def binding(self):
        return {'profile_sha256': _digest_json(self.profile), 'environment_sha256': self.environment_hash(),
                'source_sha256': _source_hash(self.project, self.check)}

    def retain_recent(self):
        try:
            removed = prune_verified_backups(self.backups, self.check)
        except OperationCancelled:
            raise
        except (OSError, LauncherError, ValueError, KeyError):
            self.notify('Eski yedeklerin temizliği ertelendi.')
        else:
            if removed:
                self.notify(f'Eski doğrulanmış yedekler temizlendi: {removed}')


def _migration_inputs(project, profile, storage, check, notify):
    home = Path(profile['installation_home'])
    require_private(home)
    if profile['name'] not in {'dev', 'prod'}:
        raise LauncherError('Güncelleme için Local veya Prod profilini seçin.')
    environment_file = Path(profile['env_file']) if profile.get('env_file') else None
    if storage is None:
        environment = read_profile_environment(profile)
        url = environment.get('DATABASE_URL', '')
        if not url.startswith('sqlite:///'):
            raise LauncherError('Otomatik güncelleme için profile özel bir SQLite dosyası seçin.')
        database = Path(url[len('sqlite:///'):])
        media = Path(environment['PRIVATE_MEDIA_ROOT'])
    else:
        database, media = storage
    if not database.is_absolute() or not media.is_absolute() or media == database or database.is_relative_to(media):
        raise LauncherError('SQLite dosyası ve özel dosyalar için ayrı, tam yerel yollar seçin.')
    require_unlinked(database)
    require_unlinked(media)
    backup_root = home / 'backups'
    if (media.is_relative_to(backup_root) or backup_root.is_relative_to(media)
            or database.is_relative_to(backup_root) or project.root.is_relative_to(media)
            or environment_file is not None and (environment_file.is_relative_to(media) or database == environment_file)):
        raise LauncherError('Veri yolları yedek, yapılandırma veya kaynak klasörüyle çakışıyor. Ayrı klasörler seçin.')
    if Path(profile['source_root']).resolve() != project.root.resolve():
        raise LauncherError('Profilin kaynak klasörü değişti. Seçili uygulama sürümünü kontrol edin.')
    return _MigrationInputs(project, profile, database, media, backup_root / profile['name'],
                            environment_file, storage is not None, check, notify)


def _migration_action(state, *, maintenance, resume, fresh, upgrade_pending=False):
    schema = state['schema']
    if schema == 'ready' and state.get('auto_migrate_safe'):
        return 'verify'
    if schema == 'pending' and state.get('auto_migrate_safe'):
        if maintenance:
            if resume:
                return 'repair'
            return 'upgrade' if upgrade_pending else 'report'
        return 'upgrade'
    if schema == 'missing' and fresh and not maintenance:
        return 'initialize'
    plan = state.get('migration_plan', {})
    if schema == 'missing' or not plan.get('applied'):
        reason = 'Django migration geçmişi okunamadı. Profilin doğru SQLite dosyasını kullandığını kontrol edin.'
    elif set(map(tuple, plan['applied'])) - set(map(tuple, plan.get('required', []))):
        reason = ('Veritabanında bu sürümün tanımadığı migration kayıtları var. '
                  'Manager’da “Veritabanını denetle ve onar” ile kurtarma kopyası hazırlayın.')
    else:
        reason = 'Migration geçmişi doğrulanamadı. Kaynak sürümünü ve migration bağımlılık sırasını kontrol edin.'
    raise LauncherError(f'Şema denetimi başarısız. {reason} Verileri korumak için sıfırlama yapmayın.')


def _active_receipts(inputs):
    backups = inputs.backups
    require_unlinked(backups)
    if backups.exists():
        require_private(backups)
    history = _prior_history(inputs.profile, inputs.database) if inputs.explicit_storage else set()
    for directory in sorted(backups.iterdir()) if backups.exists() else ():
        if directory.name in history:
            continue
        require_private(directory)
        receipt_path = directory / 'receipt.json'
        if not receipt_path.is_file():
            raise LauncherError(f'Yedekte işlem kaydı (receipt.json) eksik. Klasörü koruyun ve yedeği inceleyin. {directory}')
        previous = _read_receipt(receipt_path)
        yield receipt_path, previous


def _can_rehearse(state, previous):
    return (state.get('atomic_resume_safe')
            and set(map(tuple, previous.get('plan', {}).get('applied', [])))
            <= set(map(tuple, state['migration_plan']['applied'])))


def _binding_matches(previous, binding, *, allow_profile_change):
    recorded = previous.get('binding', {})
    return recorded == binding or (
        allow_profile_change
        and all(recorded.get(key) == binding[key] for key in ('environment_sha256', 'source_sha256')))


def _verify_interrupted_backup(directory, previous, check):
    if previous.get('initialized'):
        return
    manifest_path = directory / 'manifest.json'
    require_private(manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    except ValueError:
        raise MigrationCheckError('receipt') from None
    if not isinstance(manifest, dict) or _digest_json(manifest) != previous.get('manifest_sha256'):
        raise MigrationCheckError('backup')
    _verify_backup(directory, manifest, check)
    return manifest


def _matches_interruption(inputs, previous, state, binding, *, resuming, maintenance):
    matches = _binding_matches(previous, binding, allow_profile_change=maintenance and inputs.explicit_storage)
    plan = state.get('migration_plan', {})
    recorded = previous.get('plan', {})
    return ((state['schema'] == 'ready' or resuming) and state.get('auto_migrate_safe') and matches
            and previous.get('database_identity') == _identity(inputs.database)
            and plan.get('required') == recorded.get('required')
            and plan.get('source_sha256') == recorded.get('source_sha256'))


def _validate_interruption(inputs, directory, previous, state, binding, *, maintenance, rehearsal_available):
    if previous.get('rollback') == 'unverified' and not maintenance:
        raise LauncherError('Önceki geri yükleme doğrulanamadı. “Veritabanını denetle ve onar” düğmesini kullanın.')
    resuming = maintenance and state['schema'] == 'pending'
    if resuming and not (rehearsal_available and _can_rehearse(state, previous)):
        pending = state.get('migration_plan', {}).get('pending', [])
        raise LauncherError(f'Önceki migration tamamlanmamış. Bekleyen migration sayısı {len(pending)}. '
                            f'Yedek ile migration geçmişi birlikte incelenmeli. Yedek klasörü: {directory}')
    if not _matches_interruption(inputs, previous, state, binding, resuming=resuming, maintenance=maintenance):
        if maintenance:
            raise LauncherError('Migration kaydı mevcut profil, kaynak veya veritabanı ile doğrulanamadı. '
                                f'İlk denemedeki .env dosyasını ve proje sürümünü kontrol edin. Kayıt: {directory}')
        if inputs.explicit_storage:
            raise LauncherError('Önceki migration kaydı açık. Veritabanını denetle ve onar ile '
                                'uygulanan adımları doğrulayın.')
        raise LauncherError('Önceki migration tamamlanmamış. Yedekle işlem kaydını birlikte doğrulayın.')
    manifest = _verify_interrupted_backup(directory, previous, inputs.check)
    if previous.get('rollback') == 'unverified' and (
            not manifest or manifest['media'] != inputs.media_inventory()):
        raise LauncherError(f'Özel dosyalar yedekle eşleşmiyor. Veritabanı ve dosyaları birlikte inceleyin. Yedek: {directory}')
    return resuming


def _recover_interruptions(inputs, state, binding, postcheck, *, maintenance, rehearsal_available):
    resume = []
    last_attempt = None
    last_time = -1
    identity = _identity(inputs.database) if maintenance and state['schema'] == 'pending' else None
    for receipt_path, previous in _active_receipts(inputs):
        if previous['status'] not in {'started', 'failed'}:
            # A failed preparation is diagnostic only. It can never authorize a retry.
            if (identity and previous.get('database_identity') == identity
                    and previous.get('plan') == state['migration_plan']
                    and _binding_matches(previous, binding, allow_profile_change=inputs.explicit_storage)):
                modified = receipt_path.stat().st_mtime_ns
                if modified > last_time:
                    last_time = modified
                    last_attempt = previous
            continue
        if _validate_interruption(inputs, receipt_path.parent, previous, state, binding,
                                  maintenance=maintenance, rehearsal_available=rehearsal_available):
            resume.append((receipt_path, previous))
            continue
        postcheck()
        _verify_database(inputs.database, inputs.check, live_profile=inputs.profile['name'])
        previous['status'] = 'verified'
        _write_json(receipt_path, previous)
        if maintenance:
            inputs.notify('Tamamlanmış migration ve yedeği doğrulandı. Kesintiye uğrayan işlem kaydı kapatıldı.')
    return resume, last_attempt


@dataclass
class _MigrationAttempt:
    directory: Path
    receipt: dict
    stage: str = 'lock'
    confirmation_pending: bool = False
    restore_failed: Callable[[Path, dict], None] | None = None

    def mark(self, status):
        updated = dict(self.receipt, status=status)
        _write_json(self.directory / 'receipt.json', updated)
        self.receipt.update(updated)

    def confirm(self, before_migrate):
        # A declined prompt leaves a verified snapshot, with no migration fence.
        self.confirmation_pending = True
        if before_migrate:
            before_migrate()
        self.confirmation_pending = False


def _begin_snapshot(inputs, binding, state, *, initializing):
    database = inputs.database
    if initializing and not database.exists():
        create_database_file(database, inputs.profile['name'])
    _require_database_file(database, inputs.profile['name'])
    for path in (inputs.backups.parent, inputs.backups):
        require_unlinked(path)
        if not path.exists():
            _mkdir_private(path)
        require_private(path)
    inputs.notify('Boş veritabanı hazırlanıyor' if initializing else 'Veritabanı ve özel dosya yedeği doğrulanıyor')
    directory = inputs.backups / uuid.uuid4().hex
    receipt = {'status': 'snapshot_started', 'retention': 'automatic', 'binding': binding,
               'database_identity': _identity(database), 'plan': state['migration_plan'],
               'backup_directory': str(directory), 'initialized': initializing}
    # Publish a complete initial record. A failed first write must not leave
    # a receipt-less directory that blocks all subsequent attempts.
    with tempfile.TemporaryDirectory(dir=inputs.backups.parent, prefix='.snapshot-') as temporary:
        staged = Path(temporary)
        secure_path(staged)
        _write_json(staged / 'receipt.json', receipt)
        _publish(staged, directory)
    return _MigrationAttempt(directory, receipt)


def _copy_database(database, directory, check):
    target = directory / '.database.pending'
    target.touch(mode=0o600)
    secure_path(target)
    with contextlib.closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)) as source:
        with contextlib.closing(sqlite3.connect(target)) as destination:
            source.backup(destination, pages=128, progress=lambda *_: check(), sleep=0.01)
    with target.open('r+b') as stream:
        os.fsync(stream.fileno())
    _publish(target, directory / 'database.sqlite3')
    return directory / 'database.sqlite3'


def _source_changed(inputs, manifest, original_hash):
    return (manifest['media'] != inputs.media_inventory()
            or original_hash != _hash(inputs.database, inputs.check)
            or _identity(inputs.database) != manifest['database_identity'])


def _create_verified_backup(inputs, attempt):
    directory, receipt = attempt.directory, attempt.receipt
    attempt.stage = 'database_read'
    original_hash = _hash(inputs.database, inputs.check)
    attempt.stage = 'media_read'
    try:
        inventory = inputs.media_inventory()
    except PermissionCheckError as error:
        if inputs.managed_media() and error.permission_code in {'acl_inheritance', 'acl_entries', 'ace_permissions'}:
            raise MigrationCommandError(f'{error} Profili durdurup “Veritabanını denetle ve onar” ile '
                                        'özel dosya izinlerini denetleyin.', code='permissions') from None
        raise
    attempt.stage = 'database_copy'
    target = _copy_database(inputs.database, directory, inputs.check)
    attempt.stage = 'media_copy'
    _copy_media(inputs.media, directory / 'private_media', inventory, inputs.check)
    attempt.stage = 'backup_check'
    manifest = {'format_version': 2, 'purpose': 'pre_migration',
                'database_size': target.stat().st_size,
                'media_sizes': {name: (directory / 'private_media' / name).stat().st_size
                                for name, digest in inventory.items() if digest is not None},
                'binding': receipt['binding'], 'database_identity': receipt['database_identity'],
                'plan': receipt['plan'], 'database_sha256': _hash(target, inputs.check), 'media': inventory}
    _verify_backup(directory, manifest, inputs.check)
    if _source_changed(inputs, manifest, original_hash):
        raise MigrationCheckError('changed')
    if receipt['binding'] != inputs.binding():
        raise MigrationCheckError('inputs')
    attempt.stage = 'record'
    _write_json(directory / 'manifest.json', manifest)
    receipt['manifest_sha256'] = _digest_json(manifest)
    return manifest, original_hash


def _recheck_confirmation(inputs, attempt, inspect_backend, manifest, original_hash):
    inputs.check()
    receipt = attempt.receipt
    binding = receipt['binding']

    def configuration_changed():
        return (binding['environment_sha256'] != inputs.environment_hash()
                or binding['source_sha256'] != _source_hash(inputs.project, inputs.check))

    if receipt['initialized']:
        if (configuration_changed() or _identity(inputs.database) != receipt['database_identity']
                or inputs.database.stat().st_size != 0
                or inspect_backend().get('migration_plan') != receipt['plan']):
            raise MigrationCheckError('inputs')
        return
    if _source_changed(inputs, manifest, original_hash):
        raise MigrationCheckError('changed')
    if configuration_changed() or inspect_backend().get('migration_plan') != receipt['plan']:
        raise MigrationCheckError('inputs')
    _verify_backup(attempt.directory, manifest, inputs.check)


def _prepare_migration(inputs, attempt, inspect_backend, before_migrate, rehearse):
    """Hold the SQLite reservation through approval, recheck and the durable start marker."""
    initializing = attempt.receipt['initialized']
    reservation = (contextlib.nullcontext() if initializing else
                   contextlib.closing(sqlite3.connect(inputs.database, timeout=0.1)))
    with reservation as guard:
        manifest = original_hash = None
        if guard is not None:
            guard.execute('BEGIN IMMEDIATE')
            manifest, original_hash = _create_verified_backup(inputs, attempt)
        attempt.stage = 'record'
        attempt.mark('snapshot_verified')
        if rehearse is not None:
            attempt.stage = 'rehearsal'
            inputs.notify('Bekleyen migration’lar yedeğin ayrı bir kopyasında deneniyor.')
            rehearse(attempt.directory, manifest['media'], inputs.check)
        attempt.confirm(before_migrate)
        attempt.stage = 'confirmation'
        _recheck_confirmation(inputs, attempt, inspect_backend, manifest, original_hash)
        attempt.stage = 'flush'
        _flush_snapshot(attempt.directory, inputs.check)
        attempt.mark('started')
        if guard is not None:
            guard.rollback()


def _complete_migration(inputs, attempt, inspect_backend, postcheck, resume):
    attempt.stage = 'postcheck'
    inputs.check()
    result = inspect_backend()
    _check_recorded_schema(result)
    if (result['schema'] != 'ready' or not result.get('auto_migrate_safe')
            or _identity(inputs.database) != attempt.receipt['database_identity']):
        raise MigrationCheckError('result')
    postcheck()
    _verify_database(inputs.database, inputs.check, live_profile=inputs.profile['name'])
    attempt.stage = 'complete'
    attempt.mark('verified')
    for old_path, old_receipt in resume:
        old_receipt['status'] = 'verified'
        old_receipt['completed_by'] = attempt.directory.name
        _write_json(old_path, old_receipt)
    if not attempt.receipt['initialized']:
        inputs.retain_recent()
    return attempt.receipt


def _rollback_failure(attempt, error):
    """Never turn a failed migration into a successful launch or an automatic retry."""
    cause = f'{STAGES[attempt.stage]} başarısız. {migration_error_detail(error)}'
    try:
        attempt.restore_failed(attempt.directory, attempt.receipt)
        # The restored DB still has pending migrations. Keep a compatible,
        # retryable pre-migration receipt, never a completed upgrade marker.
        attempt.receipt['rollback'] = 'verified'
        attempt.mark('snapshot_verified')
    except Exception as recovery_error:
        detail = migration_error_detail(recovery_error)
        return LauncherError(f'{cause} Geri yükleme doğrulanamadı. {detail} '
                             f'“Veritabanını denetle ve onar” düğmesini kullanın. Yedek: {attempt.directory}')
    return LauncherError(f'{cause} Veritabanı işlem öncesi yedekten geri yüklendi ve doğrulandı. '
                         f'Profil başlatılmadı. Hatayı giderdikten sonra yeniden deneyin. Yedek: {attempt.directory}')


@contextlib.contextmanager
def _record_failures(inputs, attempt, *, maintenance):
    """Keep approval exceptions retryable and every started migration fenced."""
    try:
        yield
    except BaseException as error:
        receipt = attempt.receipt
        if attempt.confirmation_pending:
            raise
        if attempt.stage == 'complete':
            # All live checks passed. Leave the last durable marker for maintenance.
            if isinstance(error, (KeyboardInterrupt, SystemExit, OperationCancelled)):
                raise
            raise LauncherError(f'Güncelleme doğrulandı ancak işlem kaydı kapatılamadı. {migration_error_detail(error)} '
                                f'“Veritabanını denetle ve onar” ile kaydı doğrulayın. Yedek: {attempt.directory}') from None
        restore = attempt.restore_failed and isinstance(error, Exception) and not isinstance(error, OperationCancelled)
        if restore:
            receipt['rollback'] = 'unverified'
        started = receipt['status'] == 'started'
        receipt.update(failure_stage=attempt.stage, failure_code=migration_error_code(error))
        try:
            attempt.mark('failed' if started else 'snapshot_failed')
        except (OSError, LauncherError) as record_error:
            if isinstance(error, (KeyboardInterrupt, SystemExit, OperationCancelled)):
                raise error from None
            state = ('Güncellemenin sonucu doğrulanamadı. Profili kapalı tutun ve yedeği koruyun.'
                     if started else 'Asıl veritabanına migration uygulanmadı.')
            raise LauncherError(f'{STAGES[attempt.stage]} başarısız. {migration_error_detail(error)} '
                                f'İşlem kaydı da yazılamadı. {migration_error_detail(record_error)} '
                                f'{state} Klasör: {attempt.directory}') from None
        if isinstance(error, (KeyboardInterrupt, SystemExit, OperationCancelled)):
            raise
        if restore:
            raise _rollback_failure(attempt, error) from None
        if maintenance and receipt['status'] == 'snapshot_failed' and receipt.get('manifest_sha256'):
            inputs.retain_recent()
        prefix = 'Kurtarma tamamlanamadı. ' if maintenance else ''
        outcome = ('Güncelleme tamamlanamadı. Yedeği koruyun ve uygulanan adımları denetleyin.'
                   if started else 'Asıl veritabanına migration uygulanmadı.')
        raise LauncherError(f'{prefix}{STAGES[attempt.stage]} başarısız. {migration_error_detail(error)} '
                            f'{outcome} İşlem klasörü: {attempt.directory}') from None


@contextlib.contextmanager
def _preparation_step(label):
    """Describe failures that occur before a new receipt can record them."""
    try:
        yield
    except OperationCancelled:
        raise
    except (PermissionCheckError, MigrationCheckError, MigrationCommandError, OSError, sqlite3.Error) as error:
        raise LauncherError(f'{label} başarısız. {migration_error_detail(error)}') from None
    except LauncherError as error:
        detail = migration_error_detail(error) if migration_error_code(error) != 'unknown' else str(error)
        raise LauncherError(f'{label} başarısız. {detail}') from None


def _check_pending_media(inputs):
    repaired = 0

    def count_repair(_message):
        nonlocal repaired
        repaired += 1

    with _preparation_step(STAGES['media_read']):
        inputs.media_inventory(repair_inheritance=count_repair)
    if repaired:
        inputs.notify(f'Özel dosya alanında {repaired} öğenin devralınan izinleri kullanıcıya özel olarak düzenlendi.')


def _report_pending(inputs, state, last_attempt):
    """A maintenance request alone never starts a new upgrade."""
    pending = state['migration_plan']['pending']
    summary = f'Bekleyen migration sayısı {len(pending)}.'
    if len(pending) == 1 and all(re.fullmatch(r'[A-Za-z0-9_]{1,100}', part) for part in pending[0]):
        summary += ' ' + '.'.join(pending[0]) + '.'
    if last_attempt and (last_attempt['status'] == 'snapshot_failed' or last_attempt.get('rollback') == 'verified'):
        outcome = ('Önceki güncelleme geri alındı.' if last_attempt.get('rollback') == 'verified'
                   else 'Önceki deneme asıl veritabanına uygulanmadan durdu.')
        if not last_attempt.get('failure_stage'):
            inputs.notify(f'{summary} {outcome} Eski kayıtta hata nedeni yok. SQLite ve özel dosya denetimleri geçti. '
                          'Yeni bir prova için güncellemeyi yeniden başlatabilirsiniz.')
        elif last_attempt.get('failure_stage') == 'media_read':
            inputs.notify(f'{summary} {outcome} Özel dosyalar artık okunabiliyor. Güncellemeyi yeniden başlatabilirsiniz.')
        else:
            inputs.notify(f'{summary} {outcome} {previous_failure_detail(last_attempt)} '
                          'Sorunu giderdikten sonra güncellemeyi yeniden başlatın.')
    else:
        inputs.notify(f'{summary} Güncellemek için “Bekleyen migration’ları uygula” seçeneğiyle profili çalıştırın.')
    return {'status': 'pending'}


def _check_recorded_schema(state):
    for diagnostic in state.get('diagnostics', []):
        if diagnostic.get('name') != 'schema_columns':
            continue
        table, column = diagnostic.get('table'), diagnostic.get('column')
        missing = 'tablo veya sütun'
        if isinstance(table, str) and re.fullmatch(r'[a-zA-Z0-9_]{1,100}', table):
            missing = f'{table} tablosu'
            if isinstance(column, str) and re.fullmatch(r'[a-zA-Z0-9_]{1,100}', column):
                missing = f'{table}.{column} sütunu'
        raise MigrationCommandError(f'Şema denetimi başarısız. Uygulanmış migration kayıtlarına göre beklenen {missing} eksik. '
                                    'Seçili veri yolunu kontrol edin. Şemayı doğrulanmış yedekle karşılaştırın, sıfırlama yapmayın.',
                                    code='result')


def run_backed_up_migrations(project, profile, inspect_backend, migrate, postcheck,
                             progress=None, *, cancelled=None, timeout=120, before_migrate=None, storage=None,
                             maintenance_check=None, rehearse_pending=None, restore_failed=None, upgrade_pending=False,
                             recover_schema=None):
    """Prepare a verified snapshot then invoke zero-argument migration callbacks.

    Returns a sanitized receipt dict, with ``backup_directory`` when applicable.
    ``inspect_backend`` returns installation_probe metadata; ``postcheck`` raises
    on a failed check. Optional ``rehearse_pending`` tests a verified snapshot for
    upgrades and interrupted repairs. ``before_migrate`` runs after any rehearsal,
    before the durable migration-start marker; its cancellation propagates intact. Callbacks must themselves enforce cancellation/time bounds.
    Desktop profiles may pass their resolved SQLite and private media paths as ``storage``.
    Desktop profiles can supply ``restore_failed(directory, receipt)`` for caught
    live upgrade failures. Cancellation and abrupt interruption stay fenced.
    ``upgrade_pending`` lets maintenance rehearse a new plan and ask for approval.
    ``recover_schema(state, check)`` can finish maintenance with an isolated recovery rehearsal.
    """
    if upgrade_pending and not (maintenance_check and rehearse_pending and before_migrate):
        raise ValueError('Maintenance upgrades require a SQLite check, rehearsal and approval.')
    deadline = time.monotonic() + timeout

    def check():
        if (cancelled and cancelled()) or time.monotonic() >= deadline:
            raise MigrationCheckError('timeout')

    def notify(message):
        check()
        if progress:
            progress(message)

    check()
    with _preparation_step('Profil ve veri yollarının denetimi'):
        inputs = _migration_inputs(project, profile, storage, check, notify)
    database = inputs.database
    if maintenance_check is not None:
        with _preparation_step('SQLite bütünlük ve kurtarma denetimi'):
            maintenance_check()
    with _preparation_step('Veritabanı ve migration planı denetimi'):
        _reject_journals(database, maintenance=bool(maintenance_check))
        state = inspect_backend()
    if maintenance_check and recover_schema:
        with _preparation_step('Şema kurtarma provası'):
            if recover_schema(state, check):
                return {'status': 'recovery_verified'}
    if maintenance_check or restore_failed:
        _check_recorded_schema(state)
    maintenance = bool(maintenance_check)
    if maintenance and state['schema'] == 'pending' and state.get('auto_migrate_safe'):
        _check_pending_media(inputs)
    with _preparation_step('Migration kaynaklarının ve önceki işlem kayıtlarının denetimi'):
        binding = inputs.binding()
        resume, last_attempt = _recover_interruptions(inputs, state, binding, postcheck, maintenance=maintenance,
                                                      rehearsal_available=bool(rehearse_pending))
    fresh = state['schema'] == 'missing' and (not database.exists() or database.stat().st_size == 0)
    action = _migration_action(state, maintenance=maintenance, resume=bool(resume), fresh=fresh,
                               upgrade_pending=upgrade_pending)
    if action == 'verify':
        with _preparation_step('Güncel şema denetimi'):
            postcheck()
        if maintenance:
            inputs.retain_recent()
        return {'status': 'verified'}
    if action == 'report':
        return _report_pending(inputs, state, last_attempt)
    if action == 'repair':
        notify('Yarım kalan güncelleme doğrulandı. Mevcut durum yedeklenip kalan migration’lar uygulanacak.')

    with _preparation_step('Yedek klasörü ve işlem kaydı hazırlığı'):
        attempt = _begin_snapshot(inputs, binding, state, initializing=action == 'initialize')
    with _record_failures(inputs, attempt, maintenance=maintenance):
        _prepare_migration(inputs, attempt, inspect_backend, before_migrate,
                           rehearse_pending if action in {'upgrade', 'repair'} else None)
        attempt.stage = 'apply'
        if action != 'initialize':
            notify('Yedek doğrulandı. Veritabanı güncelleniyor.')
            attempt.restore_failed = restore_failed
        migrate()
        return _complete_migration(inputs, attempt, inspect_backend, postcheck, resume)
