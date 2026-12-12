"""Verified Manager media; full bundles include a pinned, isolated toolchain."""
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import tempfile

from scripts.launcher.installation_bundle import _json_object, _verify_inventory, install_inventory
from scripts.launcher.installation_permissions import require_unlinked
from scripts.launcher.model import LauncherError
from .payload import SOURCE_MANIFEST, _validate_manifest, verify_source_payload

MANIFEST = 'manager-manifest.json'


def distribution_source(directory, inventory):
    """Read the build-time source inventory in current or older media."""
    if not (directory / SOURCE_MANIFEST).is_file():
        return verify_source_payload(directory / 'source')
    manifest = _json_object(directory / SOURCE_MANIFEST)
    packaged = {entry['path']: entry for entry in inventory}
    if any(packaged.get(entry['path']) != entry for entry in _validate_manifest(manifest)):
        raise LauncherError('Dağıtılan uygulama kaynağı eksik veya değiştirilmiş.')
    return manifest


def seal_distribution(directory: Path, *, complete=False, host_runtimes=None) -> dict:
    inventory = install_inventory(directory, exclude=(MANIFEST,), source_state=True)
    source = distribution_source(directory, inventory)
    manifest = {'format_version': 2, 'target': 'windows-x64', 'python': '3.11',
                'complete': complete, 'source_fingerprint': source['fingerprint'],
                'artifacts': inventory}
    if host_runtimes is not None:
        manifest['offline_start'] = True
    if host_runtimes:
        manifest['host_runtimes'] = host_runtimes
    (directory / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return verify_distribution(directory)


def verify_distribution(directory: Path) -> dict:
    directory = Path(directory).absolute()
    require_unlinked(directory / MANIFEST)
    manifest = _json_object(directory / MANIFEST)
    if (manifest.get('format_version') not in {1, 2} or manifest.get('target') != 'windows-x64'
            or manifest.get('python') != '3.11'):
        raise LauncherError('Manager dağıtım manifest’i uyumsuz.')
    _verify_inventory(directory, manifest.get('artifacts'), exclude=(MANIFEST,), source_state=True)
    if not (directory / 'AWCenterManager.exe').is_file() or not (directory / '_internal').is_dir():
        raise LauncherError('Manager EXE veya gömülü runtime eksik.')
    source = distribution_source(directory, manifest['artifacts'])
    if source['fingerprint'] != manifest.get('source_fingerprint'):
        raise LauncherError('Manager ve dağıtılan kaynak kimlikleri uyuşmuyor.')
    return manifest


def copy_manager(distribution: Path, destination: Path) -> None:
    manifest = verify_distribution(distribution)
    source = destination if (destination / SOURCE_MANIFEST).is_file() else destination / 'source'
    if verify_source_payload(source)['fingerprint'] != manifest['source_fingerprint']:
        raise LauncherError('Aynı sürümden üretilmiş Windows Manager paketi seçin.')
    for name in ('AWCenterManager.exe', '_internal'):
        target = destination / name
        if target.exists():
            raise LauncherError('Manager çıktı dosyaları mevcut; üzerine yazılmadı.')
        if name == '_internal':
            shutil.copytree(distribution / name, target)
        else:
            shutil.copy2(distribution / name, target)
    # Validate copied bytes, not just the source before copying.
    expected = [entry for entry in manifest['artifacts']
                if entry['path'] == 'AWCenterManager.exe' or entry['path'].startswith('_internal/')]
    from scripts.launcher.offline_manifest import file_sha256
    for entry in expected:
        path = destination / entry['path']
        if path.stat().st_size != entry['size'] or file_sha256(path) != entry['sha256']:
            raise LauncherError('Manager kopyası doğrulanamadı.')


def prepare_full_manager(project, output, settings, distribution=None, *, assets=None, feature_catalog=None, workspace=None,
                         host_tools=None, import_file=None):
    """Build missing Manager files from source using isolated, pinned tools."""
    from scripts.launcher.installation import require_windows
    from scripts.launcher.installation_bundle import bundle_input_roots, prepare_install_bundle, validate_bundle_output
    from scripts.launcher.installation_profiles import installation_home
    from scripts.launcher.installation_state import process_environment
    from scripts.launcher.toolchain import ensure_toolchain
    require_windows()
    distribution = Path(distribution).absolute() if distribution is not None else None
    runtime_dirs = (*settings.runtime_dirs, *((distribution,) if distribution is not None else ()))
    if os.environ.get('LOCALAPPDATA'):
        runtime_dirs += (installation_home() / 'cache/runtimes',)
    settings = replace(settings, runtime_dirs=runtime_dirs)
    inputs = bundle_input_roots(settings, assets=assets, manager_distribution=distribution)
    output = validate_bundle_output(project, output, input_roots=inputs)
    if distribution is not None:
        verify_distribution(distribution)
    if workspace is not None:
        from .bundle_preparation import prepare
        validate_bundle_output(project, output, input_roots=(*inputs, workspace))
        return prepare(project, output, settings, distribution, workspace, host_tools or {},
                       import_file, assets, feature_catalog)
    settings.report('Tam paket için sabitlenmiş araçlar ayrı hazırlık alanında kuruluyor')
    with tempfile.TemporaryDirectory(prefix='awcenter-full-manager-') as temporary:
        temporary_home = Path(temporary).resolve() / 'tools'
        tools = ensure_toolchain(temporary_home, settings, keep_archives=True)
        # Tool preparation already acquired these pinned bytes. Keep them until
        # publication and reverify them through the ordinary artifact reader.
        bundle_settings = replace(settings, runtime_dirs=(temporary_home / 'cache/runtimes',
                                                         *settings.runtime_dirs))
        with process_environment(tools):
            if distribution is None:
                from scripts.build_manager import freeze_manager
                settings.report('Windows Manager mevcut kaynaktan otomatik oluşturuluyor')
                distribution = freeze_manager(project, temporary_home.parent / 'manager', bundle_settings,
                                              python=Path(tools['AWCENTER_MANAGED_PYTHON']))
            return prepare_install_bundle(project, output, bundle_settings, assets=assets,
                feature_catalog=feature_catalog, manager_distribution=distribution)
