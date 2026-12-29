"""Prepare and approve a Local storage switch without opening its original SQLite file."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import uuid

from scripts.launcher import installation_profiles as profiles, process
from scripts.launcher.installation_backup import _copy_media, _hash, _publish, _reject_journals, _source_hash, _verify_backup
from scripts.launcher.installation_local_config import IDENTITY_KEYS, _database_identity, _identity_file, _read_keys, _save_keys
from scripts.launcher.installation_permissions import require_unlinked, secure_path
from scripts.launcher.installation_state import installation_lock, private_directory
from scripts.launcher.migration_diagnostics import MigrationCommandError
from scripts.launcher.restore_rehearsal import rehearsal_environment
from .archive import extract_migration_source
from .database_repair import _schema_manifest, prepare_migration_source
from .profile_state import check_opposite_storage, transfer_selection


def _run(project, mode, first, second, work, env):
    try:
        result = process.controlled_run(
            [str(project.python), '-I', '-B', str(project.root / 'scripts/launcher/legacy_local_transfer.py'),
             mode, str(first), str(second)], cwd=work, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900,
        )
    except subprocess.TimeoutExpired:
        raise MigrationCommandError('Local aktarımı zaman aşımına uğradı.', code='timeout') from None
    if result.returncode:
        reasons = {
            'source_schema': 'Kurtarma kopyasının tablo yapısı bu aktarım ile eşleşmiyor.',
            'unsupported_records': 'Kurtarma kopyasında bu aktarımın eşleyemediği kayıtlar var.',
            'unsupported_configuration': 'Eski proje yapılandırmasında eşlenemeyen alanlar var.',
            'unsupported_permission': 'Güncel sürümde karşılığı bulunmayan atanmış bir yetki var.',
            'unsupported_role': 'Bir rolün bağlı olduğu proje modülü doğrulanamadı.',
            'active_reset': 'Kurtarma kopyasında yarım kalmış bir test verisi sıfırlaması var.',
        }
        raise MigrationCommandError(reasons.get(result.stdout.strip(), 'Local aktarımının verileri doğrulanamadı.'), code='result')
    try:
        return json.loads(result.stdout)
    except ValueError:
        raise MigrationCommandError('Local aktarımının sonucu okunamadı.', code='result') from None


def _snapshot(home, selected):
    file = Path(selected).absolute()
    folder = file.parent
    if (file.name != 'database.sqlite3' or folder.parent != home / 'recovery' / 'dev'
            or not re.fullmatch(r'schema-[0-9a-f]{64}', folder.name)):
        raise MigrationCommandError('Local için doğrulanmış bir kurtarma kopyası seçin.', code='backup')
    require_unlinked(file)
    return folder


def _configuration(project, home, settings, database):
    known = _read_keys(home, _database_identity(database))
    keys = {key: settings.get(key) or known.get(key) for key in IDENTITY_KEYS}
    if not all(keys.values()):
        raise MigrationCommandError('Local profilinin mevcut veri anahtarları doğrulanamadı.', code='inputs')
    configured = settings.get('PROJECT_CONFIGURATION_FILE')
    legacy_file = project.backend / configured if configured else None
    if legacy_file:
        require_unlinked(legacy_file)
    return keys, legacy_file


def _activate(project, values, original, media, settings, target, staged, home, keys):
    from .profile_runtime import _connection, _selected, _settings

    with installation_lock(home, wait_seconds=5):
        current = _selected(values)
        fresh, selected, _ = _settings(project, values, _connection(values, current), current)
        if selected != original or fresh != settings:
            raise MigrationCommandError('Local profil ayarları prova sırasında değişti.', code='inputs')
        check_opposite_storage(project, home, 'dev', target / 'database.sqlite3', target / 'private_media')
        process.check_cancelled()
        marker = home / 'config' / 'dev-transfer.json'
        require_unlinked(marker)
        if marker.exists():
            transfer_selection(home)
        write = profiles._write_replace if marker.exists() else profiles._write_new
        identity = _database_identity(target / 'database.sqlite3')
        key_file = _identity_file(home, identity)
        require_unlinked(key_file)
        if key_file.exists():
            raise MigrationCommandError('Yeni Local veritabanı için ayrılan kimlik zaten kullanılıyor.', code='inputs')
        _publish(staged, target)
        try:
            _save_keys({'installation_home': home}, keys, identity=identity)
            write(marker, json.dumps({'original': str(original), 'media': str(media), 'id': target.name}))
        except Exception:
            published = transfer_selection(home)
            if not published or published[2] != target / 'database.sqlite3':
                _publish(target, staged)
                key_file.unlink(missing_ok=True)
            raise


def execute_transfer(project, values, settings, database, notify, ask):
    check = process.check_cancelled
    home = profiles.installation_home()
    previous = transfer_selection(home)
    if previous and previous[2] == database:
        raise MigrationCommandError('Local profili zaten doğrulanmış aktarım veritabanını kullanıyor.', code='result')
    snapshot = _snapshot(home, values.get('snapshot', ''))
    original_media = (project.backend / settings['PRIVATE_MEDIA_ROOT']).resolve()
    source = snapshot / 'database.sqlite3'
    manifest = _schema_manifest(snapshot)
    _reject_journals(source, maintenance=True)
    _verify_backup(snapshot, manifest, check, immutable=True)
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro&immutable=1', uri=True)) as connection:
        applied = set(connection.execute('SELECT app, name FROM django_migrations'))
    candidate = prepare_migration_source(project.root, snapshot, applied, check, reuse_only=True)
    if candidate is None:
        raise MigrationCommandError('Eşleşen doğrulanmış kaynak ZIP’i yerel kurtarma alanında bulunamadı.', code='backup')
    keys, legacy_file = _configuration(project, home, settings, database)
    legacy_digest = _hash(legacy_file, check) if legacy_file else None
    migration_digest = _source_hash(project, check)
    output = private_directory(home / 'state' / 'local-transfers', root=home)
    target = output / uuid.uuid4().hex
    notify('phase', 'Kurtarma kopyasından yeni Local veritabanı hazırlanıyor.')
    with tempfile.TemporaryDirectory(dir=output, prefix='.transfer-') as temporary:
        work = Path(temporary)
        secure_path(work)
        historical = work / 'source'
        extract_migration_source(project.root, *candidate, historical, check)
        staged = private_directory(work / 'state')
        environment = rehearsal_environment(work)
        data = _run(project, 'catalog', historical / 'backend', work, work, environment)
        catalog = work / 'catalog.json'
        catalog.write_text(json.dumps(data), encoding='utf-8')
        _copy_media(snapshot / 'private_media', staged / 'private_media', manifest['media'], check)
        (staged / 'database.sqlite3').touch(exist_ok=False)
        secure_path(staged / 'database.sqlite3')
        destination_env = rehearsal_environment(staged)
        if legacy_file:
            destination_env['AWCENTER_LEGACY_PROJECT_CONFIG'] = str(legacy_file)
        report = _run(project, 'transfer', snapshot, catalog, staged, {**destination_env, **keys})
        counts = ('projects', 'accounts', 'roles', 'groups', 'memberships', 'statuses')
        if not isinstance(report, dict) or any(type(report.get(key)) is not int or report[key] < 0 for key in counts):
            raise MigrationCommandError('Local aktarımının doğrulama sayıları okunamadı.', code='result')
        summary = (f'{report["projects"]} proje, {report["accounts"]} kullanıcı, {report["groups"]} grup, '
                   f'{report["roles"]} proje rolü, {report["memberships"]} grup üyeliği ve {report["statuses"]} durum doğrulandı.')
        notify('phase', summary)
        prepared_db = staged / 'database.sqlite3'
        digest = _hash(prepared_db, check)
        approved = ask(transfer={'profile': 'dev', 'database': str(database), 'backup': str(snapshot),
                                 'target': str(target / 'database.sqlite3'), 'summary': summary})
        if approved is not True:
            raise process.OperationCancelled('Local aktarımı onaylanmadı.')
        check()
        _reject_journals(source, maintenance=True)
        _verify_backup(snapshot, manifest, check, immutable=True)
        if (_source_hash(project, check) != migration_digest
                or legacy_file and _hash(legacy_file, check) != legacy_digest):
            raise MigrationCommandError('Onay sırasında aktarılan veri veya kaynak yapılandırması değişti.', code='changed')
        _reject_journals(prepared_db, maintenance=True)
        _verify_backup(staged, {'database_sha256': digest, 'media': manifest['media']}, check, immutable=True)
        # Keep only runtime data in the activated directory.
        (staged / '.env').unlink()
        _activate(project, values, database, original_media, settings, target, staged, home, keys)
    return f'Local profili doğrulanmış yeni veritabanına geçirildi. {target / "database.sqlite3"}'
