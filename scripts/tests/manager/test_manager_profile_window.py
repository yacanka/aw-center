"""The desktop profile form remembers manual inputs independently of ENV overlays."""
import gc
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.manager import preferences


class ProfileStorageTests(unittest.TestCase):
    def test_python_cache_distinguishes_missing_and_empty_and_keeps_profile_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / 'preferences'
            self.assertIsNone(preferences.load_python_choices(home))
            preferences.save_preferences(home, {'_last_form': 'prod'})
            preferences.save_python_choices(home, [])
            self.assertEqual(preferences.load_python_choices(home), [])
            choices = [('Python 3.11.17', str(Path(directory) / 'python.exe'))]
            preferences.save_python_choices(home, choices)
            self.assertEqual(preferences.load_python_choices(home), choices)
            self.assertEqual(preferences.load_preferences(home)['_last_form'], 'prod')

    def test_migration_selection_is_saved_per_profile(self):
        from scripts.manager.profile_window import _profile_drafts

        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / 'preferences'
            preferences.save_preferences(home, {'_profile_forms': {'dev': {'migrate_on_start': True}}})
            forms = _profile_drafts(preferences.load_preferences(home))
            self.assertTrue(forms['dev']['migrate_on_start'])
            self.assertFalse(forms['prod']['migrate_on_start'])

    def test_nested_drafts_only_keep_supported_non_secret_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / 'preferences'
            preferences.save_preferences(home, {
                '_last_form': 'prod', '_profile_forms': {
                    'dev': {'host': 'localhost', 'live_reload': False},
                    'prod': {'host': '192.0.2.1', 'deploy_check': True, 'SECRET_KEY': 'hidden',
                             'python_index_url': 'https://secret@example.invalid/', 'python_command': 'python.exe'},
                }})
            record = preferences.load_preferences(home)
            self.assertEqual(record.get('_last_form'), 'prod')
            self.assertEqual(record['_profile_forms']['dev'], {'host': 'localhost', 'live_reload': False})
            self.assertEqual(record['_profile_forms']['prod'], {'host': '192.0.2.1', 'deploy_check': True,
                                                                'python_command': 'python.exe'})
            self.assertNotIn('hidden', (home / 'manager.json').read_text())


class ProfileWindowTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from scripts.manager import profile_window

        gc.collect()  # Collect prior Tk reference cycles on their owning thread.
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk display unavailable')
        self.addCleanup(self.root.destroy)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name)
        self.home = self.source / 'prefs'
        home = patch.object(preferences, 'preferences_home', return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        discovery = patch.object(profile_window, 'python_choices', return_value=[])
        self.discovery = discovery.start()
        self.addCleanup(discovery.stop)
        for method in ('_discover_defaults', '_discover_archive_git'):
            background = patch.object(profile_window.ProfileWindow, method)
            background.start()
            self.addCleanup(background.stop)
        run = patch.object(profile_window, 'start_task')
        self.run_task = run.start()
        self.addCleanup(run.stop)
        self.window = profile_window.ProfileWindow(self.root, self.source)
        self._wait_for_python(self.window)

    def _wait_for_python(self, window):
        deadline = time.monotonic() + 3
        while window.python_scanning and time.monotonic() < deadline:
            window.drain()
            time.sleep(0.01)
        self.assertFalse(window.python_scanning)

    def test_first_scan_is_cached_and_refresh_updates_both_profiles(self):
        import tkinter as tk
        from scripts.manager.profile_window import ProfileWindow

        self.discovery.assert_called_once()
        self.assertEqual(preferences.load_python_choices(self.home), [])

        second = tk.Toplevel(self.root)
        self.addCleanup(second.destroy)
        restored = ProfileWindow(second, self.source)
        self._wait_for_python(restored)
        self.discovery.assert_called_once()
        restored.select('dev')
        selected = str(self.source / 'manual-python.exe')
        restored.variables['python_command'].set(selected)
        new_choice = ('Python 3.12.10', str(self.source / 'python.exe'))
        self.discovery.return_value = [new_choice]
        refresh = restored.buttons['python-refresh']
        self.assertEqual(refresh.cget('text'), '↻')
        refresh.invoke()
        self.assertTrue(refresh.instate(['disabled']))
        refresh.invoke()
        self._wait_for_python(restored)
        self.assertEqual(self.discovery.call_count, 2)
        self.assertFalse(refresh.instate(['disabled']))
        self.assertEqual(restored.variables['python_command'].get(), selected)
        self.assertEqual(restored.python_label.get(), selected)
        self.assertIn(new_choice[0], restored.python.cget('values'))
        restored.select('prod')
        self.assertIn(new_choice[0], restored.python.cget('values'))
        self.assertEqual(preferences.load_python_choices(self.home), [new_choice])

        self.discovery.side_effect = OSError('failed scan')
        restored.buttons['python-refresh'].invoke()
        self._wait_for_python(restored)
        self.assertEqual(restored.interpreters, [new_choice])
        self.assertEqual(preferences.load_python_choices(self.home), [new_choice])
        self.assertIn('taranamadı', restored.python_feedback.get())

    def test_select_edit_switch_and_reopen_without_starting(self):
        self.assertIsNone(self.window.profile)
        self.window.select('dev')
        self.window.variables['backend_port'].set('8042')
        self.window.back()
        self.window.select('prod')
        self.assertEqual(self.window.variables['backend_port'].get(), '443')
        self.window.variables['host'].set('192.0.2.55')
        self.window.save()
        record = preferences.load_preferences(self.home)
        self.assertEqual(record['_last_form'], 'prod')
        self.assertEqual(record['_profile_forms']['dev']['backend_port'], '8042')
        self.assertEqual(record['_profile_forms']['prod']['host'], '192.0.2.55')
        self.assertFalse(record['_profile_forms']['prod']['deploy_check'])
        self.run_task.assert_not_called()

    def test_repair_shows_output_and_blocks_concurrent_start_for_either_profile(self):
        for profile in ('dev', 'prod'):
            self.window.select(profile)
            self.window.buttons['repair'].invoke()
            action, values, *_ = self.run_task.call_args.args
            self.assertEqual((action, values['profile']), ('repair', profile))
            self.assertEqual(self.window.tabs.select(), str(self.window.resources_tab))
            self.assertTrue(self.window.buttons['run'].instate(['disabled']))
            self.window.events.put(('done', 'Tamamlandı.'))
            self.window.drain()
            self.assertFalse(self.window.buttons['run'].instate(['disabled']))

    def test_env_overlay_never_replaces_manual_draft(self):
        self.window.select('dev')
        self.window.variables['host'].set('localhost')
        selected = self.source / 'local.env'
        selected.write_text('IPV4_ADDRESS=127.0.0.2\nSECRET_KEY=must-not-persist\n')
        self.window.set_env(str(selected))
        self.assertTrue(self.window.fields['host'].instate(['readonly']))
        self.assertEqual(self.window.variables['host'].get(), '127.0.0.2')
        self.window.save()
        self.assertEqual(preferences.load_preferences(self.home)['_profile_forms']['dev']['host'], 'localhost')
        self.assertNotIn('must-not-persist', (self.home / 'manager.json').read_text())
        self.window.set_env('')
        self.assertFalse(self.window.fields['host'].instate(['readonly']))
        self.assertEqual(self.window.variables['host'].get(), 'localhost')

    def test_duplicate_start_is_blocked_until_cleanup_finishes(self):
        self.window.select('dev')
        self.window.action('run')
        self.window.action('install')
        self.run_task.assert_called_once()
        action, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual((action, values['source_root']), ('run', str(self.source)))
        self.window.stop()
        self.run_task.return_value.stop.assert_called_once()
        notify('error', 'Test')
        self.window.drain()
        self.assertIsNotNone(self.window.task)
        notify('done', '')
        self.window.drain()
        self.assertIsNone(self.window.task)

    def test_both_profiles_pass_the_migration_checkbox_to_run(self):
        from tkinter import ttk

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        for profile in ('dev', 'prod'):
            with self.subTest(profile=profile):
                self.window.select(profile)
                checkbox, = [widget for widget in descendants(self.window.body)
                             if isinstance(widget, ttk.Checkbutton)
                             and widget.cget('text') == 'Bekleyen migration’ları uygula']
                self.assertFalse(self.window.variables['migrate_on_start'].get())
                checkbox.invoke()
                self.window.action('run')
                action, values, notify, _ask = self.run_task.call_args.args
                self.assertEqual(action, 'run')
                self.assertIs(values['migrate_on_start'], True)
                notify('done', '')
                self.window.drain()

    def test_resource_mode_exposes_its_fields_and_full_results_survive_completion(self):
        self.window.select('prod')
        for mode in ('online', 'corporate', 'offline'):
            self.window.variables['source_mode'].set(mode)
            self.window._resource_mode()
            for key, group in self.window.resource_groups.items():
                self.assertEqual(bool(group.grid_info()), mode == key)
        self.window.action('check')
        _, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual(values['source_mode'], 'offline')
        message = ', '.join('package-%d==1.0' % i for i in range(1500))
        notify('status', message)
        notify('done', 'Tamamlandı.')
        self.window.drain()
        self.assertIn('package-1499==1.0', self.window.log.get('1.0', 'end'))
        self.assertEqual(self.window.status.get(), 'Tamamlandı.')

    def test_archive_tools_are_visible_only_for_a_detected_checkout_in_both_profiles(self):
        for profile in ('dev', 'prod'):
            self.window.select(profile)
            for available, title in ((False, 'Kaynaklar'), (True, 'Paketler ve Arşivler')):
                self.window.events.put(('archive-availability', available))
                self.window.drain()
                self.assertEqual(self.window.tabs.tab(self.window.resources_tab, 'text'), title)
                self.assertEqual(bool(self.window.archive_actions.grid_info()), available)
        self.run_task.assert_not_called()

    def test_offline_export_works_without_git_and_forwards_only_package_inputs(self):
        for profile in ('dev', 'prod'):
            self.window.select(profile)
            self.window.archive_available = False
            self.assertFalse(self.window.variables['npm_ci'].get())
            self.window.variables['npm_ci'].set(True)
            self.assertTrue(self.window.buttons['archive-packages'].grid_info())
            self.assertTrue(self.window._archive_task('archive-packages', {'output': 'packages.zip', 'installed': True}))
            action, values, notify, _ask = self.run_task.call_args.args
            self.assertEqual(action, 'archive-packages')
            self.assertTrue(values['npm_ci'])
            self.assertTrue(values['installed'])
            self.assertNotIn('env_file', values)
            notify('done', '')
            self.window.drain()

    def test_extracted_package_paths_fill_only_empty_offline_fields(self):
        self.window.select('dev')
        for name in ('wheels', 'npm-cache'):
            (self.source / 'offline' / name).mkdir(parents=True)
        self.window.variables['wheels_dir'].set('chosen')
        self.window.variables['source_mode'].set('offline')
        self.window._resource_mode()
        self.assertEqual(self.window.variables['wheels_dir'].get(), 'chosen')
        self.assertEqual(self.window.variables['npm_cache_dir'].get(), str(self.source / 'offline/npm-cache'))

    def test_source_only_archive_does_not_send_profile_env_or_prepare_packages(self):
        self.window.select('dev')
        self.window.events.put(('archive-availability', True))
        self.window.drain()
        output = str(self.source / 'package.zip')
        self.window._archive_task('archive-project', {'output': output, 'include_packages': False})
        action, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual(action, 'archive-project')
        self.assertEqual(values, {'profile': 'dev', 'output': output, 'include_packages': False})
        notify('archive-result', {'path': output, 'message': 'ZIP oluşturuldu.'})
        notify('done', 'Tamamlandı.')
        self.window.drain()
        self.assertIn(output, self.window.log.get('1.0', 'end'))

    def test_history_dialog_exports_the_selected_prefix_from_the_displayed_head(self):
        self.window.select('prod')
        self.window.events.put(('archive-availability', True))
        self.window.drain()
        self.window.buttons['archive-commits'].invoke()
        action, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual((action, values['offset']), ('archive-history', 0))
        commits = [{'id': key * 40, 'date': '04.12.2026 11:00', 'subject': 'Git change'} for key in 'abc']
        notify('archive-history', {'head': 'a' * 40, 'offset': 0, 'commits': commits, 'more': False})
        notify('done', 'Tamamlandı.')
        self.window.drain()
        dialog = self.window.archive_dialog
        self.assertEqual(len(dialog.history.get_children()), 3)
        dialog.count.set('4')
        self.assertTrue(dialog.save.instate(['disabled']))
        dialog.count.set('2')
        output = str(self.source / 'changes.zip')
        with patch('scripts.manager.archive_window._save_zip', return_value=output):
            dialog.save.invoke()
        action, values, *_ = self.run_task.call_args.args
        self.assertEqual((action, values), ('archive-commits', {'profile': 'prod', 'output': output,
                                                               'count': 2, 'head': 'a' * 40}))

    def test_saved_form_opens_without_writing_or_starting(self):
        import tkinter as tk
        from scripts.manager.profile_window import ProfileWindow

        self.window.select('prod')
        self.window.variables['backend_port'].set('9443')
        self.window.save()
        dialog = tk.Toplevel(self.root)
        self.addCleanup(dialog.destroy)
        with patch.object(preferences, 'save_preferences') as write:
            restored = ProfileWindow(dialog, self.source)
        write.assert_not_called()
        self.assertEqual(restored.profile, 'prod')
        self.assertEqual(restored.variables['backend_port'].get(), '9443')
        self.run_task.assert_not_called()

    def test_lan_default_keeps_manual_or_env_address(self):
        self.window.select('prod')
        self.window.variables['host'].set('192.0.2.22')
        self.window.events.put(('lan', '192.0.2.11'))
        self.window.drain()
        self.assertEqual(self.window.variables['host'].get(), '192.0.2.22')
