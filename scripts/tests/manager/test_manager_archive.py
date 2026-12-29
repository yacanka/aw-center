import base64
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts.launcher.model import LauncherError, Project, Scope
from scripts.launcher.offline_manifest import verify_offline_manifest
from scripts.launcher.process import OperationCancelled, operation_control


def npm_cache_path(data):
    digest = hashlib.sha512(data)
    content = digest.hexdigest()
    return ('sha512-' + base64.b64encode(digest.digest()).decode('ascii'),
            Path('_cacache/content-v2/sha512') / content[:2] / content[2:4] / content[4:])


class ManagerArchivePathTests(unittest.TestCase):
    def test_source_path_accepts_regular_names_and_rejects_windows_device_names(self):
        from scripts.manager.archive import _source_path

        self.assertEqual(_source_path(b'backend/manage.py'), Path('backend/manage.py'))
        for name in ('backend/NUL.py', 'backend/COM¹/valid.py', 'backend/LPT9.txt'):
            with self.subTest(name=name), self.assertRaises(LauncherError):
                _source_path(name.encode('utf-8'))


@unittest.skipUnless(shutil.which('git'), 'Git is required')
class ManagerArchiveTests(unittest.TestCase):
    def setUp(self):
        from scripts.manager import archive

        self.archive = archive
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'checkout'
        self.root.mkdir()
        self.output = self.root.parent / 'project.zip'
        self.git('init', '-q')
        self.git('config', 'user.name', 'Archive Test')
        self.git('config', 'user.email', 'archive@example.invalid')
        self.git('config', 'core.autocrlf', 'false')
        for name in ('launcher.py', 'backend/manage.py', 'requirements.txt',
                     'frontend/package.json', 'frontend/package-lock.json', 'old.py'):
            self.write(name, 'initial\n')
        self.base = self.commit('Base')

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode('utf-8'))

    def git(self, *args):
        # Other suites can restore a partial Git configuration on Windows.
        # Keep this temporary repository independent of runner settings and hooks.
        env = {key: value for key, value in os.environ.items() if not key.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        result = subprocess.run(['git', '-C', str(self.root), *args], capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
        return result.stdout.decode('utf-8').strip()

    def commit(self, subject):
        self.git('add', '--all')
        self.git('commit', '-qm', subject)
        return self.git('rev-parse', 'HEAD')

    def project(self, **values):
        return self.archive.execute('archive-project', self.root,
                                    {'output': str(self.output), 'include_packages': False, **values},
                                    lambda *_: None)

    def changes(self, count, head):
        return self.archive.execute('archive-commits', self.root,
                                    {'output': str(self.output), 'count': count, 'head': head},
                                    lambda *_: None)

    def test_checkout_detection_requires_its_own_root(self):
        self.assertTrue(self.archive.git_available(self.root))
        self.assertFalse(self.archive.git_available(self.root / 'backend'))
        self.assertFalse(self.archive.git_available(self.root.parent))

    def test_migration_recovery_archives_the_latest_matching_complete_source(self):
        from scripts.launcher.installation_state import private_directory
        from scripts.manager.database_repair import prepare_migration_source

        old = 'backend/sample/migrations/0001_old.py'
        self.write(old, 'old migration\n')
        self.commit('Old schema')
        self.write('backend/manage.py', 'latest compatible source\n')
        matching = self.commit('Application fix without migration changes')
        self.git('rm', old)
        self.write('backend/sample/migrations/0001_new.py', 'new migration\n')
        current = self.commit('New baseline')
        self.write('backend/manage.py', 'current working copy\n')
        recovery = private_directory(self.root.parent.resolve() / 'recovery')
        first = private_directory(recovery / 'schema-first')
        second = private_directory(recovery / 'schema-second')
        applied = {('sample', '0001_old'), ('auth', '0001_initial')}
        self.assertIsNone(prepare_migration_source(self.root, first, applied, lambda: None, reuse_only=True))
        self.assertEqual(list(recovery.rglob('AWCenter-source.zip')), [])
        candidate, output = prepare_migration_source(self.root, first, applied, lambda: None)
        self.assertEqual(candidate, matching)
        self.assertEqual(output.parent.parent, recovery)
        with ZipFile(output) as package:
            self.assertEqual(package.read(old), b'old migration\n')
            self.assertEqual(package.read('backend/manage.py'), b'latest compatible source\n')
            self.assertIn('frontend/package-lock.json', package.namelist())
        extracted = self.root.parent / 'extracted'
        self.archive.extract_migration_source(self.root, candidate, output, extracted, lambda: None)
        self.assertEqual((extracted / old).read_bytes(), b'old migration\n')
        changed = self.root.parent / 'changed.zip'
        with ZipFile(output) as original, ZipFile(changed, 'w') as modified:
            for name in original.namelist():
                modified.writestr(name, b'changed' if name == 'backend/manage.py' else original.read(name))
        with self.assertRaisesRegex(LauncherError, 'Git sürümünden farklı'):
            self.archive.extract_migration_source(self.root, candidate, changed, extracted / 'changed', lambda: None)
        self.assertEqual(prepare_migration_source(self.root, second, applied, lambda: None), (candidate, output))
        legacy = output.parent.rename(first / output.parent.name) / output.name
        self.assertEqual(prepare_migration_source(self.root, second, applied, lambda: None, reuse_only=True), (candidate, legacy))
        self.assertEqual(list(recovery.rglob('AWCenter-source.zip')), [legacy])
        self.assertIsNone(prepare_migration_source(self.root, second, applied | {('missing', '0001_old')}, lambda: None))
        self.assertEqual(self.git('rev-parse', 'HEAD'), current)
        self.assertEqual((self.root / 'backend/manage.py').read_bytes(), b'current working copy\n')

    def test_source_only_copies_disk_versions_and_keeps_locks_without_package_tools(self):
        self.write('backend/manage.py', 'working copy\n')
        self.write('new.py', 'untracked\n')
        self.write('scripts/tests/manager/test_manager_example.py', '# tracked test')
        self.git('add', 'scripts/tests/manager/test_manager_example.py')
        self.write('backend/.env.production', 'example private value\n')
        self.git('add', '-f', 'backend/.env.production')
        with patch('scripts.manager.archive._prepare_packages') as prepare:
            self.project()
            prepare.assert_not_called()
        with ZipFile(self.output) as archive:
            self.assertEqual(archive.read('backend/manage.py'), b'working copy\n')
            self.assertIn('frontend/package-lock.json', archive.namelist())
            self.assertIn('scripts/tests/manager/test_manager_example.py', archive.namelist())
            self.assertNotIn('new.py', archive.namelist())
            self.assertNotIn('backend/.env.production', archive.namelist())
            self.assertFalse(any(name.startswith('offline/') for name in archive.namelist()))

    def test_package_only_export_needs_no_git_and_never_includes_source_or_user_files(self):
        self.write('backend/.env', 'private')

        def prepare(project, cache, values, notify):
            self.assertFalse((project.root / 'backend/.env').exists())
            self.assertTrue(values['installed'])
            self.assertEqual(values['source_root'], str(self.root))
            self.assertEqual(project.requirements.read_text(), 'initial\n')
            for name in ('manifest.json', 'wheels/example.whl', 'npm-cache/_cacache/data'):
                (cache / name).parent.mkdir(parents=True, exist_ok=True)
                (cache / name).touch()

        with patch.object(self.archive, 'git_available', side_effect=AssertionError('git')), \
             patch.object(self.archive, '_prepare_packages', side_effect=prepare):
            self.archive.execute('archive-packages', self.root,
                                 {'output': str(self.output), 'installed': True}, lambda *_: None)
        with ZipFile(self.output) as archive:
            self.assertEqual(set(archive.namelist()), {'offline/manifest.json', 'offline/wheels/example.whl',
                                                      'offline/npm-cache/_cacache/data'})

    def test_local_dependency_export_uses_staged_locks_and_excludes_cache_logs(self):
        from scripts.launcher.installation_sources import SourceSettings
        from scripts.launcher import installation_bundle

        local = self.root.parent / 'local'
        wheels, cache = local / 'wheels', local / 'npm-cache'
        wheels.mkdir(parents=True)
        (wheels / 'approved.whl').write_bytes(b'wheel')
        (wheels / 'unrelated.whl').write_bytes(b'other project wheel')
        integrity, package_path = npm_cache_path(b'package')
        _, unrelated = npm_cache_path(b'private package from another project')
        for path, contents in ((package_path, b'package'), (unrelated, b'private package from another project')):
            (cache / path).parent.mkdir(parents=True, exist_ok=True)
            (cache / path).write_bytes(contents)
        (cache / '_cacache/tmp').mkdir()
        (cache / '_cacache/tmp/partial').write_bytes(b'private incomplete data')
        (cache / '_logs').mkdir()
        (cache / '_logs/private.log').write_bytes(b'private diagnostics')
        (cache / '_cacache/index-v5').mkdir()
        (cache / '_cacache/index-v5/request').write_bytes(b'private request data')

        def prepare(project, target, _, notify):
            self.assertNotEqual(project.root, self.root)
            self.assertEqual(project.requirements.read_bytes(), b'staged==1.0\n')
            installation_bundle._prepare_dependencies(project, target, SourceSettings(mode='offline'),
                                                      local_sources=(wheels, cache))

        def capture(arguments, _project, _overrides, **_options):
            if 'download' in arguments:
                destination = Path(arguments[arguments.index('--dest') + 1])
                shutil.copyfile(wheels / 'approved.whl', destination / 'approved.whl')
            stdout = 'staged==1.0\n' if '-c' in arguments else ''
            return subprocess.CompletedProcess([], 0, stdout)

        self.write('requirements.txt', 'staged==1.0\n')
        self.write('frontend/tests/e2e/login.spec.ts', '// tracked test')
        self.git('add', 'frontend/tests/e2e/login.spec.ts')
        self.write('frontend/package-lock.json', json.dumps({'packages': {'node_modules/example': {'integrity': integrity}}}))
        with patch('scripts.manager.archive._prepare_packages', side_effect=prepare), \
             patch.object(installation_bundle, '_npm_argv', return_value=['npm']), \
             patch.object(installation_bundle, '_dependency_toolchain', return_value={}), \
             patch('scripts.launcher.process.required_tool', return_value='node'), \
             patch('scripts.launcher.certificates.package_trust_environment', return_value=nullcontext({})), \
             patch.object(installation_bundle, '_capture', side_effect=capture) as command:
            self.project(include_packages=True)
        commands = [call.args[0] for call in command.call_args_list]
        self.assertTrue(any('download' in args and '--no-index' in args for args in commands))
        self.assertTrue(any('ci' in args and '--offline' in args for args in commands))
        self.assertEqual(commands[-1], ['npm', 'run', 'build'])
        extracted = self.root.parent / 'extracted'
        with ZipFile(self.output) as archive:
            self.assertIn('offline/wheels/approved.whl', archive.namelist())
            self.assertNotIn('frontend/tests/e2e/login.spec.ts', archive.namelist())
            self.assertIn('offline/npm-cache/' + package_path.as_posix(), archive.namelist())
            self.assertNotIn('offline/npm-cache/' + unrelated.as_posix(), archive.namelist())
            self.assertNotIn('offline/wheels/unrelated.whl', archive.namelist())
            self.assertFalse(any(part in name for name in archive.namelist() for part in ('/tmp/', '/_logs/', '/index-v5/')))
            archive.extractall(extracted)
        project = Project(extracted, extracted / 'backend/manage.py', extracted / 'frontend/package.json',
                          extracted / 'requirements.txt')
        verify_offline_manifest(project, Scope(), extracted / 'offline')

    def test_installed_npm_export_reuses_only_locked_tarballs_before_download(self):
        from scripts.launcher import installation_bundle
        from scripts.launcher.installation_sources import SourceSettings

        cached = self.root.parent / 'npm-cache'
        integrity, package_path = npm_cache_path(b'local archive')
        (cached / package_path).parent.mkdir(parents=True)
        (cached / package_path).write_bytes(b'local archive')
        (cached / '_cacache/private').write_bytes(b'private')
        self.write('frontend/package-lock.json', json.dumps({'packages': {'node_modules/a': {'integrity': integrity}}}))
        project = Project(self.root, self.root / 'backend/manage.py', self.root / 'frontend/package.json',
                          self.root / 'requirements.txt')

        def run(args, *_):
            if 'config' in args:
                return subprocess.CompletedProcess([], 0, str(cached))
            self.assertEqual(args[:2], ['npm', 'install'])
            stage = args[args.index('--cache') + 1]
            self.assertEqual((stage / package_path).read_bytes(), b'local archive')
            self.assertFalse((stage / '_cacache/private').exists())
            return subprocess.CompletedProcess([], 0)

        target = self.root.parent / 'export'
        with patch.object(installation_bundle, '_npm_argv', return_value=['npm']), \
             patch.object(installation_bundle, '_capture', side_effect=run):
            installation_bundle._acquire_npm(project, target, SourceSettings(), {}, lock_content_only=True,
                                              npm_command='install', reuse_cache=True)
        self.assertEqual((target / package_path).read_bytes(), b'local archive')

    def test_corporate_npm_acquisition_keeps_the_registry_path_prefix(self):
        from scripts.launcher import installation_bundle
        from scripts.launcher.installation_sources import SourceSettings

        registry = 'https://example.invalid/repository/npm-group/'
        self.write('frontend/package-lock.json', json.dumps({'packages': {'node_modules/pkg': {
            'resolved': 'https://registry.npmjs.org/pkg/-/pkg-1.0.0.tgz', 'integrity': 'locked'}}}))
        project = Project(self.root, self.root / 'backend/manage.py', self.root / 'frontend/package.json',
                          self.root / 'requirements.txt')

        def capture(arguments, staged, _overrides):
            lock = json.loads((staged.root / 'package-lock.json').read_text())
            self.assertEqual(lock['packages']['node_modules/pkg']['resolved'], registry + 'pkg/-/pkg-1.0.0.tgz')
            self.assertIn('--replace-registry-host=never', arguments)
            (Path(arguments[arguments.index('--cache') + 1]) / '_cacache').mkdir(parents=True)
            return subprocess.CompletedProcess([], 0)

        with patch.object(installation_bundle, '_npm_argv', return_value=['npm']), \
             patch.object(installation_bundle, '_capture', side_effect=capture):
            installation_bundle._acquire_npm(project, self.root.parent / 'prepared',
                SourceSettings(mode='corporate', npm_registry_url=registry), {})

    def test_commit_archive_copies_final_blobs_and_reports_rename_and_deletion(self):
        self.git('mv', 'old.py', 'yeni.py')
        self.write('gone.py', 'intermediate only')
        self.write('backend/manage.py', 'committed once')
        first = self.commit('First change')
        (self.root / 'gone.py').unlink()
        self.write('backend/manage.py', 'committed twice')
        tip = self.commit('Second change')
        self.write('backend/manage.py', 'uncommitted')
        with operation_control(threading.Event()):
            self.changes(2, tip)
        with ZipFile(self.output) as archive:
            self.assertEqual(archive.read('files/backend/manage.py'), b'committed twice')
            self.assertEqual(archive.read('files/yeni.py'), b'initial\n')
            self.assertNotIn('files/gone.py', archive.namelist())
            info = json.loads(archive.read('changes.json'))
            self.assertEqual(info['base'], self.base)
            self.assertEqual(info['head'], tip)
            self.assertEqual([entry['id'] for entry in info['commits']], [tip, first])
            self.assertEqual(info['deleted'], ['old.py'])

    def test_changed_gitlink_or_symlink_cannot_be_applied_over_an_existing_link(self):
        blob = self.git('rev-parse', 'HEAD:old.py')
        self.git('update-index', '--add', '--cacheinfo', f'120000,{blob},old.py')
        self.git('commit', '-qm', 'Link in base')
        self.write('old.py', 'ordinary replacement')
        blob = self.git('hash-object', '-w', 'old.py')
        self.git('update-index', '--add', '--cacheinfo', f'100644,{blob},old.py')
        self.git('commit', '-qm', 'Regular file')
        with self.assertRaisesRegex(LauncherError, 'bağlantı'):
            self.changes(1, self.git('rev-parse', 'HEAD'))
        self.assertFalse(self.output.exists())

    def test_shallow_history_with_missing_boundary_emits_no_zip(self):
        self.write('old.py', 'changed')
        tip = self.commit('New tip')
        clone = self.root.parent / 'shallow'
        self.git('clone', '--quiet', '--depth=1', '--', self.root.as_uri(), str(clone))
        self.root = clone
        with self.assertRaisesRegex(LauncherError, 'tam Git geçmişini'):
            self.changes(1, tip)
        self.assertFalse(self.output.exists())

    def test_root_commit_can_be_exported_and_stale_head_is_rejected(self):
        with self.assertRaisesRegex(LauncherError, 'yenileyin'):
            self.changes(1, '0' * 40)
        self.assertFalse(self.output.exists())
        self.changes(1, self.base)
        with ZipFile(self.output) as archive:
            self.assertIsNone(json.loads(archive.read('changes.json'))['base'])

    def test_cancel_and_existing_target_leave_no_partial_archive(self):
        self.output.write_bytes(b'old archive')
        with self.assertRaises(LauncherError):
            self.project()
        self.assertEqual(self.output.read_bytes(), b'old archive')
        self.output.unlink()
        stop = threading.Event()
        stop.set()
        with operation_control(stop), self.assertRaises(OperationCancelled):
            self.project()
        self.assertFalse(self.output.exists())
