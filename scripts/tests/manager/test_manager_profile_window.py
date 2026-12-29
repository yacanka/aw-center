"""The desktop profile form remembers manual inputs independently of ENV overlays."""
import gc
import tempfile
import time
import unittest
import weakref
from pathlib import Path
from unittest.mock import Mock, patch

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
        from scripts.manager.tk_callbacks import WindowCallbacks

        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk display unavailable')
        self.addCleanup(self._release_tk_objects)
        self.addCleanup(WindowCallbacks.for_window(self.root).destroy)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name)
        self.enterContext(patch.dict('os.environ', {'LOCALAPPDATA': str(self.source / 'AppData')}))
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

    def _release_tk_objects(self):
        # Mock calls retain pane callbacks. Drop them after destroy, then finalize
        # Tk cycles here before a later worker thread can trigger collection.
        self.run_task = self.discovery = None
        self.window = self.root = None
        gc.collect()

    def _wait_for_python(self, window):
        deadline = time.monotonic() + 3
        while window.python_scanning and time.monotonic() < deadline:
            window.drain()
            time.sleep(0.01)
        self.assertFalse(window.python_scanning)

    def test_cleanup_releases_tk_objects_before_worker_tests(self):
        self.window.current.buttons['run'].invoke()
        self.run_task.assert_called_once()
        root = weakref.ref(self.root)
        selected = weakref.ref(self.window.selected)

        self.doCleanups()

        self.assertIsNone(selected())
        self.assertIsNone(root())

    def test_live_controls_keep_sessions_logs_and_errors_separate_until_both_stop(self):
        local, prod = self.window.panels.values()
        first, second = Mock(), Mock()
        self.run_task.side_effect = [first, second]
        local.buttons['run'].invoke()
        prod.buttons['run'].invoke()
        self.assertEqual([call.args[1]['profile'] for call in self.run_task.call_args_list], ['dev', 'prod'])
        dev_notify, prod_notify = [call.args[2] for call in self.run_task.call_args_list]
        prod.selector.invoke()
        self.assertIs(self.window.current, prod)
        self.root.update()
        self.assertTrue(local.buttons['stop'].winfo_ismapped())
        self.assertTrue(prod.buttons['stop'].winfo_ismapped())
        self.assertFalse(local.body.winfo_ismapped())
        self.assertTrue(prod.body.winfo_ismapped())
        with patch('webbrowser.open', return_value=True) as browser:
            dev_notify('ready', 'http://127.0.0.1:5173/app/')
            dev_notify('status', 'Local başladı')
            prod_notify('error', 'Prod başarısız')
            self.window.drain()
            local.buttons['browser'].invoke()
            browser.assert_called_with('http://127.0.0.1:5173/app/')
            self.assertEqual(browser.call_count, 2)
            self.assertTrue(prod.buttons['browser'].instate(['disabled']))
            dev_notify('health', 'degraded')
            self.window.drain()
            self.assertEqual(local.activity.get(), 'Hizmet hazır değil')
            self.assertEqual(prod.activity.get(), 'Hata')
            dev_notify('health', 'ready')
            self.window.drain()
            self.assertEqual(local.activity.get(), 'Hazır')
            self.assertEqual(browser.call_count, 2)
        self.assertIn('Local başladı', local.log.get('1.0', 'end'))
        self.assertNotIn('Local başladı', prod.log.get('1.0', 'end'))
        self.assertEqual(prod.last_error, 'Prod başarısız')
        self.assertFalse(local.last_error)
        local.buttons['stop'].invoke()
        self.assertTrue(local.buttons['browser'].instate(['disabled']))
        first.stop.assert_called_once()
        second.stop.assert_not_called()
        self.window.close()
        second.stop.assert_called_once()
        prod_notify('done', '')
        self.window.drain()
        self.assertFalse(self.window._callbacks.closed)
        dev_notify('done', '')
        self.window.drain()
        self.assertTrue(self.window._callbacks.closed)

    def test_first_configured_profile_keeps_doors_until_exit_in_both_orders(self):
        config = self.source / 'doors.env'
        config.write_text('DOORS_EXECUTABLE=doors.exe\n')
        dev, prod = self.window.panels.values()
        for panel in (dev, prod):
            panel.set_env(str(config))
        for first, second in ((prod, dev), (dev, prod)):
            with self.subTest(profile=first.profile):
                first.action('run')
                self.assertIs(self.run_task.call_args.args[1]['exclude_doors'], False)
                first.stop()
                second.action('run')
                self.assertIs(self.run_task.call_args.args[1]['exclude_doors'], True)
                self.assertIn('DOORS', second.warning.get())
                first._notify('done', '')
                self.window.drain()
                self.assertFalse(second.owns_doors)
                self.assertTrue(second.warning_label.grid_info())
                second._notify('done', '')
                self.window.drain()
                self.assertFalse(second.warning_label.grid_info())

    def test_busy_profile_reservations_use_original_snapshot(self):
        dev, prod = self.window.panels.values()
        dev.action('run')
        dev.variables['frontend_port'].set('9001')
        prod.variables['backend_port'].set('5173')
        prod.action('run')
        self.assertIn('port', prod.last_error)
        prod.variables['backend_port'].set('443')
        env = self.source / 'prod.env'
        env.write_text('DATABASE_URL=sqlite:///db.sqlite3\n')
        prod.set_env(str(env))
        prod.action('run')
        self.assertIn('ayrı', prod.last_error)
        self.run_task.assert_called_once()

    def test_same_port_can_be_used_on_distinct_addresses_in_either_start_order(self):
        local, prod = self.window.panels.values()
        local.variables['host'].set('127.0.0.1')
        prod.variables['host'].set('127.0.0.2')
        prod.variables['backend_port'].set(local.variables['backend_port'].get())
        for first, second in ((local, prod), (prod, local)):
            with self.subTest(first=first.profile):
                self.run_task.reset_mock()
                first.action('run')
                second.action('run')
                for pane in (first, second):
                    if pane.task:
                        pane._notify('done', '')
                self.window.drain()
                self.assertEqual(self.run_task.call_count, 2)

    def test_wildcard_and_loopback_aliases_still_conflict_on_the_same_port(self):
        local, prod = self.window.panels.values()
        prod.variables['host'].set('127.0.0.1')
        prod.variables['backend_port'].set(local.variables['backend_port'].get())
        for address in ('0.0.0.0', 'localhost'):
            with self.subTest(address=address):
                self.run_task.reset_mock()
                local.variables['host'].set(address)
                local.action('run')
                prod.action('run')
                self.run_task.assert_called_once()
                self.assertIn('8000', prod.last_error)
                local._notify('done', '')
                self.window.drain()

    def test_concurrent_admin_prompts_are_serialized_and_cancelled_on_close(self):
        from queue import Queue
        dev, prod = self.window.panels.values()
        local_reply, prod_reply = Queue(), Queue()
        self.root.update()
        dev.action('run')
        prod.action('run')
        dev._notify('admin', local_reply)
        prod._notify('admin', prod_reply)
        self.window.drain()
        self.assertIn('Local', dev.admin.title())
        self.assertIsNone(prod.admin)
        dev.cancel_admin()
        self.window.drain()
        self.assertIsNone(local_reply.get_nowait())
        self.assertIn('Prod', prod.admin.title())
        self.window.close()
        self.assertIsNone(prod_reply.get_nowait())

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
        restored.current.variables['python_command'].set(selected)
        new_choice = ('Python 3.12.10', str(self.source / 'python.exe'))
        self.discovery.return_value = [new_choice]
        refresh = restored.current.buttons['python-refresh']
        self.assertEqual(refresh.cget('text'), '↻')
        refresh.invoke()
        self.assertTrue(refresh.instate(['disabled']))
        refresh.invoke()
        self._wait_for_python(restored)
        self.assertEqual(self.discovery.call_count, 2)
        self.assertFalse(refresh.instate(['disabled']))
        self.assertEqual(restored.current.variables['python_command'].get(), selected)
        self.assertEqual(restored.current.python_label.get(), selected)
        self.assertIn(new_choice[0], restored.current.python.cget('values'))
        restored.select('prod')
        self.assertIn(new_choice[0], restored.current.python.cget('values'))
        self.assertEqual(preferences.load_python_choices(self.home), [new_choice])

        self.discovery.side_effect = OSError('failed scan')
        restored.current.buttons['python-refresh'].invoke()
        self._wait_for_python(restored)
        self.assertEqual(restored.interpreters, [new_choice])
        self.assertEqual(preferences.load_python_choices(self.home), [new_choice])
        self.assertIn('taranamadı', restored.python_feedback.get())

    def test_select_edit_switch_and_reopen_without_starting(self):
        self.assertEqual(self.window.current.profile, 'dev')
        self.window.select('dev')
        self.window.current.variables['backend_port'].set('8042')
        self.window.select('prod')
        self.assertEqual(self.window.current.variables['backend_port'].get(), '443')
        self.window.current.variables['host'].set('192.0.2.55')
        self.window.save()
        record = preferences.load_preferences(self.home)
        self.assertEqual(record['_last_form'], 'prod')
        self.assertEqual(record['_profile_forms']['dev']['backend_port'], '8042')
        self.assertEqual(record['_profile_forms']['prod']['host'], '192.0.2.55')
        self.assertFalse(record['_profile_forms']['prod']['deploy_check'])
        self.run_task.assert_not_called()

    def test_data_folder_is_profile_specific_and_explicit_env_wins(self):
        self.window.select('dev')
        folder = (self.source / 'custom').resolve()
        folder.mkdir()
        with patch('tkinter.filedialog.askdirectory', return_value=str(folder)):
            self.window.current.buttons['change-folder'].invoke()
        self.assertEqual(self.window.current.data_path.get(), str(folder / 'db.sqlite3'))
        with patch('os.startfile', create=True) as open_folder:
            self.window.current.buttons['open-folder'].invoke()
            open_folder.assert_called_once_with(str(folder))
        self.window.select('prod')
        self.assertNotEqual(self.window.current.data_path.get(), str(folder / 'db.sqlite3'))
        self.window.select('dev')
        self.assertEqual(preferences.load_preferences(self.home)['_profile_forms']['dev']['data_dir'], str(folder))
        env = self.source / 'selected.env'
        env.write_text('DATABASE_URL=sqlite:///other.sqlite3\n')
        self.window.current.set_env(str(env))
        self.assertTrue(self.window.current.buttons['change-folder'].instate(['disabled']))
        self.assertEqual(Path(self.window.current.data_path.get()).name, 'other.sqlite3')
        self.window.current.set_env('')
        self.assertEqual(self.window.current.data_path.get(), str(folder / 'db.sqlite3'))
        self.window.current.buttons['reset'].invoke()
        self.assertEqual(self.run_task.call_args.args[0], 'reset')
        self.assertTrue(self.window.current.buttons['reset'].instate(['disabled']))

    def test_running_profile_shows_and_opens_reserved_storage_until_stop(self):
        pane = self.window.current
        active = self.source.resolve() / 'backend' / 'local-transfers' / ('a' * 32)
        active.mkdir(parents=True)
        database = active / 'database.sqlite3'
        database.touch()
        env = self.source / 'local.env'
        env.write_text(f'DATABASE_URL=sqlite:///local-transfers/{active.name}/database.sqlite3\n'
                       f'PRIVATE_MEDIA_ROOT=local-transfers/{active.name}/private_media\n', encoding='utf-8')
        pane.set_env(str(env))
        pane.action('run')
        self.assertEqual(self.run_task.call_args.args[1]['run_storage'], [str(database), str(active / 'private_media')])
        pane.set_env('')
        self.assertEqual(pane.data_path.get(), str(database))
        self.assertEqual(pane.private_path.get(), str(active / 'private_media'))
        self.assertTrue(pane.buttons['reset'].instate(['disabled']))
        with patch('os.startfile', create=True) as open_folder:
            pane.buttons['open-folder'].invoke()
            open_folder.assert_called_once_with(str(active))
        pane._handle_event('done', '')
        self.assertEqual(pane.data_path.get(), str(self.source.resolve() / 'backend' / 'db.sqlite3'))

    def test_database_tab_and_open_folder_refresh_changed_transfer_selection(self):
        from scripts.manager import profile_runtime

        pane = self.window.current
        original, media = Path(pane.data_path.get()), Path(pane.private_path.get())
        target = self.source.resolve() / ('long-path-' * 6) / 'state' / 'local-transfers' / ('a' * 32)
        private = target / 'private_media'
        private.mkdir(parents=True)
        database = target / 'database.sqlite3'
        database.touch()
        with patch.object(profile_runtime, 'transfer_selection', return_value=(original, media, database, private)):
            pane.tabs.select(pane.tabs.tabs()[-1])
            self.root.update()
            self.assertEqual(pane.data_path.get(), str(database))
            self.assertEqual(pane.private_path.get(), str(private))
            frame = pane.tabs.nametowidget(pane.tabs.select()).body
            field = frame.grid_slaves(row=1, column=0)[0]
            self.assertEqual(field.get('1.0', 'end-1c'), str(database))
            self.assertEqual(field.yview(), (0.0, 1.0))
            self.assertIsNotNone(field.bbox('end-2c'))
            with patch('os.startfile', create=True) as open_folder:
                pane.buttons['open-folder'].invoke()
                open_folder.assert_called_once_with(str(target))
        original.parent.mkdir(exist_ok=True)
        with patch('os.startfile', create=True) as open_folder:
            pane.buttons['open-folder'].invoke()
            open_folder.assert_called_once_with(str(original.parent))
        self.assertEqual(pane.data_path.get(), str(original))

    def test_open_folder_never_opens_stale_or_working_directory_on_resolution_error(self):
        from scripts.launcher.model import LauncherError

        pane = self.window.current
        with patch('scripts.manager.profile_window.storage_paths', side_effect=LauncherError('unavailable')), \
                patch('os.startfile', create=True) as open_folder:
            pane.buttons['open-folder'].invoke()
            open_folder.assert_not_called()
        self.assertFalse(pane.data_path.get())
        self.assertTrue(pane.buttons['open-folder'].instate(['disabled']))

    def test_reset_confirmation_names_target_and_backup_and_defaults_to_no(self):
        from queue import Queue
        self.window.select('dev')
        self.window.current.buttons['reset'].invoke()
        answer = Queue()
        prompt = dict(profile='dev', database=self.window.current.data_path.get(), backup='saved-copy.sqlite3')
        with patch('tkinter.messagebox.askyesno', return_value=False) as dialog:
            self.window.current._handle_event('reset', (prompt, answer))
        self.assertFalse(answer.get_nowait())
        self.assertEqual(dialog.call_args.kwargs['default'], 'no')
        for text in ('Local', prompt['database'], prompt['backup']):
            self.assertIn(text, dialog.call_args.args[1])

    def test_migration_confirmation_defaults_to_no_and_rejects_stale_targets(self):
        from queue import Queue
        self.window.select('dev')
        self.window.current.buttons['run'].invoke()
        answer = Queue()
        prompt = dict(profile='dev', database=self.window.current.data_path.get(), backup='verified-copy', count=12)
        with patch('tkinter.messagebox.askyesno', return_value=True) as dialog:
            self.window.current._handle_event('migration', (prompt, answer))
            self.assertTrue(answer.get_nowait())
            for stale in (dict(prompt, profile='prod'), dict(prompt, database='other.sqlite3')):
                self.window.current._handle_event('migration', (stale, answer))
                self.assertFalse(answer.get_nowait())
        dialog.assert_called_once()
        self.assertEqual(dialog.call_args.kwargs['default'], 'no')
        for text in ('Local', prompt['database'], prompt['backup'], '12'):
            self.assertIn(text, dialog.call_args.args[1])

    def test_local_transfer_selects_existing_snapshot_and_requires_explicit_confirmation(self):
        from queue import Queue

        pane = self.window.panels['dev']
        snapshot = str(self.source / 'recovery/database.sqlite3')
        with patch('tkinter.filedialog.askopenfilename', return_value=snapshot):
            pane.action('transfer')
        self.assertNotIn('transfer', self.window.panels['prod'].buttons)
        action, values, _, _ = self.run_task.call_args.args
        self.assertEqual((action, values['snapshot']), ('transfer', snapshot))
        prompt = {'profile': 'dev', 'database': pane.data_path.get(), 'backup': snapshot,
                  'target': 'new.sqlite3', 'summary': '1 kullanıcı doğrulandı.'}
        answer = Queue()
        with patch('tkinter.messagebox.askyesno', return_value=False) as confirm:
            pane._handle_event('transfer', (prompt, answer))
        self.assertFalse(answer.get_nowait())
        self.assertEqual(confirm.call_args.kwargs['default'], 'no')
        self.assertIn(prompt['target'], confirm.call_args.args[1])

    def test_folder_reserved_by_other_form_is_refused_before_either_profile_runs(self):
        folder = self.source.parent / (self.source.name + '-data')
        with patch('tkinter.filedialog.askdirectory', return_value=str(folder)):
            self.window.select('dev')
            self.window.current.buttons['change-folder'].invoke()
            self.window.select('prod')
            self.window.current.buttons['change-folder'].invoke()
            self.assertEqual(self.window.current.variables['data_dir'].get(), '')
            self.assertIn('ayrı', self.window.current.status.get())

    def test_repair_shows_output_and_blocks_concurrent_start_for_either_profile(self):
        for profile in ('dev', 'prod'):
            self.window.select(profile)
            pane = self.window.current
            database_tab = pane.tabs.tabs()[-1]
            pane.tabs.select(database_tab)
            pane.buttons['repair'].invoke()
            action, values, *_ = self.run_task.call_args.args
            self.assertEqual((action, values['profile']), ('repair', profile))
            self.assertEqual(pane.tabs.select(), database_tab)
            self.assertTrue(pane.buttons['run'].instate(['disabled']))
            summary = 'Kurtarma provası tamamlandı.'
            pane.events.put(('status', summary))
            pane.events.put(('done', 'Tamamlandı.'))
            self.window.drain()
            self.assertFalse(pane.buttons['run'].instate(['disabled']))
            self.assertEqual(pane.status.get(), summary)
            for tab in pane.tabs.tabs():
                pane.tabs.select(tab)
                self.root.update()
                self.assertTrue(pane.log.winfo_ismapped())
                self.assertIn(summary, pane.log.get('1.0', 'end'))

    def test_env_overlay_never_replaces_manual_draft(self):
        self.window.select('dev')
        self.window.current.variables['host'].set('localhost')
        selected = self.source / 'local.env'
        selected.write_text('IPV4_ADDRESS=127.0.0.2\nSECRET_KEY=must-not-persist\n')
        self.window.current.set_env(str(selected))
        self.assertTrue(self.window.current.fields['host'].instate(['readonly']))
        self.assertEqual(self.window.current.variables['host'].get(), '127.0.0.2')
        self.window.save()
        self.assertEqual(preferences.load_preferences(self.home)['_profile_forms']['dev']['host'], 'localhost')
        self.assertNotIn('must-not-persist', (self.home / 'manager.json').read_text())
        self.window.current.set_env('')
        self.assertFalse(self.window.current.fields['host'].instate(['readonly']))
        self.assertEqual(self.window.current.variables['host'].get(), 'localhost')

    def test_duplicate_start_is_blocked_until_cleanup_finishes(self):
        self.window.select('dev')
        self.window.current.action('run')
        self.window.current.action('install')
        self.run_task.assert_called_once()
        action, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual((action, values['source_root']), ('run', str(self.source)))
        self.window.current.stop()
        self.run_task.return_value.stop.assert_called_once()
        notify('error', 'Test')
        self.window.drain()
        self.assertIsNotNone(self.window.current.task)
        notify('done', '')
        self.window.drain()
        self.assertIsNone(self.window.current.task)

    def test_both_profiles_pass_the_migration_checkbox_to_run(self):
        from tkinter import ttk

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        for profile in ('dev', 'prod'):
            with self.subTest(profile=profile):
                self.window.select(profile)
                checkbox, = [widget for widget in descendants(self.window.current.body)
                             if isinstance(widget, ttk.Checkbutton)
                             and widget.cget('text') == 'Bekleyen migration’ları uygula']
                self.assertFalse(self.window.current.variables['migrate_on_start'].get())
                checkbox.invoke()
                self.window.current.action('run')
                action, values, notify, _ask = self.run_task.call_args.args
                self.assertEqual(action, 'run')
                self.assertIs(values['migrate_on_start'], True)
                notify('done', '')
                self.window.drain()

    def test_resource_mode_exposes_its_fields_and_full_results_survive_completion(self):
        self.window.select('prod')
        for mode in ('online', 'corporate', 'offline'):
            self.window.current.variables['source_mode'].set(mode)
            self.window.current._resource_mode()
            for key, group in self.window.current.resource_groups.items():
                self.assertEqual(bool(group.grid_info()), mode == key)
        self.window.current.action('check')
        _, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual(values['source_mode'], 'offline')
        message = ', '.join('package-%d==1.0' % i for i in range(1500))
        notify('status', message)
        notify('done', 'Tamamlandı.')
        self.window.drain()
        self.assertIn('package-1499==1.0', self.window.current.log.get('1.0', 'end'))
        self.assertEqual(self.window.current.status.get(), 'Tamamlandı.')

    def test_archive_tools_are_visible_only_for_a_detected_checkout_in_both_profiles(self):
        for profile in ('dev', 'prod'):
            self.window.select(profile)
            for available, title in ((False, 'Kaynaklar'), (True, 'Paketler ve Arşivler')):
                self.window.events.put(('archive-availability', available))
                self.window.drain()
                self.assertEqual(self.window.current.tabs.tab(self.window.current.resources_tab, 'text'), title)
                self.assertEqual(bool(self.window.current.archive_actions.grid_info()), available)
        self.run_task.assert_not_called()

    def test_offline_export_works_without_git_and_forwards_only_package_inputs(self):
        for profile in ('dev', 'prod'):
            self.window.select(profile)
            self.window.current.archive_available = False
            self.assertFalse(self.window.current.variables['npm_ci'].get())
            self.window.current.variables['npm_ci'].set(True)
            self.assertTrue(self.window.current.buttons['archive-packages'].grid_info())
            self.assertTrue(self.window.current._archive_task('archive-packages', {'output': 'packages.zip', 'installed': True}))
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
        self.window.current.variables['wheels_dir'].set('chosen')
        self.window.current.variables['source_mode'].set('offline')
        self.window.current._resource_mode()
        self.assertEqual(self.window.current.variables['wheels_dir'].get(), 'chosen')
        self.assertEqual(self.window.current.variables['npm_cache_dir'].get(), str(self.source / 'offline/npm-cache'))

    def test_source_only_archive_does_not_send_profile_env_or_prepare_packages(self):
        self.window.select('dev')
        self.window.events.put(('archive-availability', True))
        self.window.drain()
        output = str(self.source / 'package.zip')
        self.window.current._archive_task('archive-project', {'output': output, 'include_packages': False})
        action, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual(action, 'archive-project')
        self.assertEqual(values, {'profile': 'dev', 'output': output, 'include_packages': False})
        notify('archive-result', {'path': output, 'message': 'ZIP oluşturuldu.'})
        notify('done', 'Tamamlandı.')
        self.window.drain()
        self.assertIn(output, self.window.current.log.get('1.0', 'end'))

    def test_history_dialog_exports_the_selected_prefix_from_the_displayed_head(self):
        self.window.select('prod')
        self.window.events.put(('archive-availability', True))
        self.window.drain()
        self.window.current.buttons['archive-commits'].invoke()
        action, values, notify, _ask = self.run_task.call_args.args
        self.assertEqual((action, values['offset']), ('archive-history', 0))
        commits = [{'id': key * 40, 'date': '04.12.2026 11:00', 'subject': 'Git change'} for key in 'abc']
        notify('archive-history', {'head': 'a' * 40, 'offset': 0, 'commits': commits, 'more': False})
        notify('done', 'Tamamlandı.')
        self.window.drain()
        dialog = self.window.current.archive_dialog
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
        self.window.current.variables['backend_port'].set('9443')
        self.window.save()
        dialog = tk.Toplevel(self.root)
        self.addCleanup(dialog.destroy)
        with patch.object(preferences, 'save_preferences') as write:
            restored = ProfileWindow(dialog, self.source)
        write.assert_not_called()
        self.assertEqual(restored.current.profile, 'prod')
        self.assertEqual(restored.current.variables['backend_port'].get(), '9443')
        self.run_task.assert_not_called()

    def test_lan_default_keeps_manual_or_env_address(self):
        self.window.select('prod')
        self.window.current.variables['host'].set('192.0.2.22')
        self.window.events.put(('lan', '192.0.2.11'))
        self.window.drain()
        self.assertEqual(self.window.current.variables['host'].get(), '192.0.2.22')
