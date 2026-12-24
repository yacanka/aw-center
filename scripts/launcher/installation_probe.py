"""Sanitized backend inspection in the installed project interpreter.

Run ``python -m scripts.launcher.installation_probe inspect`` from the source root.
Inspection never opens Django's writable database connection or cache backend.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import hashlib
import inspect
import json
import os
from pathlib import Path
import sqlite3
import sys

from .installation_permissions import require_unlinked
from .model import LauncherError


def inspect_sqlite(database: Path, required_migrations: set[tuple[str, str]], *, user_table='auth_user') -> dict:
    """Read an immutable SQLite snapshot, refusing active WAL rather than mutating it."""
    result = {'schema': 'missing', 'admin_exists': None, 'diagnostics': [], 'auto_migrate_safe': False,
              'migration_plan': {'required': [list(item) for item in sorted(required_migrations)],
                                 'applied': [], 'pending': [list(item) for item in sorted(required_migrations)]}}
    require_unlinked(database)
    if not database.is_file():
        return result
    # Immutable mode cannot see WAL changes. Do not pretend an old snapshot is ready.
    if Path(str(database) + '-wal').exists():
        result['schema'] = 'error'
        result['diagnostics'].append({'name': 'database', 'status': 'error', 'detail': 'Active SQLite WAL requires a quiescent inspection.'})
        return result
    try:
        with contextlib.closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as connection:
            connection.execute('PRAGMA query_only=ON')
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'django_migrations' not in tables:
                result['auto_migrate_safe'] = not tables
                return result
            applied = set(connection.execute('SELECT app, name FROM django_migrations'))
            result['schema'] = 'ready' if required_migrations <= applied else 'pending'
            result['auto_migrate_safe'] = bool(applied) and applied <= required_migrations
            result['migration_plan'] = {
                'required': [list(item) for item in sorted(required_migrations)],
                'applied': [list(item) for item in sorted(applied)],
                'pending': [list(item) for item in sorted(required_migrations - applied)],
            }
            if user_table in tables:
                # The identifier comes from Django model metadata, never from operator input.
                quoted_table = '"' + user_table.replace('"', '""') + '"'
                result['admin_exists'] = connection.execute(f'SELECT 1 FROM {quoted_table} WHERE is_superuser = 1 AND is_active = 1 LIMIT 1').fetchone() is not None
    except (sqlite3.Error, OSError):
        result['schema'] = 'error'
        result['diagnostics'].append({'name': 'database', 'status': 'error', 'detail': 'Database inspection failed; details withheld.'})
    return result


def inspect_backend(*, startup_only=False) -> dict:
    """Load Django metadata and inspect state without migration or external calls."""
    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.db.migrations.loader import MigrationLoader
    from awcenter.integration_configuration import has_doors_target

    database = settings.DATABASES['default']
    if database['ENGINE'] != 'django.db.backends.sqlite3':
        return {'schema': 'error', 'admin_exists': None, 'diagnostics': [{'name': 'database', 'status': 'error', 'detail': 'Installation profiles require isolated SQLite storage.'}]}
    loader = MigrationLoader(None, ignore_no_migrations=True)
    required = set(loader.disk_migrations)
    result = inspect_sqlite(Path(database['NAME']), required, user_table=get_user_model()._meta.db_table)
    if settings.AWCENTER_DEPLOYMENT_MODE == 'windows-native':
        from awcenter.frontend_artifact import frontend_files_are_ready
        result['frontend_build_ready'] = frontend_files_are_ready(require_collected=False)
    applied = {tuple(item) for item in result['migration_plan']['applied']}
    # Django records both the original migration and its replacement. Only
    # the replacement is a graph node. Preserve the exact receipt on disk
    # while projecting the history onto the same graph Django will execute.
    effective = applied.copy()
    for key, migration in loader.replacements.items():
        originals = set(migration.replaces)
        if originals <= applied:
            effective.difference_update(originals)
            effective.add(key)
        elif key in applied or originals.intersection(applied):
            result['auto_migrate_safe'] = False
    for key in effective:
        if key in loader.graph.node_map:
            parents = {node.key for node in loader.graph.node_map[key].parents}
            if not parents <= effective:
                result['auto_migrate_safe'] = False
    if (os.environ.get('AWCENTER_MANAGER_SCHEMA_CHECK') == '1' and result['auto_migrate_safe']
            and result['schema'] in {'ready', 'pending'}):
        from django.db import connection
        # Compare migration-state models, including automatically created M2M tables.
        with contextlib.closing(sqlite3.connect(Path(database['NAME']).resolve().as_uri()
                                                + '?mode=ro&immutable=1', uri=True)) as db:
            for model in loader.project_state(nodes=sorted(effective)).apps.get_models(include_auto_created=True):
                meta = model._meta
                if not meta.can_migrate(connection):
                    continue
                columns = {row[0] for row in db.execute('SELECT name FROM pragma_table_xinfo(?)', (meta.db_table,))}
                missing = next((field.column for field in meta.local_concrete_fields if field.column not in columns), None)
                if missing:
                    result['schema'] = 'error'
                    result['auto_migrate_safe'] = False
                    # Report only identifiers from the installed historical model, never raw SQLite output.
                    result['diagnostics'].append({'name': 'schema_columns', 'status': 'error',
                                                  'table': meta.db_table, 'column': missing if columns else None})
                    break
        result['atomic_resume_safe'] = (result['auto_migrate_safe'] and not loader.detect_conflicts()
                                        and all(loader.disk_migrations[key].atomic for key in required - applied))
    if startup_only:
        if loader.detect_conflicts():
            result['auto_migrate_safe'] = False
        if (settings.AWCENTER_DEPLOYMENT_MODE == 'development' and result['schema'] == 'ready'
                and result['auto_migrate_safe']):
            result['dev_schema_checked'] = True
        return {key: value for key, value in result.items() if key not in {'migration_plan', 'diagnostics'}}
    # Bind the plan to installed Django and project migration code, without
    # exposing interpreter paths or migration contents in the IPC response.
    sources = {}
    for key, migration in sorted(loader.disk_migrations.items()):
        source = Path(inspect.getfile(type(migration)))
        require_unlinked(source)
        sources['/'.join(key)] = hashlib.sha256(source.read_bytes()).hexdigest()
    result['migration_plan']['source_sha256'] = hashlib.sha256(
        json.dumps(sources, sort_keys=True).encode()).hexdigest()
    for name, configured in (
        ('JIRA', bool(settings.JIRA_URL)), ('DOORS', has_doors_target()),
        ('Teamcenter', bool(settings.TEAMCENTER_BASE_URL)), ('DocProof', bool(settings.DOCPROOF_URL)),
        ('Numarator', bool(settings.NUMARATOR_BASE_URL)),
    ):
        result['diagnostics'].append({
            'name': name, 'status': 'configured' if configured else 'missing',
            'detail': 'Target configured; connectivity requires a separate operator check.' if configured else 'No target configured.',
        })
    result['diagnostics'].append({'name': 'mail', 'status': 'configured' if settings.AWCENTER_MAIL_TRANSPORT == 'django' else 'missing', 'detail': 'Mail transport configuration inspected; no message sent.'})
    return result


ADMIN_INPUT_ERRORS = {
    'invalid_username_format': ('username', 'Kullanıcı adı için bir harf ve ardından beş rakam girin.'),
    'username_taken': ('username', 'Bu kullanıcı adı kullanılıyor. Başka bir kullanıcı adı girin.'),
    'password_too_similar': ('password', 'Parola kullanıcı adınıza çok benziyor. Farklı bir parola seçin.'),
    'password_too_short': ('password', 'En az 8 karakter içeren bir parola girin.'),
    'password_too_common': ('password', 'Bu parola çok yaygın. Tahmin edilmesi daha zor bir parola seçin.'),
    'password_entirely_numeric': ('password', 'Parola yalnız rakamlardan oluşamaz. Bir harf de ekleyin.'),
}


def provision_admin_json(stream) -> dict:
    """Consume a bounded private stdin message; return only a declared status.

    This transport never places credentials in argv, environment, output or a
    temporary file. Only fixed validation codes can cross the IPC boundary.
    """
    try:
        payload = stream.read(16 * 1024 + 1)
        if len(payload) > 16 * 1024:
            raise ValueError
        content = json.loads(payload)
        if (not isinstance(content, dict) or set(content) != {'username', 'password'}
                or any(not isinstance(value, str) or not value for value in content.values())
                or len(content['username']) > 150 or len(content['password']) > 4096):
            raise ValueError
    except (TypeError, ValueError):
        return {'status': 'error', 'code': 'invalid_admin_input'}
    from django.core.exceptions import ValidationError
    try:
        from users.initial_admin import create_initial_admin
        created = create_initial_admin(content['username'], content['password'])
        return {'status': 'created' if created else 'exists'}
    except ValidationError as error:
        for item in getattr(error, 'error_list', ()):
            if getattr(item, 'code', None) in ADMIN_INPUT_ERRORS:
                return {'status': 'error', 'code': item.code}
        return {'status': 'error', 'code': 'backend_unavailable'}
    except Exception:
        return {'status': 'error', 'code': 'backend_unavailable'}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Inspect installation backend without changing state.')
    parser.add_argument('operation', choices=['inspect', 'initial-admin', 'initial-admin-json'])
    arguments = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / 'backend'))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'awcenter.settings')
    sys.dont_write_bytecode = True
    if arguments.operation == 'initial-admin-json':
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                import django
                django.setup()
                result = provision_admin_json(sys.stdin)
        except Exception:
            result = {'status': 'error', 'code': 'backend_unavailable'}
        print(json.dumps(result))
        return int(result['status'] == 'error')
    if arguments.operation == 'initial-admin':
        import django
        django.setup()
        from django.core.management import call_command
        from django.core.management.base import CommandError
        try:
            call_command('provision_initial_admin')
        except (CommandError, EOFError, KeyboardInterrupt):
            print('Initial administrator was not created; check inputs and retry.', file=sys.stderr)
            return 1
        return 0
    try:
        # Imports or third-party app startup must not corrupt the single JSON result.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            result = inspect_backend(startup_only=os.environ.get('AWCENTER_MANAGER_STARTUP_INSPECTION') == '1')
    except Exception:
        result = {'schema': 'error', 'admin_exists': None, 'diagnostics': [{'name': 'backend', 'status': 'error', 'detail': 'Backend configuration or dependency inspection failed; details withheld.'}]}
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
