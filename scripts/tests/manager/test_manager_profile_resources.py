from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts.launcher.installation_sources import SourceSettings
from scripts.launcher.model import LauncherError
from scripts.tests.launcher_test_support import create_project
from scripts.manager import profile_resources as resources


class ProfileResourceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = create_project(Path(temporary.name).resolve())
        self.values = {'profile': 'dev', 'source_root': str(self.project.root),
                       'python_command': str(Path(sys._base_executable).resolve()), 'source_mode': 'online'}
        self.notifications = []
        self.lock = self.project.frontend / 'package-lock.json'
        self.lock.write_text(json.dumps({'packages': {'': {}, 'node_modules/example': {'version': '2.0.0'}}}))

    def notify(self, kind, text):
        self.notifications.append((kind, text))

    def test_default_and_alternative_target_leave_existing_venv_untouched(self):
        project = resources.selected_project(dict(self.values, python_command=''))
        self.assertEqual(project.venv, self.project.root / '.venv')
        project.venv.mkdir()
        cfg = project.venv / 'pyvenv.cfg'
        cfg.write_text('executable = different-base\n')
        alternate = resources.selected_project(self.values)
        self.assertTrue(alternate.venv.is_relative_to(project.root / '.runtime/venvs'))
        production = resources.selected_project(dict(self.values, profile='prod'))
        self.assertNotEqual(alternate.python, production.python)
        self.assertFalse(alternate.venv.exists())
        cfg.write_text('executable = ' + self.values['python_command'] + '\n')
        self.assertEqual(resources.selected_project(self.values).venv, project.venv)

    def test_check_lists_real_missing_names_and_leaves_fresh_project_untouched(self):
        self.project.requirements.write_text("Demo==1.0\nunused==2 ; python_version < '3'\n")
        with patch.object(resources, 'node_environment', return_value={}) as node, \
                patch.object(resources.toolchain, 'fetch_artifact', side_effect=AssertionError('download')), \
                patch.object(resources, 'capture', side_effect=AssertionError('install')):
            resources.execute('check', self.values, self.notify)
        self.assertIn('Demo 1.0', str(self.notifications))
        self.assertNotIn('unused', str(self.notifications))
        self.assertIn('example@2.0.0', str(self.notifications))
        self.assertFalse(self.project.venv.exists())
        self.assertFalse((self.project.root / '.runtime').exists())
        node.assert_called_once_with(None, verify=True)

    def test_run_path_selection_works_even_if_both_lock_files_are_absent(self):
        self.project.requirements.unlink()
        self.lock.unlink()
        self.project.package_json.unlink()
        self.assertEqual(resources.selected_project(self.values).python, self.project.python)
        with self.assertRaises(LauncherError) as error:
            resources.execute('check', self.values, self.notify)
        for path in (self.project.requirements, self.project.package_json, self.lock):
            self.assertIn(str(path), str(error.exception))

    def test_npm_matches_disk_and_platform_even_with_a_stale_hidden_lock(self):
        windows = {'optional': True, 'version': '2', 'os': ['win32'], 'cpu': ['x64']}
        self.lock.write_text(json.dumps({'packages': {'': {}, 'node_modules/native': windows,
            'node_modules/apple': dict(windows, os=['darwin']), 'node_modules/a/node_modules/b': {'version': '1'}}}))
        root = self.project.frontend / 'node_modules'
        (root / 'native').mkdir(parents=True)
        (root / 'native/package.json').write_text('{"version":"1"}')
        (root / '.package-lock.json').write_bytes(self.lock.read_bytes())
        differences = resources._missing_frontend(self.project)
        self.assertEqual(differences, [resources.PackageDifference('native@2', '1'),
                                      resources.PackageDifference('a/node_modules/b@1', None)])
        resources._report(self.notify, 'Frontend', differences)
        self.assertIn('native@2 (kurulu 1)', str(self.notifications))
        self.assertIn('Eksik (1)', str(self.notifications))

    def test_source_modes_have_separate_inputs_and_no_public_corporate_fallback(self):
        values = dict(self.values, python_index_url='https://python.test/simple', npm_registry_url='')
        self.assertEqual(resources._resource_source(values, 'python'), ['--index-url', 'https://pypi.org/simple'])
        values.update(source_mode='corporate')
        self.assertEqual(resources._resource_source(values, 'python'), ['--index-url', 'https://python.test/simple'])
        with self.assertRaises(LauncherError):
            resources._resource_source(values, 'npm')
        values.update(source_mode='offline', npm_cache_dir=str(self.project.root))
        self.assertEqual(resources._resource_source(values, 'npm'), ['--offline', '--cache', str(self.project.root)])
        with self.assertRaises(LauncherError):
            resources._resource_source(values, 'python')

    def test_corporate_npm_lock_targets_exact_registry_subpath_and_preserves_source_integrity(self):
        package = {'version': '2.0.0', 'integrity': 'sha512-fixture',
                   'resolved': 'https://registry.npmjs.org/@sample/a/-/a-2.0.0.tgz'}
        self.lock.write_text(json.dumps({'packages': {'': {}, 'node_modules/@sample/a': package}}))
        original = self.lock.read_bytes()
        output = self.project.root / 'staged.json'
        registry = 'https://repo.example/repository/npm-group/'
        resources._stage_npm_lock(self.lock, output, registry)
        staged = json.loads(output.read_text())['packages']['node_modules/@sample/a']
        self.assertEqual(staged, {**package, 'resolved': registry + '@sample/a/-/a-2.0.0.tgz'})
        self.assertEqual(self.lock.read_bytes(), original)
        self.assertEqual(resources._resource_source(dict(source_mode='corporate', npm_registry_url=registry), 'npm'),
                         ['--registry', registry, '--replace-registry-host=never'])
        package['resolved'] = 'https://another.example/a.tgz'
        self.lock.write_text(json.dumps({'packages': {'node_modules/@sample/a': package}}))
        with self.assertRaises(LauncherError):
            resources._stage_npm_lock(self.lock, output, registry)

    def _write_wheel(self, wheels, name, requires_python='>=3', dependency=None):
        stem = name.replace('-', '_') + '-1.0'
        with ZipFile(wheels / f'{stem}-py3-none-any.whl', 'w') as wheel:
            prefix = f'{stem}.dist-info/'
            metadata = (f'Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n'
                        f'Requires-Python: {requires_python}\n')
            if dependency:
                metadata += f'Requires-Dist: {dependency}\n'
            wheel.writestr(prefix + 'METADATA', metadata)
            wheel.writestr(prefix + 'WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
            wheel.writestr(prefix + 'RECORD', ''.join(prefix + name + ',,\n' for name in ('METADATA', 'WHEEL', 'RECORD')))

    def test_real_wheel_install_is_local_and_second_install_reuses_exact_versions(self):
        wheels = self.project.root / 'wheels'
        wheels.mkdir()
        self._write_wheel(wheels, 'aw-sample')
        self.project.requirements.write_text('aw-sample==1.0\n')
        self.values.update(source_mode='offline', wheels_dir=str(wheels))
        settings = SourceSettings(mode='offline')
        resources._python_resources(self.project, self.values, settings, self.notify)
        self.assertEqual(resources._missing_python(self.project, self.project.python), [])
        self.project.requirements.write_text('aw-sample==2.0\n')
        self.assertEqual(resources._missing_python(self.project, self.project.python),
                         [resources.PackageDifference('aw-sample==2.0', '1.0')])
        self.project.requirements.write_text('aw-sample==1.0\n')
        self.values.pop('wheels_dir')
        with patch.object(resources, 'capture', wraps=resources.capture) as capture:
            resources._python_resources(self.project, self.values, settings, self.notify)
        self.assertEqual(capture.call_count, 1)
        self.assertIn('check', capture.call_args.args[0])

    def test_offline_installs_around_missing_and_incompatible_wheels_and_resumes(self):
        wheels = self.project.root / 'wheels'
        wheels.mkdir()
        self._write_wheel(wheels, 'aw-first', dependency='aw-absent')
        self._write_wheel(wheels, 'aw-newer', '>=99')
        self._write_wheel(wheels, 'aw-last')
        self.project.requirements.write_text('aw-first==1.0\naw-absent==1.0\naw-newer==1.0\naw-last==1.0\n')
        self.values.update(source_mode='offline', wheels_dir=str(wheels))
        settings = SourceSettings(mode='offline')
        with self.assertRaises(LauncherError) as error:
            resources._python_resources(self.project, self.values, settings, self.notify)
        self.assertEqual(resources._missing_python(self.project, self.project.python), [
            resources.PackageDifference('aw-absent==1.0', None), resources.PackageDifference('aw-newer==1.0', None)])
        self.assertIn('aw-absent==1.0', str(error.exception))
        self.assertIn('aw-newer==1.0', str(error.exception))
        self.assertIn('2/4', str(error.exception))
        self.assertIn('pip check', str(error.exception))

        # The second source only has the repaired wheels. Installed pins must be left alone.
        repaired = self.project.root / 'repaired'
        repaired.mkdir()
        self._write_wheel(repaired, 'aw-absent')
        self._write_wheel(repaired, 'aw-newer')
        self.values.update(wheels_dir=str(repaired))
        with patch.object(resources, 'capture', wraps=resources.capture) as capture:
            resources._python_resources(self.project, self.values, settings, self.notify)
        self.assertEqual(resources._missing_python(self.project, self.project.python), [])
        install, check = [call.args[0] for call in capture.call_args_list]
        self.assertEqual(install[-2:], ['aw-absent==1.0', 'aw-newer==1.0'])
        self.assertIn('--no-index', install)
        self.assertIn('check', check)

    def test_corporate_installs_available_pins_and_reports_partial_result_after_frontend(self):
        index = 'https://python.test/repository/group/simple'
        self.values.update(source_mode='corporate', python_index_url=index)
        self.project.requirements.write_text('aw-first==1.0\nsoupsieve==4.1.4\naw-last==1.0\n')
        mirror = self.project.root / 'mirror'
        mirror.mkdir()
        self._write_wheel(mirror, 'aw-first')
        self._write_wheel(mirror, 'aw-last')
        capture = resources.capture
        calls = []

        def use_local_mirror(command, *args, **kwargs):
            calls.append(command)
            self.assertNotIn('https://pypi.org/simple', command)
            if 'wheel' in command:
                position = command.index('--index-url')
                self.assertEqual(command[position + 1], index)
                if 'soupsieve==4.1.4' in command:
                    return subprocess.CompletedProcess([], 1, '',
                        'ERROR: Ignored the following versions that require a different python version: '
                        '4.1.4 Requires-Python >=3.11.5\nERROR: No matching distribution found for soupsieve==4.1.4\n'
                        'private diagnostic https://private.invalid/path')
                command = [*command[:position], '--no-index', '--find-links', mirror, *command[position + 2:]]
            if 'install' in command:
                self.assertIn('--no-index', command)
                self.assertNotIn('soupsieve==4.1.4', command)
            return capture(command, *args, **kwargs)

        with patch.object(resources, 'capture', side_effect=use_local_mirror), \
                patch.object(resources, '_frontend_resources') as frontend, \
                patch.object(resources, 'package_trust_environment', return_value=nullcontext({})):
            with self.assertRaises(LauncherError) as error:
                resources.execute('install', self.values, self.notify)
        frontend.assert_called_once()
        self.assertEqual(resources._missing_python(self.project, self.project.python),
                         [resources.PackageDifference('soupsieve==4.1.4', None)])
        self.assertEqual(len(list((self.project.venv / 'manager-wheels').glob('*.whl'))), 2)
        self.assertIn('check', calls[-1])
        self.assertIn('2/3', str(error.exception))
        self.assertIn('soupsieve==4.1.4', str(error.exception))
        output = str(self.notifications) + str(error.exception)
        self.assertNotIn('private', output)
        self.assertNotIn('Paket kurulumu tamamlandı.', output)

    def test_unnamed_package_failures_are_isolated_without_forwarding_pip_output(self):
        pins = ['aw-first==1.0', 'aw-bad==1.0', 'aw-last==1.0']
        self.project.requirements.write_text('\n'.join(pins))
        settings = SourceSettings(progress=lambda text: self.notify('status', text))
        for diagnostic in ('error: metadata-generation-failed', 'ERROR: HTTP error 404 while getting a wheel',
                           "ERROR: Wheel 'aw-bad' located at some-location is invalid."):
            with self.subTest(diagnostic=diagnostic):
                self.notifications.clear()
                def run(command, *args, **kwargs):
                    if pins[1] in command:
                        return subprocess.CompletedProcess([], 1, '', diagnostic + '\nprivate diagnostic')
                    return subprocess.CompletedProcess([], 0)

                with patch.object(resources, 'capture', side_effect=run):
                    ready = resources._pip_batch(self.project, settings, {}, ['wheel', '--no-deps'],
                                                 pins, 'Python paket edinimi')
                self.assertEqual(ready, [pins[0], pins[2]])
                self.assertIn('aw-bad==1.0', str(self.notifications))
                self.assertNotIn('private', str(self.notifications))

    def test_source_system_and_integrity_failures_do_not_trigger_per_package_retries(self):
        for reason in ('SSLError', 'hash mismatch', 'No space left on device', 'ReadTimeoutError',
                       'WARNING: 401 Error, Credentials not correct for https://private.invalid/simple/'):
            with self.subTest(reason=reason):
                result = subprocess.CompletedProcess([], 1, '', reason + '\nERROR: No matching distribution found for Django==5.2')
                with patch.object(resources, 'capture', return_value=result) as run:
                    with self.assertRaises(resources.PackageCommandError) as error:
                        resources._pip_batch(self.project, SourceSettings(), {}, ['wheel', '--no-deps'],
                                             ['Django==5.2', 'aw-last==1.0'], 'Python paket edinimi')
                run.assert_called_once()
                self.assertNotIn('private', str(error.exception))

    def test_cancel_during_package_recovery_stops_before_the_next_attempt(self):
        result = subprocess.CompletedProcess([], 1, '', 'ERROR: No matching distribution found for Django==5.2')
        with patch.object(resources, 'capture', return_value=result) as run, \
                patch.object(resources, 'check_cancelled', side_effect=[None, resources.OperationCancelled()]):
            with self.assertRaises(resources.OperationCancelled):
                resources._pip_batch(self.project, SourceSettings(), {}, ['wheel', '--no-deps'],
                                     ['Django==5.2', 'aw-last==1.0'], 'Python paket edinimi')
        run.assert_called_once()

    def test_no_available_wheel_does_not_start_an_empty_install_or_report_success(self):
        self.project.python.parent.mkdir(parents=True)
        self.project.python.touch()
        missing = [resources.PackageDifference('Django==5.2', '5.1')]
        failure = subprocess.CompletedProcess([], 1, '', 'ERROR: No matching distribution found for Django==5.2')
        with patch.object(resources, '_missing_python', return_value=missing), \
                patch.object(resources, 'package_trust_environment', return_value=nullcontext({})), \
                patch.object(resources, 'capture', side_effect=[failure, subprocess.CompletedProcess([], 0)]) as run:
            with self.assertRaisesRegex(LauncherError, '0/1.*Django==5.2'):
                resources._python_resources(self.project, self.values, SourceSettings(), self.notify)
        self.assertEqual([call.args[0][3] for call in run.call_args_list], ['wheel', 'check'])

    def test_default_install_uses_existing_tree_without_a_lock_or_inventory(self):
        self.lock.rename(self.lock.with_suffix('.old'))
        tools = {'AWCENTER_MANAGED_NODE': 'node', 'AWCENTER_MANAGED_NPM_CLI': 'npm.js'}
        with patch.object(resources, 'node_environment', return_value=tools), \
                patch.object(resources, 'capture', return_value=subprocess.CompletedProcess([], 0)) as run, \
                patch.object(resources, '_missing_frontend', side_effect=AssertionError('inventory')), \
                patch.object(resources, 'package_trust_environment', return_value=nullcontext(tools)):
            resources._frontend_resources(self.project, dict(self.values, profile='prod'), SourceSettings(), self.notify)
        command = run.call_args.args[0]
        self.assertEqual(command[2:6], ['install', '--no-save', '--prefix', self.project.frontend])

    def test_clean_install_runs_even_when_already_installed_and_publishes_on_success(self):
        target = self.project.frontend / 'node_modules/example'
        target.mkdir(parents=True)
        (target / 'package.json').write_text('{"version":"2.0.0"}')
        tools = {'AWCENTER_MANAGED_NODE': 'node', 'AWCENTER_MANAGED_NPM_CLI': 'npm.js'}
        (self.project.root / '_cacache').mkdir()
        values = dict(self.values, profile='prod', npm_ci=True, source_mode='offline', npm_cache_dir=str(self.project.root))

        def install(command, *_args):
            self.assertEqual(command[2], 'ci')
            self.assertIn('--offline', command)
            stage = command[command.index('--prefix') + 1]
            self.assertNotEqual(stage, self.project.frontend)
            self.assertTrue(target.is_dir())
            (stage / 'node_modules').mkdir()
            (stage / 'node_modules/clean').touch()
            return subprocess.CompletedProcess([], 0)

        with patch.object(resources, 'node_environment', return_value=tools), \
                patch.object(resources, 'capture', side_effect=install):
            resources._frontend_resources(self.project, values, SourceSettings(mode='offline'), self.notify)
        self.assertTrue((target.parent / 'clean').is_file())

    def test_failed_npm_install_keeps_working_tree(self):
        target = self.project.frontend / 'node_modules'
        target.mkdir()
        valuable = target / 'existing'
        valuable.write_text('preserve')
        settings = SourceSettings(mode='offline')
        self.values.update(source_mode='offline', npm_cache_dir=str(self.project.root), npm_ci=True)
        (self.project.root / '_cacache').mkdir()
        with patch.object(resources, 'node_environment', return_value={
                'AWCENTER_MANAGED_NODE': 'node', 'AWCENTER_MANAGED_NPM_CLI': 'npm.js'}), \
                patch.object(resources, '_python_resources'), \
                patch.object(resources, 'capture', return_value=subprocess.CompletedProcess(
                    [], 1, '', 'npm error code ENOTCACHED\nnpm error https://private.invalid/secret')):
            with self.assertRaises(LauncherError) as error:
                resources.execute('install', self.values, self.notify)
        self.assertIn('ENOTCACHED', str(error.exception))
        self.assertIn('package-lock.json dosyasıyla hazırlanmış npm önbelleğini seçin', str(error.exception))
        self.assertNotIn('private.invalid', str(error.exception))
        self.assertEqual(valuable.read_text(), 'preserve')

    def test_run_resolves_node_without_spawning_or_installing_anything(self):
        node = self.project.root / 'node.exe'
        npm = self.project.root / 'npm-cli.js'
        node.touch()
        npm.touch()
        with patch.object(resources, '_managed_tool', return_value=None), \
                patch.object(resources.system_node, '_candidates', return_value=[node]), \
                patch.object(resources.system_node, '_npm_candidates', return_value=[npm]), \
                patch.object(resources.system_node, 'validate_node', side_effect=AssertionError('probe')), \
                patch.object(resources, '_install_tool', side_effect=AssertionError('install')):
            self.assertEqual(resources.node_environment()['AWCENTER_MANAGED_NPM_CLI'], str(npm))

    def test_local_renderer_runs_on_install_with_current_packages_and_never_on_check_or_prod(self):
        target = self.project.frontend / 'node_modules/example'
        target.mkdir(parents=True)
        (target / 'package.json').write_text('{"version":"2.0.0"}')
        tools = {'AWCENTER_MANAGED_NODE': 'node', 'AWCENTER_MANAGED_NPM_CLI': 'npm-cli.js'}
        with patch.object(resources, 'node_environment', return_value=tools), \
                patch.object(resources, '_install_frontend') as install, \
                patch.object(resources, '_prepare_renderer') as prepare:
            resources._frontend_resources(self.project, self.values, None, self.notify)
            install.assert_not_called()
            resources._frontend_resources(self.project, dict(self.values, profile='prod'), SourceSettings(), self.notify)
            prepare.assert_not_called()
            resources._frontend_resources(self.project, self.values, SourceSettings(), self.notify)
            prepare.assert_called_once_with(self.project, tools, self.notify)
            self.assertEqual(install.call_count, 2)

    def test_install_remembers_later_valid_node_for_probe_free_run(self):
        old, valid = self.project.root / 'old-node.exe', self.project.root / 'valid-node.exe'
        cli = self.project.root / 'npm-cli.js'
        for path in (old, valid, cli):
            path.touch()
        self.lock.write_text('{"packages":{"":{}}}')
        with patch.object(resources, 'worker_directory', return_value=self.project.root), \
                patch.object(resources, '_install_frontend'), \
                patch.object(resources, '_managed_tool', return_value=None), \
                patch.object(resources.system_node, '_candidates', side_effect=lambda: iter([old, valid])), \
                patch.object(resources.system_node, '_npm_candidates', return_value=[cli]), \
                patch.object(resources.system_node, 'find_npm_cli', return_value=cli), \
                patch.object(resources.system_node, 'validate_node', side_effect=[
                    resources.system_node.SystemNodeError('version'), valid]) as probe:
            resources._frontend_resources(self.project, dict(self.values, profile='prod'), SourceSettings(), self.notify)
            self.assertEqual(resources.node_environment()['AWCENTER_MANAGED_NODE'], str(valid))
            self.assertEqual(probe.call_count, 2)

    def test_renderer_failure_with_existing_output_does_not_report_ready(self):
        script = self.project.frontend / 'scripts/build-mermaid-renderer.mjs'
        script.parent.mkdir()
        script.touch()
        output = self.project.frontend / '.cache/mermaid/renderer.js'
        output.parent.mkdir(parents=True)
        output.write_text('old')
        with patch.object(resources, 'controlled_run', return_value=subprocess.CompletedProcess([], 1)) as run:
            with self.assertRaisesRegex(LauncherError, 'Mermaid'):
                resources._prepare_renderer(self.project, {'AWCENTER_MANAGED_NODE': 'node'}, self.notify)
        self.assertEqual(run.call_args.args[0], ['node', str(script), '--dev'])
        self.assertEqual(run.call_args.kwargs['cwd'], self.project.frontend)

    def test_other_ecosystem_is_checked_when_python_missing(self):
        with patch.object(resources, '_python_resources', side_effect=LauncherError('Python eksik')), \
                patch.object(resources, '_frontend_resources') as frontend:
            with self.assertRaisesRegex(LauncherError, 'Python eksik'):
                resources.execute('check', self.values, self.notify)
        frontend.assert_called_once()

    def test_python_choices_include_other_installed_minors_and_de_duplicate(self):
        paths = [self.project.root / name for name in ('first', 'second', 'alias')]
        versions = {(paths[0]): ((3, 15, 1), paths[0]), paths[1]: ((3, 11, 4), paths[1]),
                    paths[2]: ((3, 11, 4), paths[1])}
        with patch.object(resources, '_python_candidates', return_value=paths), \
                patch.object(resources, '_python_hint', side_effect=versions.get):
            self.assertEqual([path for label, path in resources.python_choices()], [str(paths[1]), str(paths[0])])

    @unittest.skipUnless(os.name == 'nt', 'Windows console creation flags')
    def test_python_discovery_does_not_create_a_console_outside_a_worker(self):
        with patch.object(resources, 'controlled_run') as run:
            resources._run(['python.exe', '--version'])
        self.assertEqual(run.call_args.kwargs.get('creationflags'), subprocess.CREATE_NO_WINDOW)
