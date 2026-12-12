"""Select the recorded profile source and validate project layout for Manager actions."""
import argparse
import json
from pathlib import Path
import sys

from scripts.launcher import installation_profiles as profiles
from scripts.launcher.installation_permissions import require_private, require_unlinked
from scripts.launcher.model import LauncherError


def resolve_source(args, home=None):
    """Saved canonical identity wins over media defaults, never explicit input."""
    if args.source_selection != 'automatic':
        return
    home = home if home is not None else profiles.installation_home()
    path = home / 'config' / (args.profile + '.profile.json')
    require_unlinked(path)
    if not path.exists():
        return
    for item in (home, path.parent, path):
        require_private(item)
    try:
        if path.stat().st_size > 64 * 1024:
            raise ValueError
        document = json.loads(path.read_text(encoding='utf-8'))
        source = document['source_root']
        if document['name'] != args.profile or not isinstance(source, str) or not Path(source).is_absolute():
            raise ValueError
    except (KeyError, TypeError, ValueError, UnicodeError):
        raise LauncherError('Kayıtlı profil kaynağı doğrulanamadı.') from None
    # Full profile/env and packaged source validation follows before any write.
    args.source_root = source


def project_for(action, args, *, before_lock=False):
    """Plan from bounded layout only; verify selected source after taking leases."""
    from scripts.launcher.discovery import discover_project
    from scripts.launcher.installation import require_windows
    from scripts.launcher.validation_policy import require_validation_policy
    policy = require_validation_policy(getattr(args, 'validation_policy', 'managed'),
                                       profile=args.profile, source_selection=args.source_selection)
    editable = policy == 'developer' and args.profile == 'dev' and action != 'bundle'
    args.progress('Geliştirici kaynağının yerleşimi denetleniyor' if editable else
                  'Proje kaynağı ve paket bütünlüğü doğrulanıyor')
    require_windows()
    source = Path(args.source_root)
    if before_lock and not editable:
        # Preliminary decisions inspect the recorded profile, even when the
        # operator selected different media. Keep that explicit selection for
        # full identity and source checks after the real leases are acquired.
        preliminary = argparse.Namespace(**{**vars(args), 'source_selection': 'automatic'})
        resolve_source(preliminary)
        source = Path(preliminary.source_root)
    if before_lock or editable:
        return project_from_layout(source)
    if args.profile == 'prod' and action != 'bundle':
        from .payload import resolve_production_source, stage_production_source
        args.progress('Production kaynakları doğrulanıyor')
        select = stage_production_source if action == 'provision' else resolve_production_source
        source = select(source, profiles.installation_home())
    elif getattr(sys, 'frozen', False) and not (source / '.git').exists():
        from .payload import verify_source_payload
        state = _local_source_state(source, args, action) if args.profile == 'dev' and action != 'bundle' else None
        verify_source_payload(source, **({'local_state': state} if state is not None else {}))
    return discover_project(source)


def _local_source_state(source, args, action):
    """Read accepted output history before checking a packaged local workspace."""
    from scripts.launcher.installation_local_config import resolve_local_configuration
    project = project_from_layout(source)
    path = profiles.installation_home() / 'config' / 'dev.profile.json'
    require_unlinked(path)
    pending = path.with_name('dev.pending.json')
    require_unlinked(pending)
    if pending.exists():
        candidate = _pending_source_profile(project, profiles.installation_home(), pending)
        return candidate.get('local_configuration', {}).get('state_paths', {'files': [], 'directories': []})
    profile = profiles.load_profile(project, 'dev') if path.exists() else None
    selected = recorded_local_inputs(profile, args) if profile and action in {'start', 'doctor'} else args
    candidate, _values = resolve_local_configuration(project, selected, profile)
    return candidate['local_configuration']['state_paths']


def _pending_source_profile(project, home, pending):
    """Admit source exclusions only; replay under write leases validates all bytes."""
    from scripts.launcher.installation_bundle import _json_object
    from scripts.launcher.installation_profiles import PROFILE_VERSION, _validate_options
    for path in (home, pending.parent, pending):
        require_private(path)
    document = _json_object(pending, limit=512 * 1024)
    candidate = document.get('profile')
    if (document.get('version') != 1 or document.get('operation') not in {'create', 'assets', 'connection', 'local'}
            or not isinstance(candidate, dict) or candidate.get('version') != PROFILE_VERSION
            or candidate.get('name') != 'dev' or candidate.get('source_root') != str(project.root.resolve())
            or candidate.get('installation_home') != str(home)
            or candidate.get('env_file') != str(pending.with_name('dev.env'))):
        raise LauncherError('Pending local source metadata is invalid; configuration values have been withheld')
    _validate_options(candidate)
    return candidate


def project_from_layout(source):
    """Read the conventional project layout without a recursive source walk."""
    from scripts.launcher.discovery import manifest_uses_vue
    from scripts.launcher.model import Project
    require_unlinked(source)
    source = source.resolve()
    manage, package, requirements = (source / 'backend/manage.py', source / 'frontend/package.json',
                                     source / 'requirements.txt')
    for path in (manage, package, requirements):
        require_unlinked(path)
        if not path.is_file():
            raise LauncherError('Proje yerleşimi backend/manage.py, frontend/package.json ve requirements.txt gerektirir.')
    if package.stat().st_size > 1024 * 1024 or not manifest_uses_vue(package):
        raise LauncherError('Vue package.json doğrulanamadı.')
    return Project(source, manage, package, requirements)


def recorded_local_inputs(profile, args):
    """Recover explicit inputs for legacy read-only actions, never resolved values."""
    overrides = profile.get('local_configuration', {}).get('overrides', {})
    selected = argparse.Namespace(**vars(args))
    selected.host = overrides.get('host')
    for field in ('backend_port', 'frontend_port'):
        value = overrides.get(field)
        setattr(selected, field, None if value == 'auto' else value)
    selected.automatic_ports = tuple(field for field in ('backend_port', 'frontend_port')
                                     if overrides.get(field) == 'auto')
    return selected
