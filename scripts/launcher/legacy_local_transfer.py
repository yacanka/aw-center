"""Offline data transfer from a verified legacy Local snapshot into a fresh schema."""
from contextlib import closing
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import sys


RUNTIME_TABLES = {
    'django_migrations', 'django_content_type', 'auth_permission', 'django_session',
    'users_email_identity', 'jobs_workerheartbeat', 'compliance_developerresetstate',
}
RELATION_TABLES = {
    'auth_group', 'auth_user_groups', 'auth_group_permissions', 'auth_user_user_permissions',
    'orgs_project', 'orgs_projectroleassignment', 'compliance_documentstatus',
}


class TransferError(Exception):
    pass


def historical_catalog(backend):
    sys.path[:0] = [str(backend), str(backend.parent)]
    from orgs.project_catalog import PROJECT_SELECTION
    from projects.registry import PROJECT_DEFINITIONS

    return {
        slug: {'capabilities': list(definition.capabilities), 'dcc_controller': definition.dcc_controller or '',
               **PROJECT_SELECTION.get(slug, {})}
        for slug, definition in PROJECT_DEFINITIONS.items()
    }


def _identifier(value):
    return '"' + value.replace('"', '""') + '"'


def _rows(database, table, columns, *, optional=False):
    actual = {row[1] for row in database.execute('SELECT * FROM pragma_table_info(?)', (table,))}
    if optional and not actual:
        return []
    if not set(columns) <= actual:
        raise TransferError('source_schema')
    return database.execute(f'SELECT {", ".join(map(_identifier, columns))} FROM {_identifier(table)}').fetchall()


def _reject_unmapped_data(database, supported):
    tables = {row[0] for row in database.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    for table in tables - supported - RUNTIME_TABLES:
        if not table.startswith('sqlite_') and database.execute(f'SELECT 1 FROM {_identifier(table)} LIMIT 1').fetchone():
            raise TransferError('unsupported_records')
    if 'compliance_developerresetstate' in tables and database.execute(
        'SELECT 1 FROM compliance_developerresetstate WHERE active LIMIT 1'
    ).fetchone():
        raise TransferError('active_reset')


def _copy_stable_tables(source, destination, models):
    for model in models:
        table = model._meta.db_table
        columns = [field.column for field in model._meta.local_concrete_fields]
        rows = _rows(source, table, columns, optional=model._meta.model_name == 'jirausercontent')
        if not rows:
            continue
        source_columns = {row[1] for row in source.execute('SELECT * FROM pragma_table_info(?)', (table,))}
        if set(columns) != source_columns:
            raise TransferError('source_schema')
        placeholders = ', '.join(['%s'] * len(columns))
        names = ', '.join(map(_identifier, columns))
        destination.executemany(f'INSERT INTO {_identifier(table)} ({names}) VALUES ({placeholders})', rows)


def _import_accounts(source):
    from django.contrib.auth.models import Group, Permission, User

    groups = {pk: Group.objects.get_or_create(name=name)[0] for pk, name in _rows(source, 'auth_group', ('id', 'name'))}
    permissions = {
        pk: (app, model, code) for pk, app, model, code in source.execute(
            'SELECT p.id, c.app_label, c.model, p.codename FROM auth_permission p '
            'JOIN django_content_type c ON c.id = p.content_type_id'
        )
    }
    users = User.objects.in_bulk()
    for user, group in _rows(source, 'auth_user_groups', ('user_id', 'group_id')):
        users[user].groups.add(groups[group])
    for table, owners, column, relation in (
        ('auth_group_permissions', groups, 'group_id', 'permissions'),
        ('auth_user_user_permissions', users, 'user_id', 'user_permissions'),
    ):
        expected = {key: set() for key in owners}
        for owner, legacy_id in _rows(source, table, (column, 'permission_id')):
            app, model, code = permissions[legacy_id]
            permission = Permission.objects.filter(content_type__app_label=app, content_type__model=model, codename=code).first()
            if permission is None:
                raise TransferError('unsupported_permission')
            expected[owner].add(permission.pk)
        for owner, record in owners.items():
            manager = getattr(record, relation)
            manager.set(expected[owner])
            if set(manager.values_list('pk', flat=True)) != expected[owner]:
                raise TransferError('verification')
    expected = {(user, groups[group].pk) for user, group in _rows(source, 'auth_user_groups', ('user_id', 'group_id'))}
    if set(User.groups.through.objects.values_list('user_id', 'group_id')) != expected:
        raise TransferError('verification')
    return groups, len(expected)


def _import_projects(source, definitions, configuration):
    from orgs.models import CatalogSettings
    from projects.catalog import project_data, save_project, validate_data

    projects = {}
    rows = _rows(source, 'orgs_project', ('id', 'slug', 'name', 'enabled'))
    legacy_config = configuration.get('projects', {})
    if not legacy_config.keys() <= {row[1] for row in rows}:
        raise TransferError('unsupported_configuration')
    for rank, (pk, slug, name, enabled) in enumerate(sorted(rows)):
        if slug not in definitions or enabled not in (0, 1):
            raise TransferError('unsupported_project')
        definition = definitions[slug]
        data = validate_data({**definition, **legacy_config.get(slug, {}), 'slug': slug, 'name': name,
                              'enabled': bool(enabled), 'order': definition.get('order', len(definitions) + rank)})
        if data['name'] != name:
            raise TransferError('unsupported_project')
        project = save_project(data, None, import_id='legacy-local-transfer')
        if project_data(project) != data:
            raise TransferError('verification')
        projects[pk] = project
    if configuration.get('cover_pages'):
        CatalogSettings.objects.create(pk=1, **configuration['cover_pages'])
    return projects


def _import_project_relations(source, projects, groups):
    from compliance.models import DocumentStatus
    from django.utils.dateparse import parse_datetime
    from orgs.models import ProjectRoleAssignment

    roles = _rows(source, 'orgs_projectroleassignment', ('project_id', 'domain', 'role', 'user_id', 'group_id'))
    expected = []
    for project_id, domain, role, user_id, group_id in roles:
        project = projects[project_id]
        if not project.module_links.filter(domain=domain).exists():
            raise TransferError('unsupported_role')
        group = groups[group_id] if group_id is not None else None
        ProjectRoleAssignment.objects.create(project=project, domain=domain, role=role, user_id=user_id, group=group)
        expected.append((project.pk, domain, role, user_id, group.pk if group else None))
    if set(ProjectRoleAssignment.objects.values_list('project_id', 'domain', 'role', 'user_id', 'group_id')) != set(expected):
        raise TransferError('verification')

    statuses = _rows(source, 'compliance_documentstatus', ('id', 'project_id', 'value', 'label', 'created_at'))
    DocumentStatus.objects.all().delete()  # Replace only the generated vocabulary of this fresh target.
    from datetime import UTC
    from uuid import UUID
    for status_id, project_id, value, label, created in statuses:
        date = parse_datetime(created)
        if date.tzinfo is None:
            date = date.replace(tzinfo=UTC)
        DocumentStatus.objects.create(id=status_id, project=projects[project_id], value=value, label=label, created_at=date)
    expected = {(UUID(status_id), projects[project_id].pk, value, label) for status_id, project_id, value, label, _ in statuses}
    if set(DocumentStatus.objects.values_list('id', 'project_id', 'value', 'label')) != expected:
        raise TransferError('verification')
    return len(roles), len(statuses)


def _private_config(path):
    if not path:
        return {}
    from projects.transfers import parse_json

    configuration = parse_json(Path(path).read_bytes())
    fields = {'jira_component', 'aliases', 'dcc_label', 'dcc_template_name', 'mail_template_name', 'numarator_formats'}
    if (not isinstance(configuration, dict) or configuration.get('schema_version') != 1
            or set(configuration) != {'schema_version', 'projects', 'cover_pages'}
            or not isinstance(configuration['projects'], dict)
            or any(not isinstance(record, dict) or set(record) - fields for record in configuration['projects'].values())
            or not isinstance(configuration['cover_pages'], dict)
            or set(configuration['cover_pages']) != {'match_text', 'match_label', 'default_label'}
            or any(not isinstance(value, str) or len(value) > 255 for value in configuration['cover_pages'].values())):
        raise TransferError('unsupported_configuration')
    return configuration


def transfer(snapshot, catalog):
    import django
    django.setup()
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.db import connection, transaction
    from integrations.jira.credential_models import JiraSavedToken
    from integrations.jira.user_content_models import JiraUserContent
    from users.models import UserPreferences

    target = Path.cwd() / 'database.sqlite3'
    if connection.vendor != 'sqlite' or Path(connection.settings_dict['NAME']).resolve() != target or target.stat().st_size:
        raise TransferError('target')
    definitions = json.loads(catalog.read_text(encoding='utf-8'))
    configuration = _private_config(os.environ.get('AWCENTER_LEGACY_PROJECT_CONFIG'))
    models = (User, UserPreferences, JiraSavedToken, JiraUserContent)
    db = snapshot / 'database.sqlite3'
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro&immutable=1', uri=True)) as source:
        _reject_unmapped_data(source, {model._meta.db_table for model in models} | RELATION_TABLES)
        output = StringIO()
        call_command('migrate', interactive=False, verbosity=0, stdout=output, stderr=output)
        with transaction.atomic(), connection.cursor() as cursor:
            _copy_stable_tables(source, cursor, models)
            groups, memberships = _import_accounts(source)
            projects = _import_projects(source, definitions, configuration)
            roles, statuses = _import_project_relations(source, projects, groups)
            cursor.execute('SELECT email, owner_count FROM users_email_identity')
            identity = set(source.execute("SELECT lower(trim(email)), count(*) FROM auth_user WHERE trim(email) <> '' GROUP BY lower(trim(email))"))
            if set(cursor.fetchall()) != identity:
                raise TransferError('verification')
            cursor.execute('PRAGMA foreign_key_check')
            if cursor.fetchone():
                raise TransferError('verification')
            accounts = User.objects.count()
        call_command('check_project_registry', stdout=output, stderr=output)
        call_command('migrate', check_unapplied=True, verbosity=0, stdout=output, stderr=output)
        with closing(sqlite3.connect(target.as_uri() + '?mode=ro', uri=True)) as destination:
            for model in models:
                table = model._meta.db_table
                fields = [field.column for field in model._meta.local_concrete_fields]
                if set(_rows(source, table, fields, optional=True)) != set(_rows(destination, table, fields)):
                    raise TransferError('verification')
    connection.close()
    return {'projects': len(projects), 'accounts': accounts, 'groups': len(groups),
            'roles': roles, 'memberships': memberships, 'statuses': statuses}


if __name__ == '__main__':
    try:
        mode, first, second = sys.argv[1:]
        if mode == 'catalog':
            result = historical_catalog(Path(first))
        elif mode == 'transfer':
            root = Path(__file__).resolve().parents[2]
            sys.path[:0] = [str(root / 'backend'), str(root)]
            result = transfer(Path(first), Path(second))
        else:
            raise TransferError('mode')
    except TransferError as error:
        print(str(error))
        sys.exit(1)
    except (Exception, SystemExit):
        print('validation')
        sys.exit(1)
    print(json.dumps(result))
