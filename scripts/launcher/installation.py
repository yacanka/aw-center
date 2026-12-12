"""Managed first-install and foreground lifecycle orchestration.

Existing setup/dev/prod retain their conservative contracts. Only explicit
provisioning creates profiles, prepares dependencies or initializes a database.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path

from . import runtime
from .installation_dependencies import capture, dependency_checks, install_dependencies
from .installation_profiles import (
    installation_home, inspect_profile, load_profile, profile_environment,
    provision_profile, read_profile_environment,
)
from .installation_readiness import wait_until_ready
from .installation_sources import SourceSettings, _https_url
from .installation_state import (installation_lock, load_sources, private_directory,
                                 process_environment, runtime_session, save_report, save_sources)
from .model import LauncherError, Project, Scope
from .process import controlled_run, environment, non_notification_environment
from .toolchain import ensure_toolchain, inspect_toolchain
from .validation_policy import require_validation_policy


def require_windows() -> None:
    if os.name != "nt" or platform.machine().casefold() not in {"amd64", "x86_64"}:
        raise LauncherError("Kurulum yardımcısı yalnız Windows x64 destekler. Diğer platformlarda mevcut launcher komutlarını kullanın.")


def source_settings(args, project: Project | None = None) -> SourceSettings:
    """Resolve CLI defaults or isolate explicit desktop form choices from them."""
    use_saved = getattr(args, "use_saved_sources", True)
    saved = load_sources(installation_home()) if use_saved and os.environ.get("LOCALAPPDATA") else {}
    repository = (getattr(args, "repository", None)
                  or (os.environ.get("AWCENTER_PACKAGE_REPOSITORY") if use_saved else None)
                  or saved.get("repository"))
    offline = (getattr(args, "offline_dir", None)
               or (os.environ.get("AWCENTER_OFFLINE_DIR") if use_saved else None)
               or saved.get("offline_dir"))
    if not offline and (Path.cwd() / "install-manifest.json").is_file():
        offline = Path.cwd()
    if not offline and project and (project.root.parent / "install-manifest.json").is_file():
        offline = project.root.parent
    python_index = getattr(args, "python_index_url", None) or saved.get("python_index_url")
    npm_registry = getattr(args, "npm_registry_url", None) or saved.get("npm_registry_url")
    for url in (python_index, npm_registry):
        if url:
            _https_url(url)
    if repository and "://" in str(repository):
        _https_url(str(repository))
    return SourceSettings(repository=repository, offline_dir=Path(offline) if offline else None,
                          runtime_dirs=getattr(args, 'runtime_dirs', ()), progress=getattr(args, 'progress', None),
                          mode=getattr(args, "source_mode", None) or saved.get("mode", "online"),
                          python_index_url=python_index, npm_registry_url=npm_registry,
                          ca_file=Path(getattr(args, "ca_file", None) or saved["ca_file"]) if getattr(args, "ca_file", None) or saved.get("ca_file") else None)


def backend_inspection(project: Project, profile: dict, *, startup_only=False, configuration=None) -> dict:
    """Read a bounded, declared JSON result; do not expose stderr or raw configuration."""
    if not project.python.is_file():
        return {"schema": "error", "admin_exists": None, "diagnostics": []}
    # Previously installed releases understand the same inspect command and
    # return the full compatible result when they do not recognize this hint.
    selected = profile_environment(profile) if configuration is None else configuration
    values = environment({**selected, "PYTHONDONTWRITEBYTECODE": "1",
                          "AWCENTER_MANAGER_STARTUP_INSPECTION": "1" if startup_only else "0"})
    try:
        result = controlled_run([str(project.python), "-m", "scripts.launcher.installation_probe", "inspect"],
                                cwd=project.root, env=values, text=True, capture_output=True,
                                check=False, timeout=30)
        if result.returncode or len(result.stdout) > 64 * 1024:
            raise ValueError
        content = json.loads(result.stdout)
        if not isinstance(content, dict) or content.get("schema") not in {"ready", "pending", "missing", "error"}:
            raise ValueError
        return content
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"schema": "error", "admin_exists": None, "diagnostics": []}


def _core_checks(project: Project, profile: dict, *, observed_backend=None, before_lock=False,
                 fail_invalid=False, managed_build=False, validation_policy='managed', progress=None) -> list[dict]:
    """Record one Django snapshot after the policy's package readiness checks."""
    developer = require_validation_policy(validation_policy, profile=profile['name']) == 'developer'
    checks = inspect_profile(project, profile)
    for check in checks:
        if check["status"] not in {"ready", "available"}:
            check["status"] = "blocked"
    if any(check["status"] == "blocked" for check in checks):
        return checks
    options = {'developer': True} if developer else {}
    if developer and profile['name'] == 'dev':
        options['use_local_packages'] = True
    packages = dependency_checks(project, verify=not before_lock, fail_invalid=fail_invalid, **options)
    checks.extend(packages)
    if before_lock or packages[0]['status'] != 'ready':
        return checks
    if progress is not None:
        progress('Veritabanı şeması ve yönetici kaydı denetleniyor')
    probe_options = {'startup_only': True} if developer and observed_backend is not None else {}
    backend = backend_inspection(project, profile, **probe_options)
    if observed_backend is not None:
        observed_backend.update(backend)
    state = backend["schema"]
    checks.append({"name": "database", "status": "ready" if state == "ready" else "blocked",
                   "detail": "Şema güncel." if state == "ready" else "Şema eksik veya doğrulanamadı; açık provision/migration işlemi gerekli."})
    checks.append({"name": "administrator", "status": "ready" if backend.get("admin_exists") else "missing",
                   "detail": "Aktif yönetici mevcut." if backend.get("admin_exists") else "İlk yönetici oluşturulmalı."})
    if profile["name"] == "prod":
        from .production_build import build_is_current
        if progress is not None and managed_build:
            progress('Üretim frontend çıktısı doğrulanıyor')
        if backend.get("frontend_build_ready") is False or (managed_build and not build_is_current(project, profile)):
            checks.append({"name": "frontend-build", "status": "missing",
                           "detail": "Üretim arayüzü için doğrulanmış derleme gerekli. AW Center’ı aç ile tamamlanabilir."})
    return checks


def doctor(project: Project, name: str) -> list[dict]:
    """Inspect only: no downloads, directory creation, repairs or migrations."""
    try:
        home = installation_home()
        profile = load_profile(project, name, home)
    except (LauncherError, OSError):
        return [{"name": "profile", "status": "blocked", "detail": "Profil eksik veya güvenli biçimde okunamıyor; provision çalıştırın."}]
    checks = inspect_toolchain(home, **_runtime_options(profile))
    for check in checks:
        if check["status"] != "ready":
            check["status"] = "blocked"
    if any(check["status"] == "blocked" for check in checks):
        checks.extend(inspect_profile(project, profile))  # Filesystem checks do not launch the installed Python.
        return checks
    checks.extend(_core_checks(project, profile))
    from .installation_features import inspect_features
    checks.extend(inspect_features(project, profile))
    return checks


def _django(project: Project, profile: dict, arguments: list[str], tool_env: dict) -> None:
    if arguments[:2] == ["check", "--deploy"]:
        role = runtime.deployment_tls_paths(profile.get("tls_cert_file"), profile.get("tls_key_file"))
    else:
        role = non_notification_environment()
    result = capture([project.python, project.manage_py, *arguments], project,
                     {**tool_env, **profile_environment(profile), **role})
    if result.returncode:
        raise LauncherError("Django kurulum kontrolü başarısız; yapılandırma değerleri ve komut çıktısı gizlendi.")


def _deployment_checks(project: Project, profile: dict, tool_env: dict) -> None:
    _django(project, profile, ["check", "--deploy", "--fail-level", "ERROR"], tool_env)
    _django(project, profile, ["collectstatic", "--clear", "--noinput"], tool_env)
    _django(project, profile, ["verify_frontend_artifact"], tool_env)
    from .production_build import record_deployment_checks
    record_deployment_checks(project, profile)


def _runtime_options(profile: dict) -> dict:
    return {field: Path(profile[field]) for field in ('python_executable', 'node_executable') if profile.get(field)}


def _initialize_schema(project: Project, profile: dict, args, tool_env: dict) -> None:
    if getattr(args, 'manager_ensure', False):
        from .installation_backup import run_backed_up_migrations
        from .process import OperationCancelled, check_cancelled
        database = Path(read_profile_environment(profile)['DATABASE_URL'].removeprefix('sqlite:///'))
        existing = database.exists()
        def confirm():
            if existing and getattr(args, 'migration_policy', 'automatic') == 'confirm':
                provider = getattr(args, 'migration_provider', None)
                if provider is None or provider() is not True:
                    raise OperationCancelled()
        def check_schema():
            _django(project, profile, ['migrate', '--check'], tool_env)
            _django(project, profile, ['check_project_registry'], tool_env)
        def cancelled():
            check_cancelled()
            return False
        run_backed_up_migrations(project, profile, lambda: backend_inspection(project, profile),
                                lambda: _django(project, profile, ['migrate', '--noinput'], tool_env),
                                check_schema, getattr(args, 'progress', None), before_migrate=confirm,
                                cancelled=cancelled)
        return
    state = backend_inspection(project, profile)
    if state["schema"] == "error":
        raise LauncherError("Backend yapılandırması veya veritabanı doğrulanamadı; migration uygulanmadı.")
    database = Path(read_profile_environment(profile)["DATABASE_URL"].removeprefix("sqlite:///"))
    fresh = not database.exists()
    if state["schema"] != "ready" and not fresh and not args.migrate:
        raise LauncherError("Mevcut veritabanı migration bekliyor. Yedeği doğrulayıp provision --migrate ile açıkça uygulayın.")
    if fresh or args.migrate:
        _django(project, profile, ["migrate", "--noinput"], tool_env)
    _django(project, profile, ["migrate", "--check"], tool_env)
    _django(project, profile, ["check_project_registry"], tool_env)


def _initial_admin(project: Project, profile: dict, args, tool_env: dict) -> None:
    if args.no_admin or backend_inspection(project, profile).get("admin_exists"):
        return
    from .installation_probe import ADMIN_INPUT_ERRORS
    provider = getattr(args, "admin_provider", None)
    command = [str(project.python), "-m", "scripts.launcher.installation_probe"]
    options = {"cwd": project.root, "env": environment({**tool_env, **profile_environment(profile)}),
               "check": False, "safe_boundary": True}
    if provider is None:
        if controlled_run([*command, "initial-admin"], **options).returncode:
            raise LauncherError("İlk yönetici oluşturulamadı; mevcut hesaplar değiştirilmedi.")
        return
    rejection = None
    while True:
        credentials = provider(rejection) if rejection else provider()
        if (not isinstance(credentials, dict) or set(credentials) != {"username", "password"}
                or any(not isinstance(value, str) or not value for value in credentials.values())):
            raise LauncherError("İlk yönetici bilgileri sağlanmadı; mevcut hesaplar değiştirilmedi.")
        result = controlled_run([*command, "initial-admin-json"], input=json.dumps(credentials),
                                text=True, capture_output=True, timeout=60, **options)
        del credentials
        if result.returncode == 0:
            if confirmed := getattr(args, "admin_confirmed", None):
                confirmed()
            return
        try:
            reply = json.loads(result.stdout or '')
        except ValueError:
            reply = None
        rejection = reply.get('code') if isinstance(reply, dict) and reply.get('status') == 'error' else None
        if not isinstance(rejection, str) or rejection not in ADMIN_INPUT_ERRORS:
            raise LauncherError("İlk yönetici hesabı kaydedilemedi.")


def _select_assets(project: Project, profile: dict, source: Path | None, requested: str | None) -> dict:
    """Import first, then explicitly rebind only model/template paths, preserving keys."""
    from .installation_bundle import verify_asset_source
    from .installation_features import import_asset_set
    from .installation_profiles import update_asset_set

    if source:
        manifest = verify_asset_source(Path(source))
        if requested and requested != manifest["asset_set"]:
            raise LauncherError("Seçilen asset-set ile onaylı kaynak kimliği uyuşmuyor.")
        import_asset_set(Path(source), Path(profile["installation_home"]))
        requested = manifest["asset_set"]
    elif requested and requested != profile["asset_set"]:
        existing = Path(profile["installation_home"]) / "assets" / "sets" / requested
        if verify_asset_source(existing)["asset_set"] != requested:
            raise LauncherError("Asset-set doğrulanamadı; profil değiştirilmedi.")
    if requested and requested != profile["asset_set"]:
        return update_asset_set(project, profile, requested)
    return profile


def _tls_preflight(project, values):
    """Check the external PEM identity with the launcher's own CPython 3.11."""
    import _ssl
    import ssl
    import time
    from .installation_profiles import TLSFileError
    from .installation_permissions import require_unlinked
    runtime.require_production_host(values.get('host') or '')
    paths = []
    for field in ('tls_cert_file', 'tls_key_file'):
        path = Path(values.get(field) or '')
        runtime.require_external_file(project, path, 'TLS')
        require_unlinked(path)
        paths.append(path)
    if paths[0] == paths[1]:
        raise LauncherError('TLS sertifikası ve özel anahtar ayrı dosyalar olmalı.')
    try:
        # CPython's OpenSSL decoder reads the first PEM leaf, as load_cert_chain does.
        certificate = _ssl._test_decode_cert(str(paths[0]))
        not_before = ssl.cert_time_to_seconds(certificate['notBefore'])
        not_after = ssl.cert_time_to_seconds(certificate['notAfter'])
    except (KeyError, OSError, OverflowError, ValueError):
        raise TLSFileError('tls_cert_file', 'invalid') from None
    if ('IP Address', values['host']) not in certificate.get('subjectAltName', ()):
        raise TLSFileError('tls_cert_file', 'san')
    now = time.time()
    if not_before > now or not_after <= now + 86400:
        raise TLSFileError('tls_cert_file', 'validity')

    def reject_password():
        # Match the production password=None policy, including empty-passphrase keys.
        raise ValueError('Encrypted TLS key')

    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(paths[0]), str(paths[1]), password=reject_password)
    except (OSError, ValueError):
        raise TLSFileError('tls_key_file', 'pair') from None


def provision(project: Project, args) -> list[dict]:
    require_windows()
    from .installation_permissions import require_local_ntfs
    require_local_ntfs(project.root)
    require_local_ntfs(installation_home())
    from .resource_locks import lifecycle_locks
    with lifecycle_locks(installation_home(), project, args.profile, write=True):
        return _provision(project, args)


def _provision(project: Project, args) -> list[dict]:
    require_windows()
    home = installation_home()
    settings = source_settings(args, project)
    bundle = None
    if settings.offline_dir and (settings.offline_dir / "install-manifest.json").is_file():
        from .installation_bundle import verify_install_bundle
        bundle = verify_install_bundle(project, settings.offline_dir)
    with installation_lock(home):
        def phase(label):
            progress = getattr(args, "progress", None)
            if progress is not None:
                progress(label)
            save_report(home, args.profile, [{"name": "provision", "status": "blocked",
                        "detail": f"Son başlatılan aşama henüz tamamlanmadı: {label}. İşlemi tekrar çalıştırabilirsiniz."}])

        phase("ön kontrol")
        options = {name: getattr(args, name, None) for name in (
            "host", "backend_port", "frontend_port", "tls_cert_file", "tls_key_file", "asset_set", "exclude_doors", "env_file", "port_modes")}
        if getattr(args, 'local_configuration', False) and args.profile == 'dev':
            options['local_configuration'] = True
        assets = getattr(args, "assets", None)
        if bundle and bundle.get("asset_set") and not assets:
            assets = settings.offline_dir / "assets" / bundle["asset_set"]
        if assets and not options["asset_set"]:
            from .installation_bundle import verify_asset_source
            options["asset_set"] = verify_asset_source(Path(assets))["asset_set"]
        existing_path = home / 'config' / (args.profile + '.profile.json')
        from .installation_permissions import require_unlinked
        require_unlinked(existing_path)
        existing = load_profile(project, args.profile, home) if existing_path.exists() else None
        if existing:
            profile_environment(existing)
        tls = existing or options
        if args.profile == 'prod':
            _tls_preflight(project, tls)
        phase("runtime hazırlığı")
        from .runtime_selection import tool_choices
        selected_tools = tool_choices(args, existing)
        from .installation_bundle import require_bundle_host_runtimes
        require_bundle_host_runtimes(project, settings, **selected_tools, probe_errors={
            name: getattr(args, name + '_probe_error', None) for name in ('python', 'node')})
        runtime_options = dict(selected_tools)
        if getattr(args, 'node_probe_deadline', None) is not None:
            runtime_options['node_probe_deadline'] = args.node_probe_deadline
        tool_env = ensure_toolchain(home, settings, **runtime_options)
        phase("kilitli bağımlılıklar")
        fast_manager = (getattr(args, 'manager_ensure', False) and
                        getattr(args, 'validation_policy', 'managed') == 'developer')
        local_packages = fast_manager and args.profile == 'dev'
        package_options = {'repair_packages': True, 'use_local_packages': True} if local_packages else {}
        if fast_manager and (local_packages or existing is not None):
            package_options['reuse_current_packages'] = True
        install_dependencies(project, settings, tool_env,
                             expected_python=Path(tool_env['AWCENTER_MANAGED_PYTHON']),
                             repair_venv=bool(getattr(args, 'manager_ensure', False) or
                                              getattr(args, 'manager_repair_venv', False)), **package_options)
        if args.profile == 'prod':
            phase("TLS sertifika ve IP doğrulaması")
            runtime.validate_tls_identity(project, Path(tls['tls_cert_file']), Path(tls['tls_key_file']), tls['host'])
        phase("özel profil")
        profile = provision_profile(project, args.profile, home, **options)
        profile_environment(profile)
        save_sources(home, settings)
        from .installation_profiles import update_python_runtime, update_node_runtime
        profile = update_python_runtime(project, profile, selected_tools.get('python_executable'))
        profile = update_node_runtime(project, profile, selected_tools.get('node_executable'))
        phase("veritabanı şeması")
        _initialize_schema(project, profile, args, tool_env)
        phase("ilk yönetici")
        _initial_admin(project, profile, args, tool_env)
        phase("ek araçlar ve varlıklar")
        profile = _select_assets(project, profile, assets, getattr(args, "asset_set", None))
        from .installation_features import install_features
        feature_options = {}
        if assets:
            feature_options["assets"] = assets
        if getattr(args, "feature_catalog", None):
            feature_options["feature_catalog"] = args.feature_catalog
        elif bundle and bundle.get("feature_catalog"):
            # The explicitly selected, verified release bundle is the authority.
            # Copy its declaration to private storage before the catalog reader
            # enforces owner-only permissions on subsequently consumed metadata.
            from .installation_permissions import secure_path
            directory = private_directory(home / "config", root=home)
            destination = directory / "bundle-features.catalog.json"
            if destination.exists():
                from .installation_permissions import require_private
                require_private(destination)
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
                temporary = Path(output.name)
                secure_path(temporary)
                output.write((settings.offline_dir / "feature-catalog.json").read_bytes())
            os.replace(temporary, destination)
            feature_options["feature_catalog"] = destination
        features = install_features(project, profile, settings, **feature_options)
        if profile["name"] == "prod":
            phase("production build ve deployment kontrolleri")
            from .installation_dependencies import _npm_command
            def build():
                result = capture([*_npm_command(tool_env), "run", "build", "--prefix", project.frontend], project, tool_env)
                if result.returncode:
                    raise LauncherError("Production frontend build başarısız; servis başlatılmadı.")
            def deploy():
                _deployment_checks(project, profile, tool_env)
            if getattr(args, "manager_ensure", False):
                from .production_build import prepare_build
                prepare_build(project, profile, tool_env, build, deploy, phase)
            else:
                build()
                deploy()
        check_options = {'validation_policy': 'developer'} if package_options else {}
        checks = _core_checks(project, profile, **check_options) + features
        save_report(home, profile["name"], checks)
        return checks


def _worker_ready(project: Project, directory: Path) -> bool:
    # The persistent monitor owns Django startup; polling never spawns Python.
    import math
    import time
    try:
        with (directory / 'worker-health.json').open(encoding='utf-8') as stream:
            receipt = json.loads(stream.read(4097))
        with (directory / 'job').open(encoding='utf-8') as stream:
            identity = stream.read(129).strip()
        checked, valid = receipt['checked_at'], receipt['valid_until']
        now = time.time()
        return (bool(identity) and len(identity) <= 128 and receipt['worker_id'] == identity
                and type(checked) in (int, float) and type(valid) in (int, float)
                and math.isfinite(checked) and math.isfinite(valid)
                and 0 <= now - checked <= 5 and now < valid)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return False


def start_profile(project: Project, name: str, *, on_ready=None, on_health=None,
                  validation_policy='managed', dev_schema_checked=False) -> None:
    require_validation_policy(validation_policy, profile=name)
    require_windows()
    from .resource_locks import lifecycle_locks
    profile = load_profile(project, name)
    home = Path(profile.get('installation_home', Path(profile['env_file']).parent.parent))
    from .installation_permissions import require_local_ntfs
    require_local_ntfs(project.root)
    require_local_ntfs(home)
    with lifecycle_locks(home, project, name):
        options = {'validation_policy': validation_policy} if validation_policy != 'managed' else {}
        if dev_schema_checked:
            options['dev_schema_checked'] = True
        _start_profile(project, name, on_ready=on_ready, on_health=on_health, **options)


def _start_profile(project: Project, name: str, *, on_ready=None, on_health=None,
                   validation_policy='managed', dev_schema_checked=False) -> None:
    developer = require_validation_policy(validation_policy, profile=name) == 'developer'
    require_windows()
    profile = load_profile(project, name)
    home = Path(profile.get("installation_home", Path(profile["env_file"]).parent.parent))
    def progress(message):
        if on_health is not None:
            on_health({'type': 'phase', 'message': message})
    progress('Başlatma: geliştirici hızlı runtime kontrolü' if developer else 'Başlatma: Python ve Node bütünlüğü doğrulanıyor')
    from .toolchain import toolchain_environment
    from .installation_features import feature_environment
    options = {'verify': False} if developer else {}
    tools = toolchain_environment(home, **_runtime_options(profile), **options)
    progress('Başlatma: profil ve ek araç ayarları okunuyor')
    with process_environment(tools):
        selected = profile_environment(profile)
        pointers = {key: selected[key] for key in ("AWCENTER_ENV_FILE", "DJANGO_SETTINGS_MODULE") if key in selected}
        values = {**tools, **pointers, **feature_environment(project, profile, **options)}
    with process_environment(values), runtime_session(profile) as directory:
        if name == "dev" and not (developer and dev_schema_checked):
            # A Manager fast start has already checked the live SQLite migration
            # graph under this same lease. Standalone starts check it here.
            progress('Başlatma: veritabanı şeması doğrulanıyor')
            _django(project, profile, ["migrate", "--check"], {})
        def ready(processes):
            from .process import start
            processes.append(start([project.python, project.manage_py, 'check_job_worker_health',
                                    '--worker-id-file', directory / 'job', '--watch',
                                    '--status-file', directory / 'worker-health.json'],
                                   project.backend, extra_env=non_notification_environment()))
            wait_until_ready(processes, profile, directory,
                             worker_check=lambda: _worker_ready(project, directory), progress=progress)
            from .resource_locks import downgrade_runtime_claims
            downgrade_runtime_claims()
            if on_ready is not None:
                on_ready(profile)
        options = {"migrate": False, "exclude_doors": profile.get("exclude_doors", False),
                   "ready": ready, "worker_heartbeat_dir": directory, "protect_credentials": True}
        if on_health is not None:
            from .installation_readiness import HealthMonitor, healthy
            options['health'] = HealthMonitor(lambda: healthy(profile, lambda: _worker_ready(project, directory)), on_health)
        progress('Başlatma: web ve worker süreçleri açılıyor')
        from .process import server_console
        with server_console():
            if name == "dev":
                runtime.dev(project, Scope(), host=profile["host"], backend_port=profile["backend_port"],
                            frontend_port=profile["frontend_port"], no_backend_reload=False, **options)
            else:
                runtime.prod(project, host=profile["host"], port=profile["backend_port"],
                             env_file=Path(profile["env_file"]), certificate_file=Path(profile["tls_cert_file"]),
                             private_key_file=Path(profile["tls_key_file"]), **options)
