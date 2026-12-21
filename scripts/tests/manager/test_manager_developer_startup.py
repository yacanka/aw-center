"""Developer Manager observations never authorize an unchecked startup."""
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.launcher import installation, installation_dependencies as packages
from scripts.launcher import installation_profiles as profiles
from scripts.launcher.model import LauncherError
from scripts.manager import ensure, inspection, operations
from scripts.tests.manager import test_manager_inspection_reuse as fixtures


class ManagerImportTests(unittest.TestCase):
    def test_fresh_imports_do_not_depend_on_action_dispatch(self):
        program = """
import importlib, sys
for blocked in sys.argv[2:]:
    sys.modules['scripts.manager.' + blocked] = None
importlib.import_module('scripts.manager.' + sys.argv[1])
"""
        for module, blocked in (
            ('project_setup', ['operations', 'inspection', 'ensure']),
            ('inspection', ['operations', 'ensure']),
            ('ensure', ['operations']),
        ):
            with self.subTest(module=module):
                subprocess.run([sys.executable, '-B', '-c', program, module, *blocked],
                               cwd=Path(__file__).resolve().parents[3], check=True, timeout=15)


class DeveloperStartupTests(unittest.TestCase):
    setUp = fixtures.InspectionReuseTests.setUp

    def prepared(self):
        profile = profiles.provision_profile(self.project, 'dev', self.home)
        self.project.python.parent.mkdir(parents=True, exist_ok=True)
        self.project.python.touch()
        modules = self.project.frontend / 'node_modules'
        (modules / 'vite/bin').mkdir(parents=True)
        (modules / 'vite/bin/vite.js').write_bytes(b'installed frontend')
        (modules / '.package-lock.json').write_text('{}')
        lock = self.project.frontend / 'package-lock.json'
        lock.write_text('{}')
        packages.dependency_stage(self.project.venv, self.project.requirements, lambda: None)
        packages.dependency_stage(modules, lock, lambda: None)
        return profile

    def args(self, **values):
        args = operations.arguments({'action': 'ensure', 'source_root': str(self.project.root),
                                     'source_selection': 'explicit', 'validation_policy': 'developer', **values})
        args.source_root = str(self.project.root)
        args.progress = lambda _: None
        return args

    def execute(self, **values):
        events = []
        operations.execute({'action': 'ensure', 'source_root': str(self.project.root),
                            'source_selection': 'explicit', 'validation_policy': 'developer', **values},
                           events.append, lambda: None, threading.Event())
        return events

    def test_worker_rejects_invalid_policy_before_storage_or_dispatch(self):
        for values in ({'validation_policy': 'fast'}, {'profile': 'unknown'},
                       {'source_selection': 'invalid'}, {'source_root': 'bad\npath'}, {'source_root': None},
                       {'validation_policy': None}):
            with self.subTest(values=values), patch.object(operations, '_dispatch') as dispatch:
                events = self.execute(**values)
                dispatch.assert_not_called()
                self.assertEqual(events[-1], {'type': 'done', 'ok': False}, events)
                self.assertFalse(self.home.exists())

    def test_missing_policy_keeps_managed_default(self):
        self.assertEqual(operations.arguments({'action': 'inspect'}).validation_policy, 'managed')

    def test_worker_accepts_developer_with_no_source_override(self):
        args = operations.arguments({'action': 'inspect', 'validation_policy': 'developer'})
        self.assertEqual(args.source_selection, 'automatic')
        self.assertEqual(args.validation_policy, 'developer')

    def test_inspection_only_reads_bounded_metadata_without_any_probe(self):
        self.prepared()
        events = []
        with patch.object(inspection, 'require_windows'), \
             patch.object(inspection, 'installation_home', return_value=self.home), \
             patch.object(installation, 'inspect_toolchain', side_effect=AssertionError('runtime probe')), \
             patch.object(installation, '_core_checks', side_effect=AssertionError('backend checks')), \
             patch.object(packages, '_package_inventory', side_effect=AssertionError('inventory')), \
             patch('scripts.launcher.discovery.bounded_matches', side_effect=AssertionError('source inventory')), \
             patch('scripts.launcher.runtime_selection.tool_choices', side_effect=AssertionError('runtime selection')), \
             patch('scripts.launcher.installation.require_windows'):
            inspection.inspect_profile(self.args(action='inspect'), events.append)
        self.assertEqual(events[-1]['status'], 'stopped')
        self.assertEqual(events[-1]['validation_policy'], 'developer')
        self.assertEqual(events[-1]['detail'], 'Profil kayıtlı.')

    def test_uninstalled_inspection_does_not_probe_tool_choices(self):
        events = []
        with patch.object(inspection, 'require_windows'), \
             patch.object(inspection, 'installation_home', return_value=self.home), \
             patch('scripts.launcher.runtime_selection.tool_choices', side_effect=AssertionError('runtime selection')):
            inspection.inspect_profile(self.args(action='inspect'), events.append)
        self.assertEqual(events[-1]['status'], 'not_installed')
        self.assertIn('İlk kurulum', events[-1]['detail'])
        self.assertFalse(self.home.exists())

    def test_automatic_developer_inspection_reports_recorded_source(self):
        self.prepared()
        args = self.args(action='inspect', source_selection='automatic')
        args.source_root = str(self.root / 'different-media')
        events = []
        with patch.object(inspection, 'require_windows'), \
             patch.object(inspection, 'installation_home', return_value=self.home), \
             patch('scripts.launcher.installation.require_windows'):
            inspection.inspect_profile(args, events.append)
        self.assertEqual(events[-1]['status'], 'stopped')
        self.assertEqual(events[-1]['source_root'], str(self.project.root))

    def test_read_only_inspection_does_not_require_action_handlers(self):
        self.prepared()
        args = self.args(action='inspect', source_selection='automatic')
        args.source_root = str(self.root / 'other-media')
        events = []
        with patch.dict('sys.modules', {'scripts.manager.operations': None, 'scripts.manager.ensure': None}), \
             patch.object(inspection, 'require_windows'), \
             patch.object(inspection, 'installation_home', return_value=self.home):
            inspection.inspect_profile(args, events.append)
        self.assertEqual(events[-1]['status'], 'stopped')
        self.assertEqual(events[-1]['source_root'], str(self.project.root))

    def test_inspection_rejects_oversized_metadata_before_loading_profile(self):
        self.prepared()
        (self.home / 'config/dev.profile.json').write_bytes(b' ' * (64 * 1024 + 1))
        with patch.object(inspection, 'require_windows'), \
             patch.object(inspection, 'installation_home', return_value=self.home), \
             patch.object(inspection, 'load_profile', side_effect=AssertionError('unbounded read')):
            with self.assertRaises(LauncherError):
                inspection.inspect_profile(self.args(action='inspect'), lambda _: None)

    def test_developer_source_does_not_require_release_equality_or_walk(self):
        for action in ('start', 'inspect', 'doctor', 'provision'):
            with self.subTest(action=action), \
                 patch.object(operations.sys, 'frozen', True, create=True), \
                 patch('scripts.launcher.installation.require_windows'), \
                 patch('scripts.manager.payload.verify_source_payload', side_effect=AssertionError('release equality')), \
                 patch('scripts.launcher.discovery.bounded_matches', side_effect=AssertionError('source inventory')):
                project = operations._project_for(action, self.args())
            self.assertEqual(project, self.project)

    def test_managed_frozen_source_still_requires_release_equality(self):
        with patch.object(operations.sys, 'frozen', True, create=True), \
             patch('scripts.launcher.installation.require_windows'), \
             patch('scripts.manager.payload.verify_source_payload', side_effect=LauncherError('changed')) as verify:
            with self.assertRaises(LauncherError):
                operations._project_for('start', self.args(validation_policy='managed'))
        verify.assert_called_once()
        self.assertEqual(verify.call_args.args, (self.project.root,))
        self.assertIn('local_state', verify.call_args.kwargs)

    def test_ready_ensure_uses_fresh_backend_without_inventory_or_install(self):
        self.prepared()
        ready = {'schema': 'ready', 'admin_exists': True, 'auto_migrate_safe': True}
        def start_profile(project, name, **options):
            options['on_ready'](profiles.load_profile(project, name, self.home))
        with patch.object(operations, '_project_for', return_value=self.project), \
             patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]) as runtime, \
             patch.object(packages, '_package_inventory', side_effect=AssertionError('inventory')), \
             patch.object(installation, 'backend_inspection', return_value=ready) as backend, \
             patch.object(installation, 'provision', side_effect=AssertionError('installation')), \
             patch.object(installation, 'start_profile', side_effect=start_profile) as start:
            events = self.execute()
        self.assertEqual(events[-1], {'type': 'done', 'ok': True}, events)
        backend.assert_called_once()
        self.assertEqual(runtime.call_args.kwargs['verify'], False)
        self.assertEqual(start.call_args.kwargs['validation_policy'], 'developer')
        ready_index = next(index for index, event in enumerate(events) if event['type'] == 'ready')
        metrics = events[ready_index - 1]
        self.assertEqual(metrics['type'], 'startup-work')
        self.assertEqual(metrics['policy'], 'developer')
        self.assertTrue(all(value == 0 for value in metrics['counts'].values()))
        self.assertEqual(next(event['validation_policy'] for event in events if event['type'] == 'resources'),
                         'developer')

    def test_automatic_developer_start_uses_recorded_source_without_inventory(self):
        self.prepared()
        started = []
        def start_profile(project, name, **options):
            started.append(project.root)
            self.assertEqual(options['validation_policy'], 'developer')
            options['on_ready'](profiles.load_profile(project, name, self.home))
        with patch('scripts.launcher.installation.require_windows'), \
             patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
             patch.object(packages, '_package_inventory', side_effect=AssertionError('inventory')), \
             patch.object(installation, 'backend_inspection', return_value={
                 'schema': 'ready', 'admin_exists': True, 'auto_migrate_safe': True}), \
             patch.object(installation, 'provision', side_effect=AssertionError('installation')), \
             patch.object(installation, 'start_profile', side_effect=start_profile):
            events = self.execute(source_selection='automatic', source_root='')
        self.assertEqual(events[-1], {'type': 'done', 'ok': True}, events)
        self.assertEqual(started, [self.project.root])

    def test_configured_open_checks_packages_and_dev_schema_once_under_the_start_leases(self):
        from scripts.launcher import resource_locks

        self.prepared()
        package_leases = []
        def check_packages(*args, **options):
            package_leases.append(bool(resource_locks._held.get()))
            return packages.dependency_checks(*args, **options)

        with patch.object(operations, '_project_for', return_value=self.project), \
             patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
             patch.object(installation, 'dependency_checks', side_effect=check_packages), \
             patch.object(installation, 'backend_inspection', return_value={
                 'schema': 'ready', 'admin_exists': True, 'auto_migrate_safe': True, 'dev_schema_checked': True}) as backend, \
             patch.object(installation, 'start_profile') as start:
            events = self.execute()

        self.assertEqual(events[-1], {'type': 'done', 'ok': True}, events)
        self.assertEqual(package_leases, [True])
        self.assertTrue(backend.call_args.kwargs['startup_only'])
        self.assertTrue(start.call_args.kwargs['dev_schema_checked'])

    def test_native_dev_schema_gate_runs_unless_the_project_probe_completed_that_check(self):
        self.prepared()
        for checked in (True, False):
            state = {'schema': 'ready', 'admin_exists': True, 'auto_migrate_safe': True}
            if checked:
                state['dev_schema_checked'] = True
            with self.subTest(checked=checked), \
                 patch.object(operations, '_project_for', return_value=self.project), \
                 patch.object(installation, 'require_windows'), \
                 patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
                 patch('scripts.launcher.toolchain.toolchain_environment', return_value={}), \
                 patch('scripts.launcher.installation_features.feature_environment', return_value={}), \
                 patch.object(installation, 'backend_inspection', return_value=state), \
                 patch.object(installation, '_django') as django, patch.object(installation.runtime, 'dev') as dev:
                events = self.execute()
            self.assertEqual(events[-1], {'type': 'done', 'ok': True}, events)
            self.assertEqual([call.args[2] for call in django.call_args_list], [] if checked else [['migrate', '--check']])
            dev.assert_called_once()

    def test_write_access_probes_wait_until_preparation_is_needed(self):
        from scripts.launcher import installation_state as storage

        self.prepared()
        with patch.object(operations, '_project_for', return_value=self.project), \
             patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
             patch.object(installation, 'backend_inspection', return_value={'schema': 'ready', 'admin_exists': True}), \
             patch.object(storage, '_probe_writable', wraps=storage._probe_writable) as writes, \
             patch.object(installation, 'provision') as provision, patch.object(installation, 'start_profile'):
            self.assertEqual(self.execute()[-1], {'type': 'done', 'ok': True})
            writes.assert_not_called()
            provision.assert_not_called()
            (self.project.frontend / 'package-lock.json').write_text('{"changed":true}')
            self.assertEqual(self.execute()[-1], {'type': 'done', 'ok': True})
            self.assertEqual([call.args[0] for call in writes.call_args_list], [self.home, self.home / 'config'])
            provision.assert_called_once()

    def test_selected_asset_set_compares_manifests_before_requesting_an_import(self):
        import hashlib
        import json
        from scripts.launcher import installation_bundle as bundle, installation_features as features

        profile = self.prepared()
        source = self.root / 'assets'
        payload = source / 'document-templates/cover.docx'
        payload.parent.mkdir(parents=True)
        payload.write_bytes(b'approved template')
        manifest = {'format_version': 1, 'asset_set': profile['asset_set'], 'artifacts': [
            {'path': 'document-templates/cover.docx', 'size': payload.stat().st_size,
             'sha256': hashlib.sha256(payload.read_bytes()).hexdigest()}]}
        selected = source / bundle.ASSET_MANIFEST
        selected.write_text(json.dumps(manifest))
        destination = features.import_asset_set(source, self.home)
        args = self.args(assets=str(source))
        with patch.object(bundle, 'install_inventory', wraps=bundle.install_inventory) as inventory:
            self.assertFalse(ensure._optional_changes(profile, args))
            inventory.assert_not_called()
            self.assertFalse(ensure._optional_changes(profile, self.args(assets=str(source), validation_policy='managed')))
            inventory.assert_called_once()
            manifest['artifacts'][0]['sha256'] = '0' * 64
            selected.write_text(json.dumps(manifest))
            self.assertTrue(ensure._optional_changes(profile, args))
            with self.assertRaises(LauncherError):
                features.import_asset_set(source, self.home)
        self.assertEqual((destination / 'document-templates/cover.docx').read_bytes(), b'approved template')

    def test_changed_lock_selects_preparation_for_only_affected_dependency(self):
        self.prepared()
        (self.project.frontend / 'package-lock.json').write_text('{"changed":true}')
        with patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
             patch.object(packages, '_package_inventory', side_effect=AssertionError('inventory')), \
             patch.object(installation, 'backend_inspection', return_value={'schema': 'ready', 'admin_exists': True}):
            self.assertTrue(ensure.needs_preparation(self.project, self.args()))
            checks = packages.dependency_checks(self.project, developer=True, verify=False)
        self.assertEqual([(row['name'], row['status']) for row in checks],
                         [('python-packages', 'ready'), ('frontend-packages', 'missing')])

    def test_managed_start_rejects_missing_frontend_output_before_backend_probe(self):
        self.prepared()
        (self.project.frontend / 'node_modules/vite/bin/vite.js').unlink()
        with patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
             patch.object(installation, 'backend_inspection') as backend:
            with self.assertRaises(packages.DependencyIntegrityError):
                ensure.needs_preparation(self.project, self.args(validation_policy='managed'))
        backend.assert_not_called()

    def test_developer_start_prepares_missing_frontend_output_without_inventory(self):
        self.prepared()
        (self.project.frontend / 'node_modules/vite/bin/vite.js').unlink()
        with patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
             patch.object(packages, '_package_inventory', side_effect=AssertionError('inventory')), \
             patch.object(installation, 'backend_inspection',
                          return_value={'schema': 'ready', 'admin_exists': True}):
            self.assertTrue(ensure.needs_preparation(self.project, self.args()))

    def test_package_repair_requires_explicit_developer_manager_start(self):
        profiles.provision_profile(self.project, 'dev', self.home)
        tools = {'AWCENTER_MANAGED_PYTHON': str(self.root / 'managed-python.exe')}
        class PackagesReached(Exception):
            pass
        for policy, manager_ensure, repair in ((None, True, False), ('managed', True, False),
                                                ('developer', True, True), ('developer', False, False)):
            with self.subTest(policy=policy, manager_ensure=manager_ensure):
                args = self.args(install_python=True, install_node=True, source_mode='offline')
                if policy is None:
                    del args.validation_policy
                else:
                    args.validation_policy = policy
                args.manager_ensure = manager_ensure
                with patch.object(installation, 'require_windows'), \
                     patch.object(installation, 'installation_home', return_value=self.home), \
                     patch.object(installation, 'ensure_toolchain', return_value=tools), \
                     patch.object(installation, 'install_dependencies', side_effect=PackagesReached) as install:
                    with self.assertRaises(PackagesReached):
                        installation._provision(self.project, args)
                self.assertEqual(install.call_args.kwargs.get('repair_packages', False), repair)
                self.assertEqual(install.call_args.kwargs['repair_venv'], manager_ensure)

    def test_under_lease_backend_changes_replan_and_do_not_start(self):
        self.prepared()
        args = self.args()
        for changed in ({'schema': 'pending', 'admin_exists': True},
                        {'schema': 'ready', 'admin_exists': False}):
            with self.subTest(changed=changed), \
                 patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
                 patch.object(packages, '_package_inventory', side_effect=AssertionError('inventory')), \
                 patch.object(installation, 'backend_inspection', side_effect=[
                     {'schema': 'ready', 'admin_exists': True}, changed]) as backend, \
                 patch.object(operations, '_run_lifecycle') as start:
                self.assertFalse(ensure.needs_preparation(self.project, args))
                with self.assertRaises(ensure.Replan):
                    ensure.claimed(self.project, 'start', args, lambda _: None, run_lifecycle=start)
                self.assertEqual(backend.call_count, 2)
                start.assert_not_called()

    def test_lock_change_after_initial_decision_replans_under_the_lease(self):
        self.prepared()
        args = self.args()
        with patch('scripts.launcher.toolchain.inspect_toolchain', return_value=[]), \
             patch.object(packages, '_package_inventory', side_effect=AssertionError('inventory')), \
             patch.object(installation, 'backend_inspection', return_value={'schema': 'ready', 'admin_exists': True}), \
             patch.object(operations, '_run_lifecycle') as start:
            self.assertFalse(ensure.needs_preparation(self.project, args, before_lock=True))
            self.project.requirements.write_text('Django==5.3\n')
            with self.assertRaises(ensure.Replan) as change:
                ensure.claimed(self.project, 'start', args, lambda _: None, run_lifecycle=start)
        self.assertEqual(change.exception.action, 'provision')
        start.assert_not_called()

    def test_doctor_request_still_verifies_runtime_and_dependency_bytes(self):
        self.prepared()
        with patch.object(operations, '_project_for', return_value=self.project), \
             patch.object(installation, 'installation_home', return_value=self.home), \
             patch.object(installation, 'inspect_toolchain', return_value=[]) as runtime, \
             patch.object(packages, '_package_inventory', wraps=packages._package_inventory) as inventories, \
             patch.object(installation, 'backend_inspection', return_value={'schema': 'ready', 'admin_exists': True}), \
             patch('scripts.launcher.installation_features.inspect_features', return_value=[]):
            events = self.execute(action='doctor')
        self.assertEqual(events[-1], {'type': 'done', 'ok': True}, events)
        self.assertNotIn('verify', runtime.call_args.kwargs)
        self.assertEqual(len(inventories.call_args_list), 2)


if __name__ == '__main__':
    unittest.main()
