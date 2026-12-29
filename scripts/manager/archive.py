"""Read-only Git selection and atomic ZIP export for desktop profiles."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import tempfile
from zipfile import BadZipFile, ZipFile

from scripts.launcher.installation_bundle import SOURCE_EXCLUSIONS, _relative_path
from scripts.launcher.installation_permissions import require_unlinked
from scripts.launcher.model import LauncherError, Project, Scope
from scripts.launcher.packaging import is_test_source, offline_dependency_entries, source_path_allowed, write_zip
from scripts.launcher.process import OperationCancelled, check_cancelled, controlled_run, frontend_environment
from .view_model import safe_text

try:
    from ntpath import isreserved as _windows_name_reserved
except ImportError:  # Python 3.11 compatibility.
    def _windows_name_reserved(name: str) -> bool:
        return PureWindowsPath(name).is_reserved()

ARCHIVE_ACTIONS = {'archive-project', 'archive-history', 'archive-commits', 'archive-packages'}
PAGE_SIZE = 25
ISTANBUL = timezone(timedelta(hours=3))
COMMIT_ID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')
GIT_ERROR = 'Git bilgileri okunamadı. Git kurulumunu ve proje klasörünü kontrol edin.'
STALE_HEAD = 'Git geçmişi değişti. Listeyi yenileyin ve commit sayısını tekrar seçin.'
REQUIRED_SOURCE = ('launcher.py', 'backend/manage.py', 'requirements.txt',
                   'frontend/package.json', 'frontend/package-lock.json')
DJANGO_MIGRATION_APPS = {'admin', 'auth', 'contenttypes', 'sessions'}


def _git(root: Path, *args, required=True, timeout=20, **streams):
    check_cancelled()
    name = 'git.exe' if os.name == 'nt' else 'git'
    # Python 3.11's Windows which() also considers cwd for bare names.
    git = next((candidate for directory in os.get_exec_path() if directory
                if (candidate := shutil.which(str(Path(directory.strip('"')).absolute() / name)))), None)
    if git is None:
        raise LauncherError(GIT_ERROR)
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0')
    options = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    options.update(stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    options.update(streams)
    try:
        result = controlled_run([git, '--no-pager', '--no-replace-objects', '-C', str(root), *args],
                                env=env, timeout=timeout, check=False, **options)
    except (OSError, subprocess.TimeoutExpired):
        raise LauncherError(GIT_ERROR) from None
    if required and result.returncode:
        raise LauncherError(GIT_ERROR)
    return result


def git_available(root: Path) -> bool:
    try:
        if not (root / '.git').exists():
            return False
        result = _git(root, 'rev-parse', '--show-toplevel', timeout=5)
        top = Path(result.stdout.decode('utf-8').rstrip('\r\n'))
        return top.is_absolute() and top.resolve() == root.resolve()
    except OperationCancelled:
        raise
    except (LauncherError, OSError, UnicodeError):
        return False


def _head(root: Path) -> str:
    result = _git(root, 'rev-parse', '--verify', 'HEAD', required=False)
    if result.returncode:
        return ''
    head = result.stdout.decode('ascii').strip()
    if not COMMIT_ID.fullmatch(head):
        raise LauncherError(GIT_ERROR)
    return head


def _history(root: Path, head: str, offset: int, limit: int) -> list[dict]:
    if not head:
        return []
    result = _git(root, 'log', '-z', '--first-parent', '--encoding=UTF-8',
                  '--format=%H%x00%cI%x00%s', f'--skip={offset}', f'--max-count={limit}', head, '--')
    fields = result.stdout.decode('utf-8', errors='replace').split('\0')[:-1]
    commits = []
    for position in range(0, len(fields), 3):
        commit, timestamp, subject = fields[position:position + 3]
        istanbul = datetime.fromisoformat(timestamp).astimezone(ISTANBUL)
        subject = safe_text(' '.join(subject.split()), limit=240)
        commits.append({'id': commit, 'date': istanbul.strftime('%d.%m.%Y %H:%M'), 'subject': subject})
    return commits


def _history_page(root: Path, values: dict) -> dict:
    head = _head(root)
    offset = values.get('offset', 0)
    if type(offset) is not int or offset < 0:
        raise LauncherError('Geçersiz Git geçmişi konumu.')
    if offset and values.get('head') != head:
        raise LauncherError(STALE_HEAD)
    commits = _history(root, head, offset, PAGE_SIZE + 1)
    return {'head': head, 'offset': offset, 'commits': commits[:PAGE_SIZE], 'more': len(commits) > PAGE_SIZE}


def _source_path(name: bytes) -> Path | None:
    try:
        path = name.decode('utf-8')
        relative = _relative_path(path)
    except (LauncherError, UnicodeError):
        raise LauncherError('Proje, Windows ZIP arşivine aktarılamayan bir dosya yolu içeriyor.') from None
    if (any(character in '<>"|?*' for character in path)
            or any(_windows_name_reserved(part) for part in relative.parts)):
        raise LauncherError('Proje, Windows ZIP arşivine aktarılamayan bir dosya yolu içeriyor.')
    folded = Path(relative.as_posix().casefold())
    if not source_path_allowed(relative) or set(folded.parts) & SOURCE_EXCLUSIONS:
        return None
    return relative


def _distinct_paths(paths):
    seen = set()
    for path in paths:
        name = tuple(part.casefold() for part in path.parts)
        if name in seen:
            raise LauncherError('Arşivde aynı Windows yoluna karşılık gelen dosyalar var.')
        seen.add(name)
    if any(parts[:end] in seen for parts in seen for end in range(1, len(parts))):
        raise LauncherError('Arşivde Windows üzerinde çakışan dosya ve klasör yolları var.')


def _working_sources(root: Path) -> list[Path]:
    paths = set()
    result = _git(root, 'ls-files', '-z', '--cached')
    for name in filter(None, result.stdout.split(b'\0')):
        check_cancelled()
        relative = _source_path(name)
        if relative is not None:
            source = root / relative
            require_unlinked(source)
            if source.is_file():
                paths.add(relative.as_posix())
    if not set(REQUIRED_SOURCE) <= paths:
        raise LauncherError('Proje kaynakları eksik. Launcher, uygulama ve bağımlılık kilitlerini Git takibine alın.')
    relative_paths = [Path(name) for name in sorted(paths)]
    _distinct_paths(relative_paths)
    return relative_paths


def _tree(root: Path, commit: str | None) -> dict[str, tuple[bytes, bytes]]:
    if commit is None:
        return {}
    result = _git(root, 'ls-tree', '-r', '-z', commit, required=False)
    if result.returncode:
        raise LauncherError('Başlangıç commit’i okunamadı. Projenin tam Git geçmişini kullanın.')
    tree = {}
    for line in filter(None, result.stdout.split(b'\0')):
        check_cancelled()
        entry, name = line.split(b'\t', 1)
        mode, _, object_id = entry.split()
        path = _source_path(name)
        if path is not None:
            tree[path.as_posix()] = (mode, object_id)
    return tree


def find_migration_source(root: Path, applied: set[tuple[str, str]]) -> str | None:
    """Find an offline source candidate by exact first-party migration filenames."""
    expected = {key for key in applied if key[0] not in DJANGO_MIGRATION_APPS}
    if not expected or not git_available(root):
        return None
    head = _head(root)
    if not head:
        return None
    changes = _git(root, 'log', '--first-parent', '--format=%P', '--max-count=64', head,
                   '--', ':(glob)backend/**/migrations/*.py').stdout.decode('ascii').splitlines()
    for commit in [head, *(line.split()[0] for line in changes if line)]:
        if not COMMIT_ID.fullmatch(commit):
            continue
        tree = _git(root, 'ls-tree', '-r', '--name-only', '-z', commit, '--', 'backend', required=False, timeout=8)
        if tree.returncode:
            continue  # A shallow checkout can omit the parent of a migration change.
        migrations = {(app.decode('ascii'), name.decode('ascii')) for app, name in re.findall(
            rb'(?:^|\x00)backend/([a-zA-Z0-9_]+)/migrations/([a-zA-Z0-9][a-zA-Z0-9_]*)\.py(?=\x00)', tree.stdout)}
        if migrations == expected:
            return commit
    return None


def _first_parent(root: Path, commit: str) -> str | None:
    # Commit headers retain the parent even when a shallow history hides it.
    header = _git(root, 'cat-file', 'commit', commit).stdout.partition(b'\n\n')[0]
    for line in header.splitlines():
        if line.startswith(b'parent '):
            return line.removeprefix(b'parent ').decode('ascii')
    return None


def _copy_bytes(source, target, *, size=None):
    while size != 0:
        check_cancelled()
        chunk = source.read(1024 * 1024 if size is None else min(size, 1024 * 1024))
        if not chunk:
            if size is not None:
                raise LauncherError(GIT_ERROR)
            return
        target.write(chunk)
        if size is not None:
            size -= len(chunk)


def _stage_blobs(root: Path, stage: Path, objects: list[bytes]) -> dict[bytes, Path]:
    if not objects:
        return {}
    # One batch preserves blob bytes and bypasses attributes, filters and worktree files.
    sources = {object_id: stage / object_id.decode('ascii') for object_id in objects}
    with tempfile.TemporaryFile() as request, tempfile.TemporaryFile() as response:
        request.write(b'\n'.join(sources) + b'\n')
        request.seek(0)
        _git(root, 'cat-file', '--batch', stdin=request, stdout=response, timeout=300)
        response.seek(0)
        for object_id, source in sources.items():
            header = response.readline(256).split()
            if len(header) != 3 or header[:2] != [object_id, b'blob'] or not header[2].isdigit():
                raise LauncherError(GIT_ERROR)
            with source.open('xb') as target:
                _copy_bytes(response, target, size=int(header[2]))
            if response.read(1) != b'\n':
                raise LauncherError(GIT_ERROR)
    return sources


def _commit_entries(root: Path, stage: Path, values: dict) -> list[tuple[Path, Path]]:
    head = _head(root)
    if not head or values.get('head') != head:
        raise LauncherError(STALE_HEAD)
    count = values.get('count')
    if type(count) is not int or count < 1:
        raise LauncherError('Geçerli bir commit sayısı seçin.')
    commits = _history(root, head, 0, count)
    if len(commits) != count:
        raise LauncherError('Seçilen commit sayısı mevcut geçmişi aşıyor.')
    base = _first_parent(root, commits[-1]['id'])
    previous, current = _tree(root, base), _tree(root, head)
    deleted = sorted(previous.keys() - current.keys())
    changed = sorted(name for name in current if current[name] != previous.get(name))
    if not (deleted or changed):
        return []
    _distinct_paths(Path(name) for name in current)
    _distinct_paths(Path(name) for name in previous)
    regular_modes = {b'100644', b'100755'}
    if (any(current[name][0] not in regular_modes for name in changed)
            or any(previous[name][0] not in regular_modes for name in (*changed, *deleted) if name in previous)):
        raise LauncherError('Seçilen değişiklikler bağlantı veya Git alt deposu içeriyor.')
    blobs = _stage_blobs(root, stage, [current[name][1] for name in changed])
    entries = [(blobs[current[name][1]], Path('files') / name) for name in changed]
    info = {'base': base, 'head': head, 'commits': commits, 'changed': changed, 'deleted': deleted}
    metadata = stage / 'changes.json'
    metadata.write_text(json.dumps(info, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    instructions = stage / 'UYGULAMA.txt'
    instructions.write_text(_instructions(base, head, changed, deleted), encoding='utf-8')
    return [*entries, (metadata, Path(metadata.name)), (instructions, Path(instructions.name))]


def _instructions(base: str | None, head: str, changed: list[str], deleted: list[str]) -> str:
    start = f'Başlangıç commit’i {base}' if base else 'Boş bir proje klasörüyle başlayın.'
    removals = '\n'.join(deleted) or '(Silinecek dosya yok.)'
    windows = ('4. AWCenter.cmd dosyasını Windows CRLF satır sonlarıyla kaydedin.\n'
               if 'AWCenter.cmd' in changed else '')
    return (f'{start}\nHedef commit {head}\n\n'
            '1. Bu ZIP’i ayrı bir klasöre çıkarın.\n'
            '2. Aşağıdaki yolları başlangıç sürümünün proje klasöründen kaldırın.\n'
            '   Yeni bir dosyanın yerini kapatan boş klasör varsa onu da kaldırın.\n'
            '3. Pakette files klasörü varsa içeriğini yolları koruyarak proje köküne kopyalayın.\n'
            f'{windows}\nSilinecek yollar\n{removals}\n')


def _prepare_packages(project: Project, cache: Path, values: dict, notify):
    from scripts.launcher.installation_bundle import _capture, _prepare_dependencies, _require_success, _require_windows_target
    from scripts.launcher.installation_sources import SourceSettings
    from scripts.launcher.installation_state import process_environment
    from scripts.launcher.system_python import discover_python
    from .profile_resources import _resource_source, node_environment, selected_project

    _require_windows_target()
    mode = values.get('source_mode', 'online')
    installed = values.get('installed', False)
    current = selected_project(values) if installed else None
    tools = node_environment(verify=True)
    # Validate fields using the same rules as the profile's package installation.
    local = None
    if mode == 'offline':
        if current:
            from scripts.launcher.installation_bundle import _npm_cache_directory
            values = dict(values)
            if not values.get('wheels_dir'):
                values['wheels_dir'] = str(current.venv / 'manager-wheels')
            if not values.get('npm_cache_dir'):
                with process_environment(tools), frontend_environment(True):
                    values['npm_cache_dir'] = _npm_cache_directory(project, tools)
        for key in ('wheels_dir', 'npm_cache_dir'):
            if values.get(key):
                require_unlinked(Path(values[key]))
        local = (Path(_resource_source(values, 'python')[-1]), Path(_resource_source(values, 'npm')[-1]))
    else:
        _resource_source(values, 'python')
        _resource_source(values, 'npm')
    settings = SourceSettings(mode=mode,
        python_index_url=values.get('python_index_url') if mode == 'corporate' else None,
        npm_registry_url=values.get('npm_registry_url') if mode == 'corporate' else None,
        progress=lambda message: notify('status', message))
    if current:
        python = current.python
        if not python.is_file() or not (current.frontend / 'node_modules').is_dir():
            raise LauncherError('Kurulu ortam bulunamadı. Doğrudan kaynaktan hazırlayabilirsiniz.')
        notify('status', 'Kurulu ortam ve paket önbellekleri kullanılıyor…')
    else:
        base = discover_python(values.get('python_command') or None)
        venv = cache.parent / 'package-python'
        with frontend_environment(True):
            notify('status', 'Paket hazırlığı için geçici Python ortamı oluşturuluyor…')
            _require_success(_capture([str(base), '-I', '-B', '-m', 'venv', str(venv)], project, {}),
                             'Geçici Python ortamı')
        python = venv / 'Scripts/python.exe'
    with process_environment({**tools, 'AWCENTER_MANAGED_PYTHON': str(python)}), \
         frontend_environment(True):
        _prepare_dependencies(project, cache, settings, local_sources=local, project_archive=True,
                              npm_command='ci' if values.get('npm_ci') else 'install',
                              reuse_cache=installed, build=values.get('include_packages', False))


def _package_entries(root: Path, stage: Path, values: dict, notify):
    # Only package inputs are needed. An extracted Manager may have neither Git nor a full source tree.
    source = stage / 'source'
    (source / 'frontend').mkdir(parents=True)
    for name in ('requirements.txt', 'frontend/package.json', 'frontend/package-lock.json'):
        require_unlinked(root / name)
        if not (root / name).is_file():
            raise LauncherError(f'Offline paket için {name} gerekli.')
        shutil.copyfile(root / name, source / name)
    project = Project(source, source / 'backend/manage.py', source / 'frontend/package.json',
                      source / 'requirements.txt')
    cache = stage / 'dependencies'
    _prepare_packages(project, cache, dict(values, source_root=str(root)), notify)
    return offline_dependency_entries(Scope(), cache, True)


def _project_entries(root: Path, stage: Path, values: dict, notify) -> list[tuple[Path, Path]]:
    paths = _working_sources(root)
    if not values.get('include_packages'):
        return [(root / path, path) for path in paths]
    paths = [path for path in paths if not is_test_source(path)]
    source = stage / 'source'
    for path in paths:
        check_cancelled()
        original = root / path
        require_unlinked(original)
        target = source / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with original.open('rb') as input_file, target.open('xb') as destination:
            _copy_bytes(input_file, destination)
    project = Project(source, source / 'backend/manage.py', source / 'frontend/package.json',
                      source / 'requirements.txt')
    cache = stage / 'dependencies'
    _prepare_packages(project, cache, values, notify)
    return [(source / path, path) for path in paths] + offline_dependency_entries(Scope(), cache, True)


def _publish(output: Path, entries: list[tuple[Path, Path]], roots: tuple[Path, ...]):
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.awcenter-zip-') as directory:
        staged = Path(directory) / 'package.zip'
        write_zip(staged, entries, allowed_roots=roots)
        try:
            with ZipFile(staged) as archive:
                for info in archive.infolist():
                    with archive.open(info) as stream:
                        while stream.read(1024 * 1024):
                            check_cancelled()
        except BadZipFile:
            raise LauncherError('Oluşturulan ZIP doğrulanamadı.') from None
        require_unlinked(output)
        check_cancelled()
        try:
            if os.name == 'nt':
                staged.rename(output)  # Same volume and fails if the destination exists.
            else:
                os.link(staged, output)
        except FileExistsError:
            raise LauncherError('Bu ZIP zaten var. Yeni bir dosya adı seçin.') from None


def _migration_source_tree(root: Path, commit: str):
    tree = _tree(root, commit)
    if not set(REQUIRED_SOURCE) <= tree.keys() or any(mode not in {b'100644', b'100755'} for mode, _ in tree.values()):
        raise LauncherError('Eşleşen Git sürümünde kaynak eksik veya bağlantılı dosya var.')
    _distinct_paths(Path(name) for name in tree)
    return tree


def archive_migration_source(root: Path, commit: str, output: Path):
    """Export complete tracked source from a local commit without checking it out."""
    tree = _migration_source_tree(root, commit)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.blobs-') as temporary:
        stage = Path(temporary)
        blobs = _stage_blobs(root, stage, [object_id for _, object_id in tree.values()])
        entries = [(blobs[object_id], Path(name)) for name, (_, object_id) in tree.items()]
        _publish(output, entries, (stage,))


def extract_migration_source(root: Path, commit: str, archive: Path, destination: Path, check):
    """Verify every extracted file against the corresponding local Git blob before use."""
    tree = _migration_source_tree(root, commit)
    require_unlinked(archive)
    try:
        with ZipFile(archive) as package:
            entries = package.infolist()
            if len(entries) != len(tree) or {entry.filename for entry in entries} != tree.keys():
                raise LauncherError('Kaynak ZIP’indeki dosya listesi eşleşen Git sürümünden farklı.')
            for entry in entries:
                check()
                _, object_id = tree[entry.filename]
                algorithm = 'sha1' if len(object_id) == 40 else 'sha256'
                digest = hashlib.new(algorithm, f'blob {entry.file_size}\0'.encode('ascii'), usedforsecurity=False)
                target = destination / entry.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                with package.open(entry) as incoming, target.open('xb') as outgoing:
                    while block := incoming.read(1024 * 1024):
                        check()
                        outgoing.write(block)
                        digest.update(block)
                if digest.hexdigest().encode('ascii') != object_id:
                    raise LauncherError('Kaynak ZIP’indeki bir dosya eşleşen Git sürümünden farklı.')
    except BadZipFile:
        raise LauncherError('Kaynak ZIP’i okunamadı.') from None


def execute(action: str, root: Path, values: dict, notify) -> dict:
    if action != 'archive-packages' and not git_available(root):
        raise LauncherError(GIT_ERROR)
    if action == 'archive-history':
        return _history_page(root, values)
    if action not in ARCHIVE_ACTIONS:
        raise LauncherError('Geçersiz arşiv işlemi.')
    output = Path(values['output'])
    if not output.is_absolute() or output.suffix.lower() != '.zip':
        raise LauncherError('Arşivi kaydetmek için bir ZIP dosyası seçin.')
    output = Path(os.path.abspath(output))
    require_unlinked(output)
    if output.exists():
        raise LauncherError('Bu ZIP zaten var. Yeni bir dosya adı seçin.')
    if output.is_relative_to(root / '.git'):
        raise LauncherError('ZIP için Git yönetim klasörünün dışında bir konum seçin.')
    with tempfile.TemporaryDirectory(prefix='awcenter-archive-') as directory:
        stage = Path(directory)
        notify('status', 'Arşive eklenecek dosyalar belirleniyor…')
        if action == 'archive-packages':
            entries = _package_entries(root, stage, values, notify)
        elif action == 'archive-project':
            entries = _project_entries(root, stage, values, notify)
        else:
            entries = _commit_entries(root, stage, values)
        if not entries:
            return {'path': '', 'message': 'Seçilen aralıkta paketlenecek net dosya değişikliği bulunamadı.'}
        notify('status', 'ZIP yazılıyor ve doğrulanıyor…')
        _publish(output, entries, (root, stage))
    return {'path': str(output), 'message': 'ZIP oluşturuldu.'}
