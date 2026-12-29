"""Reserve only database and writable artifact locations across desktop profiles."""
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote_plus

from scripts.launcher import installation_profiles as profiles
from scripts.launcher.installation_permissions import require_private, require_unlinked
from scripts.launcher.installation_state import installation_lock, private_directory
from scripts.launcher.model import LauncherError


def sqlite_path(backend, url, *, reject_links=False):
    if not url.startswith('sqlite:///') or url == 'sqlite:///:memory:' or '?' in url or '#' in url:
        raise LauncherError('Manager için dosya tabanlı SQLite DATABASE_URL belirtin.')
    name = unquote_plus(url[len('sqlite:///'):])
    if not name or name == ':memory:':
        raise LauncherError('SQLite veritabanı dosya adı eksik.')
    path = backend / Path(name)
    if reject_links:
        require_unlinked(path)
    return path.resolve()


def sqlite_url(path):
    return 'sqlite:///' + quote(path.as_posix(), safe='/:')


def _read_pair(path):
    if not path.exists():
        return None
    require_private(path)
    pair = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(pair, list) or len(pair) != 2 or
            not all(isinstance(value, str) and Path(value).is_absolute() for value in pair)):
        raise LauncherError('Kayıtlı profil veri yolları okunamadı.')
    return pair


def _same(a, b):
    if a == b:
        return True
    try:
        return a.samefile(b)
    except FileNotFoundError:
        return False


def transfer_selection(home):
    marker = home / 'config' / 'dev-transfer.json'
    require_unlinked(marker)
    if not marker.exists():
        return None
    require_private(marker)
    data = json.loads(marker.read_text(encoding='utf-8'))
    if (not isinstance(data, dict) or set(data) != {'original', 'media', 'id'}
            or not isinstance(data['id'], str) or not re.fullmatch('[0-9a-f]{32}', data['id'])
            or not all(isinstance(data[key], str) and Path(data[key]).is_absolute() for key in ('original', 'media'))):
        raise LauncherError('Local aktarımının seçim kaydı doğrulanamadı.')
    target = home / 'state' / 'local-transfers' / data['id']
    return (*map(Path, (data['original'], data['media'])), target / 'database.sqlite3', target / 'private_media')


def require_separate_storage(database, media, other_db, other_media):
    if (_same(database, other_db) or _same(media, other_media) or database.is_relative_to(other_media)
            or other_db.is_relative_to(media) or media.is_relative_to(other_media) or other_media.is_relative_to(media)):
        raise LauncherError('Local ve Prod için ayrı DATABASE_URL ve PRIVATE_MEDIA_ROOT seçin.')


def check_opposite_storage(project, home, name, database, media):
    other = 'prod' if name == 'dev' else 'dev'
    config = home / 'config'
    default = home / 'state/production' if other == 'prod' else project.backend
    opposite = [(default / 'db.sqlite3', default / 'private_media')]
    current_other = _read_pair(config / (other + '.storage.json'))
    if current_other:
        opposite.append(current_other)
    legacy = config / (other + '.env')
    if legacy.is_file():
        saved = profiles.read_environment(legacy)
        opposite.append((sqlite_path(project.backend, saved['DATABASE_URL']), project.backend / saved['PRIVATE_MEDIA_ROOT']))
    if other == 'dev' and (transfer := transfer_selection(home)):
        opposite.append(transfer[2:])
    for db_name, media_name in opposite:
        require_separate_storage(database, media, Path(db_name).resolve(), Path(media_name).resolve())


def claim_storage(project, name, database, media):
    """Serialize the comparison and publication, including concurrent first starts."""
    home = profiles.installation_home()
    media = (project.backend / media).resolve()
    with installation_lock(home, wait_seconds=5):
        config = private_directory(home / 'config')
        check_opposite_storage(project, home, name, database, media)
        path = config / (name + '.storage.json')
        current = [str(database), str(media)]
        if current != _read_pair(path):
            write = profiles._write_replace if path.exists() else profiles._write_new
            write(path, json.dumps(current, ensure_ascii=False))
