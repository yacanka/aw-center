"""Per-project display preferences, separate from the read-only database."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


MAX_BYTES = 1024


def parse_settings(raw: bytes, *, theme=False) -> dict:
    if len(raw) > MAX_BYTES:
        raise ValueError('Invalid settings size')
    value = json.loads(raw.decode('utf-8'))
    if not isinstance(value, dict):
        raise ValueError('Invalid settings')
    if theme:
        if set(value) != {'theme'} or value['theme'] not in ('light', 'dark', 'system'):
            raise ValueError('Invalid theme')
        return value
    flags = {'show_slice_labels', 'show_remaining', 'show_tc', 'show_stc'}
    interval = value.get('month_interval', 0)
    if ('show_slice_labels' not in value or set(value) - flags - {'month_interval'}
            or any(not isinstance(value[key], bool) for key in flags.intersection(value))
            or type(interval) is not int or interval not in (0, 1, 2, 3, 6, 12)):
        raise ValueError('Invalid dashboard settings')
    return value


def settings_path(directory: Path, slug: str) -> Path:
    # Slugs originate in an external SQLite file. Never interpret them as Windows paths.
    return directory / (sha256(slug.encode('utf-8')).hexdigest() + '.json')


def read_settings(path: Path, *, theme=False) -> dict:
    try:
        with path.open('rb') as stream:
            return parse_settings(stream.read(MAX_BYTES + 1), theme=theme)
    except (FileNotFoundError, ValueError):
        return {'theme': 'system'} if theme else {'show_slice_labels': False}


def write_settings(path: Path, settings: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=path.parent, delete=False, mode='w', encoding='utf-8')
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(settings, stream)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
