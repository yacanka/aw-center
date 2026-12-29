"""Run a desktop profile against the operator's selected source and environment."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time

from scripts.launcher import installation_profiles as profiles
from scripts.launcher import process, runtime, toolchain
from scripts.launcher.installation_backup import (
    MigrationCommandError, has_unresolved_migration, record_fresh_database, run_backed_up_migrations,
)
from scripts.launcher.installation_env import read_application_environment
from scripts.launcher.installation_local_config import IDENTITY_KEYS, _database_identity, _identity_file, _read_keys
from scripts.launcher.installation_permissions import (
    create_database_file, repair_profile_permissions, require_local_ntfs, require_unlinked,
)
from scripts.launcher.installation_readiness import probe_http
from scripts.launcher.installation_state import installation_lock, private_directory, process_environment
from scripts.launcher.job_worker import start_job_workers, worker_has_startup_marker
from scripts.launcher.model import LauncherError
from .profile_state import claim_storage, sqlite_path as _sqlite_path, sqlite_url as _sqlite_url, transfer_selection


def _selected(values):
    path = values.get('env_file')
    return read_application_environment(Path(path).expanduser().absolute()) if path else {}


def _fields(profile, source):
    keys = {
        'host': ('IPV4_ADDRESS',),
        'backend_port': ('PORT',),
        'frontend_port': ('DEV_FRONTEND_PORT',),
        'tls_cert_file': ('TLS_CERT_FILE',),
        'tls_key_file': ('TLS_KEY_FILE',),
    }
    result = {}
    for field, names in keys.items():
        for name in names:
            if name in source:
                result[field] = source[name]
                break
    return result


def env_fields(values):
    """Return only explicitly selected connection fields safe to display."""
    return _fields(values['profile'], _selected(values))


def _connection(values, selected):
    profile = values['profile']
    tls = profiles.installation_home() / 'tls' / profile
    result = {'host': '127.0.0.1', 'backend_port': 443 if profile == 'prod' else 8000,
              'frontend_port': 5173, 'tls_cert_file': str(tls / 'server.crt'),
              'tls_key_file': str(tls / 'server.key')}
    result.update({field: values[field] for field in result if values.get(field)})
    result.update(_fields(profile, selected))
    if profile == 'prod':
        result['frontend_port'] = 5173  # No Vite listener in this topology.
    for field in ('backend_port', 'frontend_port'):
        try:
            result[field] = int(result[field])
            if not 1 <= result[field] <= 65535:
                raise ValueError
        except (ValueError, TypeError):
            raise LauncherError('Port 1 ile 65535 arasında olmalıdır.') from None
    for field in ('tls_cert_file', 'tls_key_file'):
        if not result[field]:
            continue
        path = Path(result[field]).expanduser()
        if not path.is_absolute():
            path = Path(values['source_root']) / 'backend' / path
        result[field] = str(path.absolute())
    return result


def effective_connection(values):
    return _connection(values, _selected(values))


def _django_environment(settings):
    # process.environment merges the parent environment back into every child.
    # Keep migrations, the admin helper, the server and workers on the same venv.
    settings.update({key: value for key, value in toolchain.MANAGED_RUNTIME_ENVIRONMENT.items()
                     if key.startswith('PYTHON')})
    # Do not pass retired service credentials through a selected profile or the host.
    settings.update(process.retired_teamcenter_environment())
    if not (settings.get('DOORS_EXECUTABLE') or settings.get('DOORS_DATABASE')):
        settings.setdefault('DOORS_USERNAME', '')
        settings.setdefault('DOORS_PASSWORD', '')
    settings['LOG_LEVEL'] = (settings.get('LOG_LEVEL') or 'INFO').strip().upper()


def _configuration(root, values, connection, selected):
    home = profiles.installation_home()
    name = values['profile']
    legacy = home / 'config' / (name + '.env')
    stored = profiles.read_environment(legacy) if legacy.is_file() else {}
    stored.pop(profiles.RETIRED_JIRA_KEY, None)
    profile = {**connection, 'name': name, 'source_root': str(root),
               'installation_home': str(home), 'asset_set': 'default'}
    base = profiles._configuration(profile)
    base['DATABASE_URL'] = _sqlite_url(Path(base['DATABASE_URL'][len('sqlite:///'):]))
    # Saved settings provide continuity for installed profiles. An explicit
    # source is authoritative and never inherits old optional integrations.
    fallback = stored if not values.get('env_file') else {
        key: stored[key] for key in ('DATABASE_URL', 'PRIVATE_MEDIA_ROOT', 'CACHE_DIRECTORY',
                                    'STATIC_ROOT', 'MEDIA_ROOT',
                                    'CUSTOM_TEMPLATE_DIR') if key in stored}
    settings = {**base, **fallback, **selected}
    if values.get('data_dir') and not _storage_locked(selected):
        folder = Path(values['data_dir'])
        if not folder.is_absolute() or folder == folder.parent or '..' in folder.parts:
            raise LauncherError('Veri klasörü için tam bir yerel klasör yolu seçin.')
        require_local_ntfs(folder / 'db.sqlite3')
        require_unlinked(folder / 'private_media')
        if name == 'prod' and folder.is_relative_to(root):
            raise LauncherError('Prod veri klasörünü kaynak klasörü dışında seçin.')
        if any(folder.is_relative_to(home / path) for path in
               ('config', 'backups', 'reset-backups', 'recovery', 'tls', 'locks')):
            raise LauncherError('Veri klasörü Manager ayarları ve yedeklerinden ayrı olmalıdır.')
        settings.update(DATABASE_URL=_sqlite_url(folder / 'db.sqlite3'),
                        PRIVATE_MEDIA_ROOT=(folder / 'private_media').as_posix())
    if name == 'dev' and (transfer := transfer_selection(home)):
        original, private, database, media = transfer
        if (original == _sqlite_path(root / 'backend', settings['DATABASE_URL'])
                and private == (root / 'backend' / settings['PRIVATE_MEDIA_ROOT']).resolve()):
            require_unlinked(database)
            require_unlinked(media)
            if not database.is_file() or not media.is_dir():
                raise LauncherError('Local aktarımının seçili veri dosyaları bulunamadı.')
            settings.update(DATABASE_URL=_sqlite_url(database), PRIVATE_MEDIA_ROOT=str(media))
    return settings, base, stored


def _storage_locked(selected):
    return 'DATABASE_URL' in selected or 'PRIVATE_MEDIA_ROOT' in selected


def storage_paths(values):
    """Preview the same paths the worker will resolve, without creating storage."""
    root = Path(values['source_root'])
    selected = _selected(values)
    connection = _connection({'profile': values['profile']}, {})
    settings, _, _ = _configuration(root, values, connection, selected)
    return (_sqlite_path(root / 'backend', settings['DATABASE_URL']),
            (root / 'backend' / settings['PRIVATE_MEDIA_ROOT']).resolve(), _storage_locked(selected))


@dataclass(frozen=True)
class RunOptions:
    """Nonsecret resources reserved in click order until the worker tree exits."""
    ports: frozenset[int]
    database: Path
    media: Path
    doors: bool
    address: IPv4Address | None

    def overlapping_ports(self, other):
        if (self.address is not None and other.address is not None and self.address != other.address
                and not self.address.is_unspecified and not other.address.is_unspecified):
            return frozenset()
        return self.ports & other.ports


def run_options(values):
    root = Path(values['source_root'])
    selected = _selected(values)
    connection = _connection(values, selected)
    settings, _, _ = _configuration(root, values, connection, selected)
    ports = {connection['backend_port']}
    if values['profile'] == 'dev':
        ports.add(connection['frontend_port'])
    host = connection['host']
    try:
        address = IPv4Address('127.0.0.1' if host.casefold() == 'localhost' else host)
    except ValueError:
        address = None
    return RunOptions(frozenset(ports), _sqlite_path(root / 'backend', settings['DATABASE_URL']),
                      (root / 'backend' / settings['PRIVATE_MEDIA_ROOT']).resolve(),
                      any(settings[key].strip() for key in ('DOORS_EXECUTABLE', 'DOORS_DATABASE')), address)


def _settings(project, values, connection, selected):
    name = values['profile']
    settings, base, stored = _configuration(project.root, values, connection, selected)
    if values.get('exclude_doors'):
        # Disable both submission and consumption, including inherited credentials.
        settings.update(DOORS_EXECUTABLE='', DOORS_DATABASE='', DOORS_USERNAME='', DOORS_PASSWORD='')
    host, port = connection['host'], connection['backend_port']
    # File values cannot turn a production launch into a development process.
    settings.update(AWCENTER_DEPLOYMENT_MODE=base['AWCENTER_DEPLOYMENT_MODE'],
                    IPV4_ADDRESS=host, PORT=str(port), DEV_FRONTEND_PORT=str(connection['frontend_port']))
    for key in (*profiles.IGNORED_RUNTIME_KEYS, 'DEBUG', 'DEV_BACKEND_PORT', 'AWCENTER_USERNAME', 'AWCENTER_PASSWORD',
                'CACHE_URL', 'AWCENTER_HOST', 'DB_OLD_URL', 'AWCENTER_NOTIFICATION_READY_FILE',
                'AWCENTER_TLS_CERT_FILE', 'AWCENTER_TLS_KEY_FILE', 'AWCENTER_VITE_DEV_SERVER'):
        settings.pop(key, None)
    database = _sqlite_path(project.backend, settings['DATABASE_URL'], reject_links='reset_target' in values)
    if name == 'prod':
        for key, directory in (('CACHE_DIRECTORY', 'cache'), ('STATIC_ROOT', 'staticfiles'), ('MEDIA_ROOT', 'media')):
            if key not in selected and (not stored.get(key) or stored.get(key) == base[key]):
                settings[key] = (database.parent / directory).as_posix()
    # Pass the resolved settings directly and never re-read the checkout dotenv.
    settings.update(DATABASE_URL=_sqlite_url(database),
                    AWCENTER_ENV_FILE=os.devnull, DJANGO_SETTINGS_MODULE='awcenter.settings',
                    AWCENTER_MANAGED_PYTHON=str(project.python))
    _django_environment(settings)
    return settings, database, stored


def _identity(project, home, database, settings, stored):
    if all(settings.get(key) for key in IDENTITY_KEYS):
        return
    identity = _database_identity(database)
    with installation_lock(home, wait_seconds=5):
        known = _read_keys(home, identity)
        if stored.get('DATABASE_URL') and _sqlite_path(project.backend, stored['DATABASE_URL']) == database:
            known.update({key: stored[key] for key in IDENTITY_KEYS if stored.get(key)})
        for key in IDENTITY_KEYS:
            if not settings.get(key) and known.get(key):
                settings[key] = known[key]
        missing = [key for key in IDENTITY_KEYS if not settings.get(key)]
        if not missing:
            return
        if 'SECRET_KEY' in missing and database.exists():
            raise LauncherError('Mevcut veritabanının SECRET_KEY değerini içeren .env dosyasını seçin.')
        for key in missing:
            settings[key] = (secrets.token_urlsafe(64) if key == 'SECRET_KEY' else
                             base64.urlsafe_b64encode(secrets.token_bytes(32)).decode('ascii'))
        path = _identity_file(home, identity)
        private_directory(path.parent)
        write = profiles._write_replace if path.exists() else profiles._write_new
        write(path, profiles._environment_content({key: settings[key] for key in IDENTITY_KEYS}))


def _command(command, cwd, settings, label, *, payload=None, timeout=180, failure=None, safe_boundary=False):
    outcome = process.controlled_run([str(item) for item in command], cwd=cwd,
                env=process.environment(settings), input=payload, text=True, encoding='utf-8', errors='replace',
                capture_output=True, timeout=timeout, safe_boundary=safe_boundary)
    if outcome.returncode:
        detail = failure(outcome) if failure else ''
        raise LauncherError(label + (' ' + detail if detail else ''))
    return outcome


def _django(project, settings, args, *, timeout=180):
    from .profile_diagnostics import django_failure, migration_failure
    role = process.non_notification_environment()
    if args == ['check', '--deploy']:
        # The transport and TLS flags are validatable without the SMTP login.
        role.pop('AWCENTER_MAIL_TRANSPORT')
    env = {**settings, **role}
    command = [project.python, project.manage_py]
    def failure(outcome):
        if args == ['migrate', '--check']:
            plan = process.controlled_run([str(item) for item in [*command, 'showmigrations', '--plan']],
                       cwd=project.backend, env=process.environment(env), capture_output=True,
                       text=True, encoding='utf-8', errors='replace', timeout=timeout)
            pending = re.findall(r'^\[ \]\s+([A-Za-z][\w]*\.\d{4}_[A-Za-z0-9_]+)\s*$', plan.stdout, re.M)
            if pending:
                return 'Bekleyen migration: ' + ', '.join(pending)
        if args[0] == 'migrate':
            return migration_failure(outcome, settings)
        return django_failure(args[0], outcome.stderr, settings)
    _command([*command, *args], project.backend, env, f'Django komutu başarısız: {" ".join(args)}.',
             timeout=timeout, failure=failure, safe_boundary=args == ['migrate', '--noinput'])


def _check_orphan_journals(database):
    journals = [path.name for suffix in ('-wal', '-shm', '-journal')
                if (path := database.with_name(database.name + suffix)).exists()]
    if journals:
        raise LauncherError(f'SQLite günlük dosyaları mevcut ancak {database.name} eksik. '
                            f'Eski verileri kurtarmak için eşleşen ana dosyayı ve günlükleri birlikte inceleyin. '
                            f'Yeni kurulum seçildiyse profil dururken bu günlükleri ayrı bir yedek klasörüne '
                            f'taşıdıktan sonra Çalıştır’a basın. Klasör: {database.parent}. Dosyalar: {", ".join(journals)}')


def _first_database(project, database, settings, ask, notify, profile=None):
    if database.exists():
        if not database.is_file():
            raise LauncherError('Veritabanı yolu normal bir dosya olmalıdır.')
        return
    _check_orphan_journals(database)
    _initialize_database(project, database, settings, ask, notify, profile)


def _initialize_database(project, database, settings, ask, notify, profile, *, reset=None):
    credentials = ask()
    if not credentials:
        raise process.OperationCancelled('İlk yönetici oluşturma iptal edildi.')
    database.parent.mkdir(parents=True, exist_ok=True)
    # Publish only a fully migrated database with its first administrator.
    # A sibling temp directory keeps the atomic link on the same filesystem.
    with tempfile.TemporaryDirectory(prefix='.awcenter-init-', dir=database.parent) as temp:
        stage = Path(temp) / 'db.sqlite3'
        create_database_file(stage, profile['name'] if profile else None)
        env = {**settings, 'DATABASE_URL': _sqlite_url(stage)}
        if reset is not None:
            env['PRIVATE_MEDIA_ROOT'] = (stage.parent / 'private_media').as_posix()
        # The temporary database has its own state root until publication.
        for key in ('CACHE_DIRECTORY', 'MEDIA_ROOT', 'STATIC_ROOT'):
            env[key] = ''
        notify('phase', 'Yeni SQLite veritabanı hazırlanıyor.')
        _django(project, env, ['migrate', '--noinput'], timeout=1800)
        from scripts.launcher.installation_probe import ADMIN_INPUT_ERRORS
        def rejection(outcome):
            try:
                code = json.loads(outcome.stdout).get('code')
            except (ValueError, AttributeError):
                return ''
            return ADMIN_INPUT_ERRORS.get(code, ('', 'Kullanıcı adı ve parolayı kontrol edin.'))[1]
        _command([project.python, '-m', 'scripts.launcher.installation_probe', 'initial-admin-json'],
                 project.root, {**env, **process.non_notification_environment()},
                 'İlk yönetici oluşturulamadı.', failure=rejection,
                 payload=json.dumps({'username': credentials[0], 'password': credentials[1]}))
        process.check_cancelled()
        if reset is not None:
            from .database_repair import publish_reset
            publish_reset(stage, reset, profile)
            notify('phase', f'Veritabanı sıfırlandı. Profili çalıştırabilirsiniz. Yedek: {reset.backup}')
            return
        if profile:
            record_fresh_database(profile, database, stage)
        try:
            os.link(stage, database)
        except FileExistsError:
            raise LauncherError('Başka bir işlem veritabanını oluşturdu. Yeniden başlatın.') from None


def _migrate_existing_database(project, profile, database, settings, notify, ask, *, repair=False):
    from scripts.launcher.installation import backend_inspection

    media = project.backend / settings['PRIVATE_MEDIA_ROOT']
    try:
        require_unlinked(media)
    except LauncherError:
        raise LauncherError('Özel dosya yolu bir bağlantı içeriyor. PRIVATE_MEDIA_ROOT için bağlantısız yerel bir klasör seçin.') from None
    media = media.resolve()
    inspection_env = {**settings, **process.non_notification_environment(), 'AWCENTER_MANAGER_SCHEMA_CHECK': '1'}
    inspection = None
    rehearsed = None

    def inspect():
        nonlocal inspection
        inspection = backend_inspection(project, profile, configuration=inspection_env)
        if inspection['schema'] == 'error':
            failures = {item.get('name') for item in inspection.get('diagnostics', [])}
            if 'backend' in failures:
                raise MigrationCommandError('Django başlatılamadı. Seçili Python ortamını, paketleri ve .env ayarlarını kontrol edin.')
            if 'database' in failures:
                raise MigrationCommandError('SQLite okunamadı. Veri yolunu ve izinleri kontrol edip açık bağlantıları kapatın.')
            if 'schema_columns' not in failures:
                raise MigrationCommandError('Django şema denetiminden sonuç alınamadı. Python ortamını ve proje sürümünü kontrol edin.')
        return inspection

    def cancelled():
        process.check_cancelled()
        return False

    def recovery_root():
        root = Path(profile['installation_home']) / 'recovery' / profile['name']
        if database.is_relative_to(root.parent) or root.is_relative_to(media) or media.is_relative_to(root):
            raise MigrationCommandError('Kurtarma klasörü veritabanı ve özel dosya alanından ayrı olmalıdır.')
        return root

    def maintenance_check():
        from .database_repair import check_and_recover
        from scripts.launcher.resource_locks import discard_idle_windows_locks
        discard_idle_windows_locks(Path(profile['installation_home']))
        check_and_recover(database, recovery_root(), notify, profile_name=profile['name'])

    def recover_schema(state, check):
        from .database_repair import handle_schema_mismatch
        return handle_schema_mismatch(project, profile, database, media, recovery_root, state, notify, check)

    def rehearse_pending(snapshot, inventory, check):
        nonlocal rehearsed
        from .database_repair import rehearse_migrations
        rehearse_migrations(project, private_directory(recovery_root()), snapshot, inventory, check)
        check()
        rehearsed = snapshot

    def confirm():
        if inspection['schema'] == 'missing':
            return  # Empty database initialization has no prior state to upgrade.
        if rehearsed is None:
            raise LauncherError('Migration provası doğrulanamadı. Güncelleme durduruldu.')
        count = len(inspection['migration_plan']['pending'])
        notify('phase', f'Kopyada {count} migration başarıyla denendi. Doğrulanan yedek: {rehearsed}')
        prompt = {'profile': profile['name'], 'database': str(database), 'backup': str(rehearsed), 'count': count}
        if ask(migration=prompt) is not True:
            notify('phase', 'Güncelleme iptal edildi. Asıl veritabanına migration uygulanmadı.')
            raise process.OperationCancelled()
        process.check_cancelled()

    def migrate():
        try:
            _django(project, settings, ['migrate', '--noinput'], timeout=1800)
        except process.OperationCancelled:
            raise
        except LauncherError as error:
            raise MigrationCommandError(f'Veritabanı güncellenemedi. {error}', code='django') from None

    def restore_failed(snapshot, receipt):
        from .database_repair import restore_failed_migration
        if snapshot != rehearsed:
            raise MigrationCommandError('Yedek ile prova klasörü eşleşmiyor.')
        notify('phase', 'Güncelleme başarısız. Otomatik geri yükleme için yedek ve veri yolları doğrulanıyor.')
        restore_failed_migration(database, media, snapshot, receipt, profile_name=profile['name'])

    def postcheck():
        try:
            _django(project, settings, ['migrate', '--check'])
        except process.OperationCancelled:
            raise
        except LauncherError as error:
            raise MigrationCommandError(f'Son migration kontrolü başarısız. {error}', code='django') from None

    notify('phase', 'Veritabanı migration durumu denetleniyor.')
    result = run_backed_up_migrations(
        project, profile, inspect, migrate, postcheck,
        lambda message: notify('phase', message),
        storage=(database, media), cancelled=cancelled, timeout=1800,
        maintenance_check=maintenance_check if repair else None,
        rehearse_pending=rehearse_pending, before_migrate=confirm, restore_failed=restore_failed, upgrade_pending=repair,
        recover_schema=recover_schema if repair else None,
    )
    if repair and result['status'] == 'verified':
        notify('phase', 'Veritabanı ve migration denetimi tamamlandı. Profili çalıştırabilirsiniz.')


def _build_frontend(project, notify):
    from .profile_diagnostics import frontend_build_failure
    from .profile_resources import node_environment

    notify('phase', 'Frontend derleniyor.')
    with process.frontend_environment(True), process_environment(node_environment()):
        _command([*process.npm_command(), 'run', 'build'], project.frontend, {},
                 'Frontend derlemesi başarısız.', timeout=1800,
                 failure=lambda outcome: frontend_build_failure(project.frontend, outcome))


def _gates(project, values, settings, notify):
    # A source ZIP has no built UI. Publish missing files once, independently
    # of the operator's optional checks on subsequent starts.
    if values.get('profile') == 'prod':
        build = not (project.frontend / 'dist/index.html').is_file()
        if build:
            require_unlinked(project.frontend / 'dist')
            _build_frontend(project, notify)
        if build or not (Path(settings['STATIC_ROOT']) / 'assets').is_dir():
            values = {**values, 'collectstatic': True}
    for field, args in (
        ('deploy_check', ['check', '--deploy']), ('migration_check', ['migrate', '--check']),
        ('collectstatic', ['collectstatic', '--noinput']), ('verify_frontend', ['verify_frontend_artifact']),
    ):
        if values.get(field, False):
            notify('phase', ' '.join(args))
            _django(project, settings, args)


def _startup_diagnostic(project, web, local):
    """On child exit only, recover a missing import without exposing stderr."""
    from .profile_diagnostics import django_failure
    code = 'import django; django.setup()' if local else 'import uvicorn, django; django.setup()'
    try:
        probe = process.controlled_run([str(project.python), '-c', code], cwd=project.backend,
                env=process.environment(web), text=True, encoding='utf-8', errors='replace',
                capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return ''
    return django_failure('startup', probe.stderr, web)


def _ready(children, origin, certificate, frontend, heartbeats, diagnose):
    deadline = time.monotonic() + 90
    names = (['Django', 'Vite'] if frontend else ['HTTPS sunucusu']) + ['İş worker', 'Bildirim worker', 'Temizlik worker']
    pending = []
    while time.monotonic() < deadline:
        process.check_cancelled()
        for label, child in zip(names, children):
            if child.poll() is not None:
                remedy = ('Kaynaklar sekmesinde frontend bağımlılıklarını kontrol edin.' if label == 'Vite' else
                          diagnose() or 'Kaynaklar sekmesinde Python paketlerini ve seçili .env ayarlarını kontrol edin.')
                raise LauncherError(f'{label} başlangıç sırasında kapandı (kod {child.returncode}). {remedy}')
        pending = [label for name, label in zip(('job', 'notification', 'cleanup'), names[-3:])
                   if not worker_has_startup_marker(heartbeats, name)]
        if not probe_http(origin + '/health/live/', certificate):
            pending.append(names[0])
        if frontend and not probe_http(frontend + '/app/'):
            pending.append('Vite')
        if not pending:
            return
        time.sleep(0.25)
    raise LauncherError('Başlatma süresinde yanıt vermeyen bileşenler: ' + ', '.join(pending))


def _serve(project, values, connection, settings, notify):
    from .profile_resources import node_environment

    local = values['profile'] == 'dev'
    host, port = connection['host'], connection['backend_port']
    frontend_port = connection['frontend_port']
    reload = values.get('live_reload', True)
    browser_host = '127.0.0.1' if host == '0.0.0.0' else host
    frontend = runtime.public_url(host, frontend_port) if local else None
    certificate = None if local else connection['tls_cert_file']
    origin = runtime.public_url(host, port) if local else runtime.production_url(browser_host, port)
    web = {**settings, **process.non_notification_environment()}
    web['AWCENTER_VITE_DEV_SERVER'] = '1' if local else '0'
    node = node_environment() if local else {}
    vite = project.frontend / 'node_modules' / 'vite' / 'bin' / 'vite.js'
    if local and not vite.is_file():
        raise LauncherError('Vite giriş dosyası eksik. Kaynaklar sekmesinden frontend bağımlılıklarını kurun.')
    with tempfile.TemporaryDirectory(prefix='awcenter-workers-') as temp, process.server_console():
        heartbeats = Path(temp)
        with process.starting_processes() as children:
            if local:
                command = [project.python, project.manage_py, 'runserver', f'{host}:{port}']
                if not reload:
                    command.append('--noreload')
                children.append(process.start(command, project.backend, extra_env=web))
                with process.frontend_environment(True), process_environment(node):
                    children.append(process.start([node['AWCENTER_MANAGED_NODE'], vite, '--host', host,
                                                   '--port', str(frontend_port), '--strictPort'], project.frontend,
                            extra_env={'VITE_API_URL': origin, 'AWCENTER_VITE_RELOAD': '1' if reload else '0',
                                       'AWCENTER_MANAGED_PYTHON': str(project.python)}))
            else:
                children.append(runtime.start_production_backend(project, host, port, Path(certificate),
                                Path(connection['tls_key_file']), web))
            children.extend(start_job_workers(project, settings, include_doors_if_enabled=not values.get('exclude_doors'),
                                               heartbeat_dir=heartbeats, protect_credentials=True,
                                               isolate_integrations=True))
            _ready(children, origin, certificate, frontend, heartbeats, lambda: _startup_diagnostic(project, web, local))
            notify('ready', (frontend or origin) + '/app/')
            # Report application readiness separately from process startup.
            # A temporary failure is informational and never restarts a process.
            next_check = 0
            previous = None

            def report_health():
                nonlocal next_check, previous
                if time.monotonic() < next_check:
                    return
                next_check = time.monotonic() + 10
                details = []
                ok = probe_http(origin + '/health/ready/', certificate, diagnostic=details.append)
                if frontend:
                    vite_ok = probe_http(frontend + '/app/',
                                         diagnostic=lambda message: details.append('Vite: ' + message))
                    ok = ok and vite_ok
                message = ('Süreçler çalışıyor. Veritabanı, önbellek ve frontend hazır.' if ok else
                           'Süreçler çalışıyor. Hizmet hazır değil. ' + ' '.join(details))
                if message != previous:
                    notify('health', 'ready' if ok else 'degraded')
                    notify('phase', message)
                    previous = message

            process.supervise(children, health=report_health)


def _prepare_tls(project, connection, notify):
    import ssl

    cert, key = (Path(connection[field]) for field in ('tls_cert_file', 'tls_key_file'))
    default = profiles.installation_home() / 'tls' / 'prod'
    if (cert == default / 'server.crt' and key == default / 'server.key'
            and not cert.exists() and not key.exists()):
        notify('phase', 'İlk açılış için kendinden imzalı TLS sertifikası oluşturuluyor.')
        _create_tls(project, connection, replace=False)
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key, password=lambda: '')
    except (OSError, ValueError):
        raise LauncherError('TLS dosyalarını seçin veya profil için bir sertifika oluşturun.') from None


def _create_tls(project, connection, *, replace=True):
    cert, key = (Path(connection[field]) for field in ('tls_cert_file', 'tls_key_file'))
    helper = Path(runtime.__file__).with_name('cert_pair.py')
    with process.frontend_environment(True):
        result = _command([project.python, '-I', helper, connection['host']], project.root, {},
                          'TLS sertifikası oluşturulamadı. Python bağımlılıklarını kontrol edin.')
    pem, private_key = json.loads(result.stdout)
    with installation_lock(profiles.installation_home(), wait_seconds=5):
        for target in (cert, key):
            require_unlinked(target)
            if target.exists() and not target.is_file():
                raise LauncherError('TLS sertifikası ve özel anahtar için dosya yolları seçin.')
        if cert.resolve() == key.resolve() or (cert.exists() and key.exists() and cert.samefile(key)):
            raise LauncherError('Sertifika ve anahtar için iki farklı dosya yolu seçin.')
        for directory in {cert.parent, key.parent}:
            directory.mkdir(parents=True, exist_ok=True)
        _publish_tls_pair(cert, key, pem, private_key, replace=replace)
    return {'tls_cert_file': str(cert), 'tls_key_file': str(key)}


def _publish_tls_pair(cert, key, pem, private_key, *, replace=True):
    # Stage beside each destination so replacement also works across volumes.
    with tempfile.TemporaryDirectory(dir=cert.parent) as cert_stage, tempfile.TemporaryDirectory(dir=key.parent) as key_stage:
        staged_cert, staged_key = Path(cert_stage) / 'server.crt', Path(key_stage) / 'server.key'
        profiles._write_new(staged_cert, pem)
        profiles._write_new(staged_key, private_key)
        previous_cert = Path(cert_stage) / 'previous.crt'
        if replace and cert.exists():
            os.link(cert, previous_cert)
        publish = os.replace if replace else os.link
        publish(staged_cert, cert)
        try:
            publish(staged_key, key)
        except BaseException:
            if previous_cert.exists():
                os.replace(previous_cert, cert)
            else:
                cert.unlink()
            raise


def execute(action, values, notify, ask):
    if action == 'repair':
        with repair_profile_permissions(profiles.installation_home(), values['profile'],
                                        lambda message: notify('phase', message)):
            return _execute_profile(action, values, notify, ask)
    return _execute_profile(action, values, notify, ask)


def _execute_profile(action, values, notify, ask):
    from .profile_resources import selected_project

    project = selected_project(values)
    selected = _selected(values)
    connection = _connection(values, selected)
    if action in ('tls', 'run') and not connection['host']:
        raise LauncherError('IPv4 alanına sunucunun adresini girin veya .env içinde IPV4_ADDRESS belirtin.')
    if (action == 'tls' or action == 'run' and values['profile'] == 'prod') and not all(
            connection[field] for field in ('tls_cert_file', 'tls_key_file')):
        raise LauncherError('TLS_CERT_FILE ve TLS_KEY_FILE için dosya yolları belirtin.')
    if not project.python.is_file():
        raise LauncherError('Proje Python ortamı bulunamadı. Kaynaklar sekmesinden bağımlılıkları kurun.')
    if action == 'tls':
        return _create_tls(project, connection)
    if action not in ('build', 'run', 'repair', 'reset', 'transfer'):
        raise LauncherError('Geçersiz profil işlemi.')
    settings, database, stored = _settings(project, values, connection, selected)
    if action == 'transfer' and values['profile'] == 'dev':
        from .local_transfer import execute_transfer
        return execute_transfer(project, values, settings, database, notify, ask)
    if action == 'transfer':
        raise LauncherError('Kurtarma kopyası aktarımı yalnız Local profilinde kullanılabilir.')
    if action == 'build':
        _build_frontend(project, notify)
        _identity(project, profiles.installation_home(), database, settings, stored)
        notify('phase', 'Statik dosyalar yayınlanıyor.')
        _django(project, settings, ['collectstatic', '--noinput'])
        return
    if action == 'run':
        # The worker re-reads the environment after waiting for the profile lock.
        if 'run_storage' in values:
            media = (project.backend / settings['PRIVATE_MEDIA_ROOT']).resolve()
            if values['run_storage'] != [str(database), str(media)]:
                raise LauncherError('Başlatma sırasında veri yolları değişti. Yolları kontrol edip yeniden çalıştırın.')
        runtime.require_port(connection['host'], connection['backend_port'])
        if values['profile'] == 'prod':
            _prepare_tls(project, connection, notify)
    if action == 'run' and values['profile'] == 'dev':
        if connection['backend_port'] == connection['frontend_port']:
            raise LauncherError('Backend ve frontend portları farklı olmalıdır.')
        runtime.require_port(connection['host'], connection['frontend_port'])
    if action == 'repair' and not database.is_file():
        _check_orphan_journals(database)
        raise LauncherError('SQLite veritabanı bulunamadı. Yeni kurulum ve ilk yönetici hesabı için Çalıştır’a basın.')
    if action == 'repair':
        from .database_repair import inspect_schema_snapshot
        media = project.backend / settings['PRIVATE_MEDIA_ROOT']
        if inspect_schema_snapshot(project.root, database, media, notify):
            return
    if action == 'reset':
        if not database.is_file():
            raise LauncherError('Veritabanı bulunamadı. İlk kurulum için Çalıştır’a basın.')
        require_local_ntfs(database)
        if (values.get('reset_target') != str(database)
                or any(database.is_relative_to(profiles.installation_home() / name)
                       for name in ('backups', 'reset-backups', 'recovery', 'config'))):
            raise LauncherError('Seçilen veritabanı yolu değişti. Profili yeniden açın.')
    claim_storage(project, values['profile'], database, settings['PRIVATE_MEDIA_ROOT'])
    home = profiles.installation_home()
    _identity(project, home, database, settings, stored)
    migration_profile = {'name': values['profile'], 'installation_home': str(home),
                         'source_root': str(project.root)}
    if action == 'reset':
        from .database_repair import prepare_reset
        media = (project.backend / settings['PRIVATE_MEDIA_ROOT']).resolve()
        backup = prepare_reset(database, migration_profile, media, notify, ask)
        return _initialize_database(project, database, settings, ask, notify, migration_profile, reset=backup)
    if action == 'repair' or values.get('migrate_on_start') is True and database.is_file():
        if values.get('env_file'):
            migration_profile['env_file'] = str(Path(values['env_file']).expanduser().absolute())
        elif stored:
            migration_profile['env_file'] = str(home / 'config' / (values['profile'] + '.env'))
        if action == 'repair':
            return _migrate_existing_database(project, migration_profile, database, settings, notify, ask, repair=True)
        _migrate_existing_database(project, migration_profile, database, settings, notify, ask)
    else:
        if database.exists() and has_unresolved_migration(migration_profile, database):
            raise LauncherError('Önceki migration tamamlanamadı. “Veritabanını denetle ve onar” düğmesini kullanın.')
        _first_database(project, database, settings, ask, notify, migration_profile)
    if values['profile'] == 'prod':
        _gates(project, values, settings, notify)
    _serve(project, values, connection, settings, notify)
