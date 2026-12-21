"""Headless manager form/report coverage plus an optional native Tk smoke."""

import unittest
from threading import Event, get_ident
from unittest.mock import Mock, patch

from scripts.manager import view_model

from scripts.manager.view_model import (
    FormError,
    ManagerState,
    normalize_values,
    validate_admin,
)


class FormTests(unittest.TestCase):
    def test_plain_values_preserve_saved_profile_defaults(self):
        values = normalize_values("provision", {"profile": "prod", "source_root": " C:/source "})
        self.assertEqual(values["source_root"], "C:/source")
        self.assertEqual(values["host"], "")
        self.assertEqual(values["backend_port"], "")
        self.assertEqual(values["source_mode"], "restricted")

    def test_node_selection_is_optional_and_preserved_for_each_operation(self):
        for action in ("provision", "test-sources", "bundle", "start", "doctor"):
            with self.subTest(action=action):
                values = normalize_values(action, {"output": "D:/bundle", "node_command": " node.exe "})
                self.assertEqual(values["node_command"], "node.exe")
                self.assertIs(values["install_python"], False)
        self.assertEqual(normalize_values("provision", {})["node_command"], "")

    def test_invalid_port_identifies_its_field(self):
        for port in ("0", "65536", "abc", "1.5"):
            with self.subTest(port=port), self.assertRaises(FormError) as caught:
                normalize_values("provision", {"backend_port": port})
            self.assertEqual(caught.exception.field, "backend_port")

    def test_port_boundaries_and_dev_host_are_valid(self):
        values = normalize_values("provision", {"backend_port": "1", "frontend_port": "65535", "host": "127.0.0.1"})
        self.assertEqual(values["frontend_port"], "65535")

    def test_disabled_profile_fields_do_not_override_saved_profile(self):
        values = normalize_values("provision", {"profile": "prod", "frontend_port": "unused"})
        self.assertEqual(values["frontend_port"], "")
        values = normalize_values("provision", {"profile": "dev", "tls_cert_file": "old.crt", "tls_key_file": "old.key"})
        self.assertEqual(values["tls_cert_file"], "")
        self.assertEqual(values["tls_key_file"], "")

    def test_prod_host_rejects_hostname_and_loopback(self):
        for host in ("localhost", "127.0.0.1", "0.0.0.0", "not-a-host"):
            with self.subTest(host=host), self.assertRaises(FormError) as caught:
                normalize_values("provision", {"profile": "prod", "host": host})
            self.assertEqual(caught.exception.field, "host")

    def test_offline_allows_automatic_local_media_discovery(self):
        values = normalize_values("test-sources", {"source_mode": "offline"})
        self.assertEqual(values['offline_dir'], '')
        self.assertEqual(values['source_mode'], 'offline')

    def test_start_and_doctor_do_not_validate_unused_source_fields(self):
        for action in ("start", "doctor"):
            with self.subTest(action=action):
                values = normalize_values(action, {"source_mode": "offline", "python_index_url": "http://unused"})
                self.assertEqual(values["source_mode"], "offline")

    def test_registry_rejects_credentials_and_tls_bypasses(self):
        for url in ("http://packages.example/simple", "https://user:credential@packages.example/simple", "https://packages.example/simple?token=credential"):
            with self.subTest(url=url), self.assertRaises(FormError) as caught:
                normalize_values("test-sources", {"source_mode": "corporate", "python_index_url": url})
            self.assertEqual(caught.exception.field, "python_index_url")

    def test_corporate_source_accepts_https_and_unc_artifacts(self):
        values = normalize_values("test-sources", {"source_mode": "corporate", "repository": r"\\server\packages", "python_index_url": "https://packages.example/simple", "npm_registry_url": "https://npm.example"})
        self.assertEqual(values["repository"], r"\\server\packages")

    def test_bundle_allows_worker_to_choose_an_automatic_output_directory(self):
        self.assertEqual(normalize_values("bundle", {})["output"], "")

    def test_unknown_values_never_enter_callback_payload(self):
        values = normalize_values("doctor", {"password": "never-in-report", "unexpected": "ignored"})
        self.assertNotIn("password", values)
        self.assertNotIn("unexpected", values)

    def test_online_retains_explicit_fallback_sources(self):
        values = normalize_values("provision", {"source_mode": "online", "python_index_url": "https://packages.example/simple", "repository": "https://packages.example", "offline_dir": "D:/packages", "ca_file": "corporate.pem"})
        self.assertEqual(values["python_index_url"], "https://packages.example/simple")
        self.assertEqual(values["repository"], "https://packages.example")
        self.assertEqual(values["offline_dir"], "D:/packages")
        self.assertEqual(values["ca_file"], "corporate.pem")

    def test_offline_retains_ca_and_ignores_network_sources(self):
        values = normalize_values("test-sources", {"source_mode": "offline", "offline_dir": "D:/packages", "repository": "https://unused.example", "python_index_url": "http://unused", "ca_file": "corporate.pem"})
        self.assertEqual(values["repository"], "")
        self.assertEqual(values["python_index_url"], "")
        self.assertEqual(values["ca_file"], "corporate.pem")

    def test_admin_requires_confirmation_and_minimum_password(self):
        for username, password, confirmation, field in (
            ("", "safe-password-143", "safe-password-143", "username"),
            ("admin name", "safe-password-143", "safe-password-143", "username"),
            ("a12345", "short", "short", "password"),
            ("a12345", "123456789012", "123456789012", "password"),
            ("a12345", "safe-password-143", "different-value", "confirmation"),
        ):
            with self.subTest(field=field), self.assertRaises(FormError) as caught:
                validate_admin(username, password, confirmation)
            self.assertEqual(caught.exception.field, field)

    def test_admin_keeps_password_whitespace_and_returns_no_confirmation(self):
        credentials = validate_admin(" ç12345 ", " safe-password-143 ", " safe-password-143 ")
        self.assertEqual(credentials, {"username": "ç12345", "password": " safe-password-143 "})

    def test_admin_uses_application_username_format(self):
        for username in ("admin", "A123456", "ö1234a", "112345", "a１２３４５"):
            with self.subTest(username=username), self.assertRaises(FormError) as caught:
                validate_admin(username, "safe-password-143", "safe-password-143")
            self.assertEqual(caught.exception.field, "username")


class StateTests(unittest.TestCase):
    def test_source_check_summary_distinguishes_failure_incomplete_and_verified(self):
        for status, expected in (('blocked', 'Kaynak denetimi başarısız'),
                                 ('unverified', 'Kaynak denetimi eksik'),
                                 ('ready', 'Kaynak denetimi başarılı')):
            with self.subTest(status=status):
                state = ManagerState()
                state.record_action('test-sources', {'source_mode': 'corporate'})
                state.handle_event({'type': 'checks', 'checks': [
                    {'name': 'Python kaynak — dosya bütünlüğü', 'status': status, 'detail': 'Denetim sonucu'},
                ]})
                state.handle_event({'type': 'done', 'ok': True})
                self.assertIn(expected, state.status)
                self.assertNotIn('Eksiklerle kullanılabilir', state.status)

    def test_error_and_remedy_survive_done_for_retry(self):
        state = ManagerState()
        state.record_action("doctor", {"profile": "prod"})
        state.handle_event({"type": "error", "message": "Kaynak doğrulanamadı.", "remedy": "Kaynakları değiştirin.", "code": "source_failed"})
        state.handle_event({"type": "done", "ok": False})
        self.assertFalse(state.busy)
        self.assertEqual(state.error_message, "Kaynak doğrulanamadı.")
        self.assertEqual(state.error_remedy, "Kaynakları değiştirin.")
        self.assertEqual(state.last_action, "doctor")
        self.assertEqual(state.last_values["profile"], "prod")

    def test_cancelled_event_stops_progress_without_hiding_errors(self):
        state = ManagerState()
        state.handle_event({"type": "phase", "message": "Paketler doğrulanıyor."})
        state.handle_event({"type": "done", "ok": False, "cancelled": True})
        self.assertFalse(state.busy)
        self.assertIn("durdur", state.status.lower())

    def test_report_accepts_only_structured_safe_fields(self):
        state = ManagerState()
        state.handle_event({"type": "output", "message": "raw-child-output-private-value"})
        state.handle_event({"type": "error", "message": "password=hidden-value https://user:private-value@example.test/path?token=private-token", "password": "never-in-report", "remedy": "Yeniden deneyin."})
        report = state.report()
        for sensitive in ("raw-child-output-private-value", "hidden-value", "private-value", "private-token", "never-in-report"):
            self.assertNotIn(sensitive, report)
        self.assertIn("https://example.test/path", report)
        self.assertIn("Yeniden deneyin.", report)

    def test_checks_are_sanitized_and_unknown_status_is_safe(self):
        state = ManagerState()
        state.handle_event({"type": "checks", "checks": [{"name": "Python", "status": "ready", "detail": "Doğrulandı."}, {"name": "npm", "status": "unexpected", "detail": "token=hidden"}]})
        self.assertEqual(state.checks[0]["status"], "HAZIR")
        self.assertEqual(state.checks[1]["status"], "BİLİNMİYOR")
        self.assertNotIn("hidden", state.report())

    def test_report_redacts_environment_secrets_and_authorization(self):
        state = ManagerState()
        for message in ("SECRET_KEY=private-secret", "INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=private-encryption", "DATABASE_URL=postgres://user:private-db@host/db", "Authorization: Bearer private-bearer"):
            state.handle_event({"type": "error", "message": message})
        for value in ("private-secret", "private-encryption", "private-db", "private-bearer"):
            self.assertNotIn(value, state.report())

    def test_ready_url_requires_safe_browser_scheme_and_no_credentials(self):
        state = ManagerState()
        for url in ("file:///private/key", "javascript:alert(1)", "https://user:secret@example.test", "https://example.test?token=secret"):
            state.handle_event({"type": "ready", "url": url})
            self.assertEqual(state.ready_url, "")
        state.handle_event({"type": "ready", "url": "https://192.168.1.40/app/"})
        self.assertEqual(state.ready_url, "https://192.168.1.40/app/")

    def test_retry_values_are_a_snapshot(self):
        state = ManagerState()
        values = {"profile": "dev"}
        state.record_action("start", values)
        values["profile"] = "prod"
        self.assertEqual(state.last_values["profile"], "dev")

    def test_report_has_a_bounded_event_history(self):
        state = ManagerState()
        for index in range(250):
            state.handle_event({"type": "status", "message": f"status-{index}"})
        self.assertNotIn("status-0\n", state.report())
        self.assertIn("status-249", state.report())


class TaskStateTests(unittest.TestCase):
    def setUp(self):
        self.states = view_model.ManagerTaskStates()
        self.rows = [
            {"id": "dev-start", "action": "start", "profile": "dev", "status": "ready", "values": {"profile": "dev", "source_root": "C:/dev"}},
            {"id": "prod-doctor", "action": "doctor", "profile": "prod", "status": "running", "values": {"profile": "prod", "source_root": "C:/prod"}},
        ]
        self.states.update_tasks(self.rows, selected_id="dev-start")

    def test_other_task_events_preserve_selected_report_and_error(self):
        self.states.handle_event({"task_id": "dev-start", "type": "error", "message": "Dev uyarısı", "remedy": "Dev adımı"})
        self.states.handle_event({"task_id": "prod-doctor", "type": "error", "message": "Prod uyarısı", "remedy": "Prod adımı"})
        self.states.handle_event({"task_id": "prod-doctor", "type": "done", "ok": False})
        self.assertEqual(self.states.selected_id, "dev-start")
        self.assertEqual(self.states.current.error_message, "Dev uyarısı")
        self.assertNotIn("Prod uyarısı", self.states.current.report())
        self.states.select("prod-doctor")
        self.assertEqual(self.states.current.error_message, "Prod uyarısı")
        self.assertNotIn("Dev uyarısı", self.states.current.report())

    def test_rows_snapshot_values_and_do_not_reset_existing_reports(self):
        self.states.handle_event({"task_id": "dev-start", "type": "ready", "url": "http://127.0.0.1:8000/app/"})
        self.rows[0]["values"]["source_root"] = "D:/edited-form"
        self.states.update_tasks(self.rows)
        self.assertEqual(self.states.current.last_values["source_root"], "C:/dev")
        self.assertEqual(self.states.current.ready_url, "http://127.0.0.1:8000/app/")

    def test_done_does_not_release_controller_owned_active_lifecycle(self):
        self.states.handle_event({"task_id": "prod-doctor", "type": "done", "ok": True})
        self.states.select("prod-doctor")
        self.assertTrue(self.states.current.busy)
        self.rows[1]["status"] = "finishing"
        self.states.update_tasks(self.rows)
        self.assertTrue(self.states.current.busy)
        self.rows[1]["status"] = "done"
        self.states.update_tasks(self.rows)
        self.assertFalse(self.states.current.busy)
        self.assertTrue(self.states.states["dev-start"].busy)

    def test_form_errors_have_separate_report_and_select_general_feedback(self):
        self.states.handle_event({"task_id": "dev-start", "type": "status", "message": "Dev çalışıyor"})
        self.states.handle_event({"type": "error", "message": "Port çakışıyor", "remedy": "Başka port seçin"})
        self.assertIsNone(self.states.selected_id)
        self.assertEqual(self.states.current.error_message, "Port çakışıyor")
        self.states.update_tasks(self.rows)
        self.assertIsNone(self.states.selected_id)
        self.states.select("dev-start")
        self.assertFalse(self.states.current.error_message)
        self.assertIn("Dev çalışıyor", self.states.current.report())
        self.assertNotIn("Port çakışıyor", self.states.current.report())

    def test_new_task_selection_is_explicit_and_reports_remain_redacted(self):
        self.states.handle_event({"task_id": "prod-doctor", "type": "status", "message": "token=do-not-retain"})
        self.states.update_tasks(self.rows, selected_id="prod-doctor")
        self.assertEqual(self.states.selected_id, "prod-doctor")
        self.assertNotIn("do-not-retain", self.states.current.report())
        self.assertEqual(self.states.current.last_values["profile"], "prod")

    def test_removed_history_is_released_and_late_events_do_not_recreate_it(self):
        self.states.update_tasks(self.rows[1:])
        self.states.handle_event({"task_id": "dev-start", "type": "error", "message": "Eski olay"})
        self.assertNotIn("dev-start", self.states.states)
        self.assertIsNone(self.states.selected_id)
        self.assertNotIn("Eski olay", self.states.current.report())


class HeadlessWindowBehaviorTests(unittest.TestCase):
    def setUp(self):
        try:
            import tkinter as tk
            from scripts.manager.view import ManagerWindow
        except ImportError as error:
            self.skipTest(f"Tk unavailable: {error}")
        interpreter = tk.Tcl()
        self.window = ManagerWindow.__new__(ManagerWindow)
        self.window.task_states = view_model.ManagerTaskStates()
        self.window.variables = {key: (tk.BooleanVar(interpreter, value=value) if isinstance(value, bool)
                                      else tk.StringVar(interpreter, value=value))
                                 for key, value in view_model.DEFAULT_VALUES.items()}
        self.window._refresh = lambda: None  # Rendering alone needs a native display.
        self.window._refresh_job = None
        self.actions = []
        self.window.on_action = lambda action, values: self.actions.append((action, values))
        self.window.on_open = None
        self.window.root = Mock()
        from scripts.manager.tk_callbacks import WindowCallbacks
        self.window._callbacks = WindowCallbacks.for_window(self.window.root)
        self.window.run_tab = object()
        self.window.source_tab = object()
        self.window.tabs = Mock()
        self.window.task_tree = Mock()
        self.window.task_tree.selection.return_value = ()
        self.window._fields = {key: Mock() for key in view_model.DEFAULT_VALUES}
        self.window._field_tabs = {key: self.window.run_tab for key in view_model.DEFAULT_VALUES}
        self.window._field_tabs["offline_dir"] = self.window.source_tab
        self.window._advanced_fields = self.window.__class__._advanced_fields
        self.window.advanced_var = tk.BooleanVar(interpreter, value=False)
        self.window.advanced_frame = Mock()
        self.window._navigation_buttons = []
        self.window._optional_rows = (self.window.advanced_frame,)
        self.window.run_settings = Mock()
        self.window.advanced_button = Mock()
        self.window.summary_title_var = tk.StringVar(interpreter)
        self.window.summary_context_var = tk.StringVar(interpreter)
        self.window.task_count_var = tk.StringVar(interpreter)
        self.window._default_source_root = 'C:/detected'
        self.window._detected_sources = {}
        self.window._editing_profile = 'dev'
        self.window._profile_overrides = {profile: dict.fromkeys(view_model.PROFILE_OVERRIDE_FIELDS, '')
                                          for profile in ('dev', 'prod')}
        self.window.source_path_var = tk.StringVar(interpreter)
        self.window.task_states.update_tasks([
            {"id": "dev", "action": "start", "profile": "dev", "status": "ready", "values": {"source_root": "C:/dev"}},
        ], selected_id="dev")

    def test_dispatch_while_selected_task_busy_keeps_its_snapshot_and_report(self):
        self.window.state.handle_event({"type": "status", "message": "Dev çalışıyor"})
        self.window._dispatch("doctor", {"profile": "prod", "source_root": "C:/prod"})
        self.assertEqual(self.actions[0][0], "doctor")
        self.assertEqual(self.actions[0][1]["source_root"], "C:/prod")
        self.assertEqual(self.window.state.last_action, "start")
        self.assertEqual(self.window.state.last_values["source_root"], "C:/dev")
        self.assertIn("Dev çalışıyor", self.window.state.report())

    def test_lifecycle_retry_preserves_target_when_another_profile_is_selected(self):
        self.window.variables["source_root"].set("D:/edited")
        self.window.variables["profile"].set("prod")
        self.window._retry()
        self.assertEqual(self.actions[0][0], "ensure")
        self.assertEqual(self.actions[0][1]["profile"], "dev")
        self.assertEqual(self.actions[0][1]["source_root"], "C:/dev")
        self.assertEqual(self.window.state.last_values["source_root"], "C:/dev")

    def test_lifecycle_retry_uses_corrected_form_for_the_same_profile(self):
        window = self.window
        window.variables['source_root'].set('C:/corrected')
        window.variables['node_command'].set('node')
        window.variables['validation_policy'].set('developer')
        window._retry()
        action, values = self.actions[-1]
        self.assertEqual(action, 'ensure')
        self.assertEqual(values['source_root'], 'C:/corrected')
        self.assertEqual(values['node_command'], 'node')
        self.assertEqual(values['validation_policy'], 'developer')
        self.assertNotIn('migration_policy', values)
        self.assertEqual(window.state.last_values['source_root'], 'C:/dev')

    def test_main_action_uses_only_current_gui_fields(self):
        window = self.window
        window.task_states.update_tasks([])
        window._primary_action()
        self.assertEqual(self.actions[-1][0], 'ensure')
        self.assertNotIn('migration_policy', self.actions[-1][1])

    def test_default_browser_helper_runs_off_tk_thread(self):
        self.window.state.handle_event({"type": "ready", "url": "http://127.0.0.1:8000/app/"})
        thread_ids, opened = [], Event()

        def open_browser(url, **_options):
            thread_ids.append((get_ident(), url))
            opened.set()

        with patch("webbrowser.open", open_browser):
            self.window._open_ready()
            self.assertTrue(opened.wait(2))
        self.assertNotEqual(thread_ids[0][0], get_ident())
        self.assertEqual(thread_ids[0][1], "http://127.0.0.1:8000/app/")

    def test_advanced_toggle_preserves_form_values(self):
        window = self.window
        window.variables["env_file"].set("C:/private/selected.env")
        window.variables["install_python"].set(True)
        window._toggle_advanced()
        self.assertIs(window.advanced_var.get(), True)
        window.advanced_frame.grid.assert_called_once()
        window._toggle_advanced()
        self.assertIs(window.advanced_var.get(), False)
        window.advanced_frame.grid_remove.assert_called_once()
        self.assertEqual(window.variables["env_file"].get(), "C:/private/selected.env")
        self.assertIs(window.variables["install_python"].get(), True)

    def test_node_picker_submits_the_selected_executable_without_reporting_it(self):
        window = self.window
        self.assertIn("node_command", window.variables)
        window._field_titles = {"node_command": "Node.js komutu / yolu (isteğe bağlı)"}
        with patch("scripts.manager.view.filedialog.askopenfilename", return_value="C:/Node 24/node.exe") as picker:
            window._pick("node_command", "node")
        self.assertIn(("Node.js", "node.exe"), picker.call_args.kwargs["filetypes"])
        window._dispatch("provision")
        self.assertEqual(self.actions[-1][1]["node_command"], "C:/Node 24/node.exe")
        self.assertNotIn("C:/Node 24/node.exe", window.state.report())

    def test_managed_python_choice_keeps_node_selection_in_submitted_values(self):
        window = self.window
        self.assertIn("node_command", window.variables)
        window.variables["node_command"].set("node")
        window.variables["install_python"].set(True)
        window._dispatch("provision")
        self.assertEqual(self.actions[-1][1]["node_command"], "node")
        self.assertIs(self.actions[-1][1]["install_python"], True)

    def test_advanced_form_error_keeps_navigation_and_stores_the_correctable_field(self):
        window = self.window
        window.variables["frontend_port"].set("invalid")
        window._dispatch("provision")
        self.assertEqual(self.actions, [])
        self.assertIs(window.advanced_var.get(), False)
        window.advanced_frame.grid.assert_not_called()
        self.assertIsNone(window.selected_task_id())
        self.assertEqual(window.state.error_code, "invalid_form")
        self.assertEqual(window.state.error_field, 'frontend_port')
        self.assertEqual(window.state.last_action, 'provision')

    def test_source_errors_do_not_expand_advanced_settings(self):
        for field in ("offline_dir",):
            with self.subTest(field=field):
                window = self.window
                window.tabs.select.reset_mock()
                window._show_form_error(FormError(field, "Alanı düzeltin."))
                window.tabs.select.assert_not_called()
                window._fields[field].focus_set.assert_not_called()
                self.assertEqual(window.state.error_field, field)
                self.assertIs(window.advanced_var.get(), False)
        self.window.advanced_frame.grid.assert_not_called()

    def test_policy_change_requires_restart_and_retains_running_choice(self):
        window = self.window
        for key, value in window.state.last_values.items():
            window.variables[key].set(value)
        window.variables['source_selection'].set('explicit')
        window.state.last_values['source_selection'] = 'explicit'
        window.handle_event({'type': 'ready', 'task_id': 'dev', 'url': 'http://127.0.0.1:5173/app/'})
        self.assertEqual(window._profile_presentation()['action'], 'open')
        window.variables['validation_policy'].set('managed')
        self.assertEqual(window._profile_presentation()['action'], 'ensure')
        self.assertEqual(window.state.last_values['validation_policy'], 'developer')
        window._update_summary()
        self.assertIn('Hızlı kontrol', window.summary_context_var.get())

    def test_source_and_profile_changes_reset_full_validation(self):
        window = self.window
        window._update_controls = Mock()
        window._schedule_inspection = Mock()
        for callback in (window._source_changed, window._profile_changed):
            window.variables['validation_policy'].set('managed')
            callback()
            self.assertEqual(window.variables['validation_policy'].get(), 'developer')

    def test_offline_root_updates_current_selection_without_exposing_path_in_report(self):
        window = self.window
        window.variables['source_mode'].set('offline')
        window.variables['offline_dir'].set('/package/dependencies/wheels')
        event = {'type': 'status', 'message': 'Çevrimdışı paket klasörü bulundu.',
                 'selected_offline_dir': '/package/dependencies/wheels', 'offline_root': '/package'}
        window.handle_event(event)
        self.assertEqual(window.variables['offline_dir'].get(), '/package')
        self.assertNotIn('/package', window.state.report())
        window.variables['offline_dir'].set('/other')
        window.handle_event(event)
        self.assertEqual(window.variables['offline_dir'].get(), '/other')

    def test_detected_source_display_tracks_inspection_and_explicit_override(self):
        window = self.window
        window._update_controls = Mock()
        window._schedule_inspection = Mock()
        window._source_changed()
        self.assertIn('C:/detected', window.source_path_var.get())
        window.handle_event({'type': 'profile', 'profile': 'dev', 'status': 'stopped',
                             'source_root': 'C:/installed'})
        self.assertIn('C:/installed', window.source_path_var.get())
        window.variables['source_root'].set('C:/override')
        window._source_changed()
        self.assertIn('C:/override', window.source_path_var.get())
        window.handle_event({'type': 'profile', 'profile': 'prod', 'source_root': 'C:/prod'})
        self.assertIn('C:/override', window.source_path_var.get())

    def test_automatic_source_display_survives_profile_switch_until_source_is_edited(self):
        window = self.window
        window._update_controls = Mock()
        window._schedule_inspection = Mock()
        window.handle_event({'type': 'profile', 'profile': 'dev', 'status': 'stopped',
                             'source_root': 'C:/installed'})
        window.variables['profile'].set('prod')
        window._profile_changed()
        self.assertIn('C:/detected', window.source_path_var.get())
        window.variables['profile'].set('dev')
        window._profile_changed()
        self.assertIn('C:/installed', window.source_path_var.get())
        window.variables['source_root'].set('C:/override')
        window._source_changed()
        window.variables['source_root'].set('')
        window._source_changed()
        self.assertIn('C:/detected', window.source_path_var.get())

    def test_live_asset_change_offers_stop_apply_and_open(self):
        window = self.window
        for key, value in window.state.last_values.items():
            window.variables[key].set(value)
        window.handle_event({'type': 'ready', 'task_id': 'dev', 'url': 'http://127.0.0.1:5173/app/'})
        self.assertEqual(window._profile_presentation()['action'], 'open')
        for field in ('assets', 'feature_catalog'):
            window.variables[field].set('C:/new-choice')
            self.assertEqual(window._profile_presentation()['action'], 'ensure')
            window.variables[field].set('')

    def test_live_profile_compares_only_effective_settings_and_source_selection(self):
        window = self.window
        for key, value in window.state.last_values.items():
            window.variables[key].set(value)
        window.handle_event({'type': 'ready', 'task_id': 'dev', 'url': 'http://127.0.0.1:5173/app/'})
        window.variables['tls_cert_file'].set('prior-prod.pem')  # Inactive for the selected dev profile.
        self.assertEqual(window._profile_presentation()['action'], 'open')
        window.variables['source_selection'].set('explicit')
        self.assertEqual(window._profile_presentation()['action'], 'ensure')

    def test_summary_follows_selected_profile_without_private_form_paths(self):
        window = self.window
        window._update_summary()
        self.assertIn("Geliştirme", window.summary_title_var.get())
        window.variables["profile"].set("prod")
        window.variables["env_file"].set("C:/private/not-task-metadata.env")
        window._update_summary()
        self.assertIn("Üretim", window.summary_title_var.get())
        self.assertNotIn("not-task-metadata", window.summary_context_var.get())

    def test_summary_retains_controller_finishing_status_after_done_event(self):
        window = self.window
        window.task_states.update_tasks([
            {"id": "1234abcd-task", "action": "start", "profile": "dev", "status": "finishing", "values": {}},
        ], selected_id="1234abcd-task")
        window.task_states.handle_event({"task_id": "1234abcd-task", "type": "done", "ok": True})
        window._update_summary()
        self.assertIn("tamamlanıyor", window.summary_title_var.get())
        self.assertNotIn("tamamlandı", window.summary_title_var.get())
        self.assertTrue(window.state.busy)

    def test_ready_heading_is_profile_specific_and_drops_stopped_endpoint(self):
        window = self.window
        window.task_states.handle_event({'task_id': 'dev', 'type': 'ready',
                                          'url': 'http://127.0.0.1:8000/app/'})
        window._update_summary()
        self.assertEqual(window.summary_title_var.get(), 'Geliştirme ortamı çalışıyor')
        self.assertIn('http://127.0.0.1:8000', window.summary_context_var.get())
        window.variables['profile'].set('prod')
        window._update_summary()
        self.assertIn('Üretim', window.summary_title_var.get())
        self.assertNotIn('127.0.0.1', window.summary_context_var.get())
        window.variables['profile'].set('dev')
        window.task_states.update_tasks([
            {'id': 'dev', 'action': 'start', 'profile': 'dev', 'status': 'cancelled', 'values': {}},
        ])
        window._update_summary()
        self.assertNotIn('ortamı çalışıyor', window.summary_title_var.get())
        self.assertNotIn('127.0.0.1', window.summary_context_var.get())

    def test_summary_isolates_other_tasks_and_counts_controller_rows(self):
        window = self.window
        window.task_states.update_tasks([
            {"id": "dev", "action": "start", "profile": "dev", "status": "ready", "values": {}},
            {"id": "prod", "action": "doctor", "profile": "prod", "status": "running", "values": {}},
        ], selected_id="dev")
        window._update_summary()
        summary = (window.summary_title_var.get(), window.summary_context_var.get())
        self.assertIn("2", window.task_count_var.get())
        window.task_states.handle_event({"task_id": "prod", "type": "error", "message": "Prod uyarısı"})
        window._update_summary()
        self.assertEqual((window.summary_title_var.get(), window.summary_context_var.get()), summary)
        self.assertNotIn("Prod uyarısı", " ".join(summary))

    def test_general_feedback_does_not_replace_live_profile_summary(self):
        window = self.window
        window.task_states.handle_event({"task_id": "dev", "type": "ready", "url": "http://127.0.0.1:8000/app/"})
        window.task_states.handle_event({"type": "error", "message": "token=private-general-value", "code": "invalid_form"})
        window._update_summary()
        summary = window.summary_title_var.get() + " " + window.summary_context_var.get()
        self.assertIsNone(window.selected_task_id())
        self.assertIn("Geliştirme ortamı çalışıyor", summary)
        self.assertNotIn("private-general-value", summary)
        self.assertIn("127.0.0.1", summary)
        self.assertNotIn("Başlat", window.summary_title_var.get())


class NativeWindowSmokeTests(unittest.TestCase):
    def setUp(self):
        try:
            import tkinter as tk
            from scripts.manager.view import ManagerWindow
        except ImportError as error:
            self.skipTest(f"Tk unavailable: {error}")
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.addCleanup(root.destroy)
        root.withdraw()
        self.root = root
        self.actions = []
        self.stops = []
        self.window = ManagerWindow(root, lambda action, values: self.actions.append((action, values)), lambda: self.stops.append(self.window.selected_task_id()), lambda: None, source_root="C:/source")

    def test_full_validation_selector_accepts_detected_source_and_resets_on_context_change(self):
        window = self.window
        self.assertEqual(str(window.validation_selector['state']), 'normal')
        self.assertEqual(window.action_buttons['doctor'].cget('text'), 'Tam doğrula')
        self.assertIn('C:/source', window.source_path_var.get())
        window.variables['source_root'].set('')
        self.assertEqual(str(window.validation_selector['state']), 'normal')
        window.validation_selector.invoke()
        self.assertEqual(window.form_values()['validation_policy'], 'managed')
        self.assertIn('Kapsamlı denetim', window.summary_context_var.get())
        window.variables['source_root'].set('C:/other')
        self.assertEqual(window.form_values()['validation_policy'], 'developer')
        window.validation_selector.invoke()
        window.variables['profile'].set('prod')
        self.assertEqual(window.form_values()['validation_policy'], 'developer')
        self.assertEqual(str(window.validation_selector['state']), 'normal')
        window.validation_selector.invoke()
        self.assertEqual(window.form_values()['validation_policy'], 'managed')
        window.validation_selector.invoke()
        self.assertEqual(window.form_values()['validation_policy'], 'developer')

    def test_simple_mockup_uses_horizontal_basic_fields_and_custom_tabs(self):
        window = self.window
        window.advanced_button.invoke()
        host_group = window._fields['host'].master
        port_group = window._fields['backend_port'].master
        self.assertIs(host_group.master, port_group.master)
        self.assertEqual(host_group.grid_info()['row'], port_group.grid_info()['row'])
        self.assertNotEqual(host_group.grid_info()['column'], port_group.grid_info()['column'])
        self.assertEqual(window.tabs.cget('style'), 'Manager.Single.TNotebook')

    def test_settings_fill_card_width_and_main_actions_are_initially_visible(self):
        root, window = self.root, self.window
        root.geometry('1000x820')
        root.deiconify()
        root.update()
        card = window.run_settings
        self.assertFalse(card.winfo_viewable())
        action = window.action_buttons['start']
        self.assertLessEqual(action.winfo_rooty() + action.winfo_height(),
                             window.run_tab.canvas.winfo_rooty() + window.run_tab.canvas.winfo_height())
        window._set_advanced(True)
        root.update()
        host, port = window._fields['host'], window._fields['backend_port']
        picker = window._pickers['source_root']
        right = card.winfo_rootx() + card.winfo_width() - 20
        self.assertAlmostEqual(port.winfo_rootx() + port.winfo_width(), right, delta=3)
        self.assertAlmostEqual(picker.winfo_rootx() + picker.winfo_width(), right, delta=3)
        self.assertAlmostEqual(host.winfo_width(), port.winfo_width(), delta=3)
        action = window.action_buttons['start']
        self.assertLessEqual(action.winfo_rooty() + action.winfo_height(),
                             window.run_tab.canvas.winfo_rooty() + window.run_tab.canvas.winfo_height())

    def test_task_history_stays_in_details_after_updates_errors_and_resizing(self):
        window = self.window
        self.root.deiconify()
        for geometry in ('1000x820', '700x560', '1000x820'):
            self.root.geometry(geometry)
            window.update_tasks([
                {'id': 'server', 'action': 'ensure', 'profile': 'dev', 'status': 'running', 'values': {}},
                {'id': 'old', 'action': 'doctor', 'profile': 'dev', 'status': 'done', 'values': {}},
            ], selected_id='server')
            window.handle_event({'task_id': 'server', 'type': 'status', 'message': 'Hazırlanıyor'})
            window.handle_event({'task_id': 'server', 'type': 'error', 'message': 'Bir ayar eksik.'})
            self.root.update()
            self.assertEqual(window.tabs.select(), str(window.run_tab))
            self.assertFalse(window.task_tree.winfo_viewable())
        window.details_button.invoke()
        self.root.update()
        self.assertTrue(window.task_tree.winfo_viewable())
        self.assertTrue(window.report_text.winfo_viewable())
        window.task_tree.selection_set('old')
        window._select_task()
        self.root.update()
        self.assertEqual(window.selected_task_id(), 'old')

    def test_settings_select_profile_and_home_requests_only_required_inputs(self):
        from tkinter import ttk

        window = self.window
        self.root.geometry('700x560')
        self.root.deiconify()
        self.root.update()
        profiles = {button.cget('value'): button for button in window._controls
                    if isinstance(button, ttk.Radiobutton) and button.cget('value') in {'dev', 'prod'}}

        def visible_inputs():
            self.root.update()
            return {key for key, widget in window._fields.items()
                    if isinstance(widget, ttk.Entry) and widget.winfo_viewable()}

        for profile in ('dev', 'prod'):
            self.assertFalse(profiles[profile].winfo_viewable())
        self.assertEqual(visible_inputs(), set())
        self.assertFalse(window.validation_selector.winfo_viewable())
        self.assertTrue(window.action_buttons['start'].winfo_viewable())

        window.advanced_button.invoke()
        self.root.update()
        self.assertTrue(all(button.winfo_viewable() for button in profiles.values()))
        profiles['prod'].invoke()
        window.advanced_button.invoke()
        window.handle_event({'type': 'profile', 'profile': 'prod', 'status': 'not_installed'})
        self.assertEqual(visible_inputs(), {'host', 'tls_cert_file', 'tls_key_file'})
        self.assertFalse(window.advanced_var.get())
        window.variables['host'].set('192.0.2.20')
        window.variables['tls_cert_file'].set('C:/private/server.crt')
        window.variables['tls_key_file'].set('C:/private/server.key')
        window.action_buttons['start'].invoke()
        self.assertEqual(self.actions[-1][1]['profile'], 'prod')
        self.assertEqual(self.actions[-1][1]['host'], '192.0.2.20')
        self.assertEqual(self.actions[-1][1]['tls_key_file'], 'C:/private/server.key')

        window.handle_event({'type': 'profile', 'profile': 'prod', 'status': 'stopped'})
        self.assertEqual(visible_inputs(), set())
        window.advanced_button.invoke()
        self.assertIn('tls_cert_file', visible_inputs())
        self.assertNotIn('frontend_port', visible_inputs())
        self.assertTrue(window.validation_selector.winfo_viewable())
        window.validation_selector.invoke()
        window.action_buttons['start'].invoke()
        self.assertEqual(self.actions[-1][1]['validation_policy'], 'managed')
        window.advanced_button.invoke()
        profiles['dev'].invoke()
        self.assertEqual(visible_inputs(), set())
        window.action_buttons['start'].invoke()
        self.assertEqual(self.actions[-1][1]['profile'], 'dev')
        self.assertEqual(self.actions[-1][1]['tls_key_file'], '')
        self.assertEqual(window.form_values()['tls_key_file'], 'C:/private/server.key')

    def test_main_progress_follows_profile_when_another_report_is_selected(self):
        window = self.window
        window.update_tasks([
            {'id': 'server', 'action': 'ensure', 'profile': 'dev', 'status': 'running', 'values': {}},
            {'id': 'old', 'action': 'doctor', 'profile': 'prod', 'status': 'done', 'values': {}},
        ], selected_id='old')
        window.handle_event({'task_id': 'server', 'type': 'status', 'message': 'Uygulama hazırlanıyor'})
        self.root.update()
        self.assertTrue(window._progress_running)
        self.assertIn('Uygulama hazırlanıyor', window.status_var.get())

    def test_unstarted_profile_does_not_show_another_profiles_progress(self):
        window = self.window
        window.update_tasks([
            {'id': 'server', 'action': 'ensure', 'profile': 'dev', 'status': 'running', 'values': {}},
        ], selected_id='server')
        window.handle_event({'task_id': 'server', 'type': 'status', 'message': 'DEV hazırlanıyor'})
        window.variables['profile'].set('prod')
        self.root.update()
        self.assertFalse(window._progress_running)
        self.assertNotIn('DEV hazırlanıyor', window.status_var.get())

    def test_main_error_and_retry_follow_profile_instead_of_selected_report(self):
        window = self.window
        window.update_tasks([
            {'id': 'server', 'action': 'ensure', 'profile': 'dev', 'status': 'running', 'values': {'source_root': 'C:/source'}},
            {'id': 'old', 'action': 'doctor', 'profile': 'prod', 'status': 'done', 'values': {}},
        ], selected_id='old')
        window.handle_event({'task_id': 'old', 'type': 'error', 'message': 'Eski rapor hatası'})
        window.handle_event({'task_id': 'server', 'type': 'error', 'message': 'Açılış ayarı eksik', 'remedy': 'Ayarı düzeltin'})
        self.root.update()
        self.assertEqual(window.error_var.get(), 'Açılış ayarı eksik')
        self.assertEqual(window.error_remedy_var.get(), 'Ayarı düzeltin')
        window.retry_button.invoke()
        self.assertEqual(self.actions[-1][0], 'ensure')
        self.assertEqual(self.actions[-1][1]['profile'], 'dev')
        window.details_button.invoke()
        self.root.update()
        self.assertEqual(window.error_var.get(), 'Eski rapor hatası')

    def test_ready_server_keeps_task_active_without_startup_progress_or_clipped_actions(self):
        root, window = self.root, self.window
        window.update_tasks([
            {'id': 'server', 'action': 'start', 'profile': 'dev', 'status': 'ready', 'values': {}},
        ], selected_id='server')
        window.handle_event({'task_id': 'server', 'type': 'ready', 'url': 'http://127.0.0.1:8000/app/'})
        self.assertTrue(window.state.busy, 'The controller still owns the running server')
        self.assertFalse(window._progress_running, 'A ready server is no longer starting up')
        root.geometry('1000x820')
        root.deiconify()
        root.update()
        bottom = window.run_tab.canvas.winfo_rooty() + window.run_tab.canvas.winfo_height()
        for name in ('start',):
            action = window.action_buttons[name]
            self.assertLessEqual(action.winfo_rooty() + action.winfo_height(), bottom)

    def test_reference_type_and_icon_sizes_follow_dpi_and_enlarged_system_text(self):
        import tkinter as tk
        from tkinter import font
        from scripts.manager.view import ManagerWindow
        default = font.nametofont('TkDefaultFont', root=self.root)
        text = font.nametofont('TkTextFont', root=self.root)
        old_default, old_text = default.cget('size'), text.cget('size')
        old_scaling = self.root.tk.call('tk', 'scaling')
        self.addCleanup(lambda: default.configure(size=old_default))
        self.addCleanup(lambda: text.configure(size=old_text))
        self.addCleanup(lambda: self.root.tk.call('tk', 'scaling', old_scaling))
        self.root.tk.call('tk', 'scaling', 4 / 3)
        text.configure(size=10)
        for system_size, body_pixels, heading_pixels, icon_pixels in ((10, 13, 25, 42), (15, 20, 38, 63)):
            with self.subTest(system_size=system_size):
                default.configure(size=system_size)
                top = tk.Toplevel(self.root)
                top.withdraw()
                try:
                    window = ManagerWindow(top, lambda *_: None, lambda: None, lambda: None)
                    self.assertAlmostEqual(abs(window._body_font.cget('size')), body_pixels, delta=1)
                    self.assertAlmostEqual(abs(window._heading_font.cget('size')), heading_pixels, delta=1)
                    self.assertAlmostEqual(int(window.status_tile.cget('width')), icon_pixels, delta=1)
                finally:
                    top.destroy()

    def test_report_cell_opens_only_the_clicked_tasks_report(self):
        window = self.window
        window.update_tasks([
            {'id': 'dev', 'action': 'start', 'profile': 'dev', 'status': 'running', 'values': {}},
            {'id': 'prod', 'action': 'doctor', 'profile': 'prod', 'status': 'done', 'values': {}},
        ], selected_id='dev')
        window.handle_event({'task_id': 'dev', 'type': 'status', 'message': 'Dev test kaydı'})
        window.handle_event({'task_id': 'prod', 'type': 'status', 'message': 'Prod test kaydı'})
        self.root.deiconify()
        window.details_button.invoke()
        self.root.update()
        x, y, width, height = window.task_tree.bbox('prod', 'report')
        window._open_task_report(Mock(x=x + width // 2, y=y + height // 2))
        self.assertEqual(window.selected_task_id(), 'prod')
        self.assertEqual(window.tabs.select(), str(window.report_tab))
        self.assertIn('Prod test kaydı', window.report_text.get('1.0', 'end'))
        self.assertNotIn('Dev test kaydı', window.report_text.get('1.0', 'end'))
        x, y, width, height = window.task_tree.bbox('dev', 'report')
        window._open_task_report(Mock(x=x + width // 2, y=y + height // 2))
        self.root.update()
        window.stop_button.invoke()
        self.assertEqual(self.stops, ['dev'])

    def test_labels_wrap_to_their_allocated_width_after_first_layout_and_resize(self):
        root, window = self.root, self.window
        label = next(label for label in window._wrapping
                     if str(label.cget("textvariable")) == str(window.summary_context_var))
        root.deiconify()
        for geometry in ("1000x820", "700x560"):
            with self.subTest(geometry=geometry):
                root.geometry(geometry)
                root.update()
                self.assertGreater(label.winfo_width(), 180)
                self.assertAlmostEqual(int(label.cget("wraplength")), label.winfo_width(), delta=2)

    def test_small_window_keeps_error_field_and_report_reachable(self):
        root, window = self.root, self.window
        window.update_tasks([
            {'id': 'old', 'action': 'doctor', 'profile': 'dev', 'status': 'done', 'values': {}},
        ], selected_id='old')
        window.handle_event({"type": "error", "message": "Doğrulama başarısız.",
                             "remedy": "Kaynakları değiştirin."})
        root.geometry("700x560")
        root.deiconify()
        root.update()
        self.assertFalse(window.task_tree.winfo_viewable())
        self.assertGreaterEqual(window.run_tab.canvas.winfo_height(), 100)
        window.details_button.invoke()
        root.update()
        self.assertGreaterEqual(window.report_text.winfo_height(), 60)
        self.assertTrue(window.task_tree.winfo_viewable())
        window.tabs.select(window.run_tab)
        root.update()
        self.assertFalse(window.task_tree.winfo_viewable())

    def test_primary_action_has_a_distinct_keyboard_focus_border(self):
        from tkinter import ttk
        style = ttk.Style(self.root)
        normal = style.lookup("Manager.Primary.TButton", "bordercolor")
        focused = style.lookup("Manager.Primary.TButton", "bordercolor", ("focus",))
        self.assertNotEqual(normal, focused)

    def test_large_system_font_and_long_error_keep_report_and_advanced_field_reachable(self):
        import tkinter as tk
        from tkinter import font
        from scripts.manager.view import ManagerWindow
        system_font = font.nametofont("TkDefaultFont", root=self.root)
        original_size = system_font.cget("size")
        self.addCleanup(lambda: system_font.configure(size=original_size))
        system_font.configure(size=round(original_size * 1.5))
        root = tk.Toplevel(self.root)
        root.withdraw()
        self.addCleanup(root.destroy)
        window = ManagerWindow(root, lambda *_args: None, lambda: None, lambda: None, source_root="C:/source")
        message, remedy = "Doğrulama alanı hatası. " * 20, "Ayarları kontrol edin. " * 20
        window.handle_event({"type": "error", "message": message, "remedy": remedy, "code": "invalid_form"})
        root.geometry("700x560")
        root.deiconify()
        root.update()
        self.assertGreaterEqual(window.run_tab.canvas.winfo_height(), 100)
        window._set_advanced(True)
        root.update()
        field = window._fields["frontend_port"]
        window.run_tab._focus_changed(Mock(widget=field))
        root.update()
        self.assertGreaterEqual(field.winfo_rooty(), window.run_tab.canvas.winfo_rooty() - 1)
        self.assertLessEqual(field.winfo_rooty() + field.winfo_height(),
                             window.run_tab.canvas.winfo_rooty() + window.run_tab.canvas.winfo_height() + 1)
        window.tabs.select(window.report_tab)
        root.update()
        self.assertGreaterEqual(window.report_text.winfo_height(), 60, {
            "notebook": window.tabs.winfo_height(), "error": window.error_frame.winfo_height(),
            "tasks": window.task_tree.master.winfo_height(), "footer": window.progress.master.winfo_height(),
            "report_intro": window.report_tab.winfo_children()[0].winfo_height(),
        })
        report = window.report_text.get("1.0", "end")
        self.assertIn(message.strip(), report)
        self.assertIn(remedy.strip(), report)

    def test_advanced_settings_start_collapsed_and_toggle_without_losing_values(self):
        window = self.window
        self.assertIs(window.advanced_var.get(), False)
        self.assertEqual(window.advanced_frame.winfo_manager(), "")
        for field in ("source_root", "host", "backend_port"):
            self.assertEqual(window._fields[field].winfo_manager(), "grid")
        window.variables["env_file"].set("C:/private/selected.env")
        window.variables["install_python"].set(True)
        window.advanced_button.invoke()
        self.assertIs(window.advanced_var.get(), True)
        self.assertEqual(window.advanced_frame.winfo_manager(), "grid")
        window.advanced_button.invoke()
        self.assertIs(window.advanced_var.get(), False)
        self.assertEqual(window.advanced_frame.winfo_manager(), "")
        self.assertEqual(window.variables["env_file"].get(), "C:/private/selected.env")
        self.assertIs(window.variables["install_python"].get(), True)

    def test_invalid_advanced_field_stays_on_current_tab_and_blocks_submission(self):
        window = self.window
        window.tabs.select(window.source_tab)
        window.variables["frontend_port"].set("invalid")
        window.action_buttons["start"].invoke()
        self.assertEqual(self.actions, [])
        self.assertEqual(window.tabs.select(), str(window.source_tab))
        self.assertIs(window.advanced_var.get(), False)
        self.assertEqual(window.state.error_field, 'frontend_port')
        self.assertEqual(window.state.error_code, "invalid_form")

    def test_selecting_prod_reveals_tls_without_expanding_advanced_settings(self):
        window = self.window
        window.variables["tls_cert_file"].set("C:/private/server.crt")
        window.variables["env_file"].set("C:/private/selected.env")
        window.variables["profile"].set("prod")
        self.assertIs(window.advanced_var.get(), False)
        self.assertEqual(window.tls_frame.winfo_manager(), "grid")
        self.assertEqual(str(window._fields["tls_cert_file"]["state"]), "normal")
        window.variables["profile"].set("dev")
        self.assertEqual(window.variables["tls_cert_file"].get(), "C:/private/server.crt")
        self.assertEqual(window.variables["env_file"].get(), "C:/private/selected.env")
        self.assertEqual(str(window._fields["tls_cert_file"]["state"]), "disabled")

    def test_actions_belong_to_their_tabs_and_stop_remains_global(self):
        window = self.window
        for action, tab in (("start", window.run_tab), ("doctor", window.report_tab)):
            self.assertTrue(str(window.action_buttons[action]).startswith(str(tab) + "."), action)
        self.assertNotIn('provision', window.action_buttons)
        for action in ("test-sources", "bundle"):
            self.assertTrue(str(window.action_buttons[action]).startswith(str(window.source_tab) + "."), action)
        self.assertTrue(str(window.banner_stop_button).startswith(str(window.run_tab) + "."))
        self.assertTrue(str(window.stop_button).startswith(str(window.report_tab) + "."))

    def test_python_installation_is_unchecked_and_optional_in_submitted_action(self):
        self.assertIs(self.window.variables['install_python'].get(), False)
        self.window.action_buttons['start'].invoke()
        self.assertIs(self.actions[-1][1]['install_python'], False)
        self.window.variables['install_python'].set(True)
        self.window.action_buttons['start'].invoke()
        self.assertIs(self.actions[-1][1]['install_python'], True)

    def test_python_picker_and_managed_choice_preserve_manual_value(self):
        window = self.window
        with patch('scripts.manager.view.filedialog.askopenfilename', return_value='C:/Python 311/python.exe'):
            window._pick('python_command', 'python')
        window._dispatch('provision')
        self.assertEqual(self.actions[-1][1]['python_command'], 'C:/Python 311/python.exe')
        window.variables['install_python'].set(True)
        self.assertEqual(str(window._fields['python_command']['state']), 'disabled')
        self.assertEqual(str(window._fields['node_command']['state']), 'normal')
        self.assertEqual(str(window._pickers['node_command']['state']), 'normal')
        window.variables['install_python'].set(False)
        self.assertEqual(str(window._fields['python_command']['state']), 'normal')
        self.assertEqual(window.form_values()['python_command'], 'C:/Python 311/python.exe')

    def test_restored_node_selection_keeps_advanced_settings_optional(self):
        import tkinter as tk
        from scripts.manager.view import ManagerWindow
        root = tk.Toplevel(self.root)
        try:
            window = ManagerWindow(root, lambda *_: None, lambda: None, lambda: None,
                                   initial_values={'node_command': 'C:/Node 24/node.exe'})
            self.assertFalse(window.advanced_var.get())
            self.assertEqual(window.form_values()['node_command'], 'C:/Node 24/node.exe')
            self.assertEqual(window._fields['node_command'].master, window.advanced_frame)
        finally:
            root.destroy()

    def test_restored_advanced_inputs_are_preserved_with_panel_collapsed(self):
        import tkinter as tk
        from scripts.manager.view import ManagerWindow
        root = tk.Tk()
        root.withdraw()
        try:
            window = ManagerWindow(root, lambda *_: None, lambda: None, lambda: None,
                source_root='C:/explicit', initial_values={'source_root': 'C:/saved', 'env_file': 'C:/private/dev.env',
                    'python_command': 'python', 'source_mode': 'corporate', 'migrate': True,
                    'migration_policy': 'confirm'})
            self.assertFalse(window.advanced_var.get())
            self.assertNotIn('migrate', window.form_values())
            self.assertNotIn('migration_policy', window.form_values())
            self.assertEqual(window.variables['source_root'].get(), 'C:/explicit')
        finally:
            root.destroy()
        self.assertEqual(window.form_values()['python_command'], 'python')
        self.assertEqual(window.form_values()['env_file'], 'C:/private/dev.env')

    def test_env_picker_submits_path_without_opening_or_reporting_contents(self):
        from unittest.mock import patch
        self.assertEqual(self.window.variables['env_file'].get(), '')
        with patch('scripts.manager.view.filedialog.askopenfilename', return_value='C:/private/selected.env') as picker:
            self.window._pick('env_file', 'environment')
        picker.assert_called_once()
        self.window.action_buttons['start'].invoke()
        self.assertEqual(self.actions[-1][1]['env_file'], 'C:/private/selected.env')
        self.assertNotIn('C:/private/selected.env', self.window.state.report())

    def test_window_allows_actions_and_form_changes_during_another_task(self):
        root, window, actions = self.root, self.window, self.actions
        window.action_buttons["doctor"].invoke()
        root.update_idletasks()
        self.assertEqual(actions[0][0], "doctor")
        self.assertEqual(actions[0][1]["source_root"], "C:/source")
        window.handle_event({"type": "error", "message": "Doğrulama başarısız.", "remedy": "Kaynakları değiştirin.", "code": "source_failed"})
        window.handle_event({"type": "done", "ok": False})
        root.update_idletasks()
        self.assertIn("Doğrulama başarısız.", window.error_var.get())
        self.assertEqual(str(window.retry_button["state"]), "normal")
        window.variables["source_root"].set("D:/changed-source")
        window.retry_button.invoke()
        self.assertEqual(actions[-1][1]["source_root"], "C:/source")
        window.update_tasks([{"id": "doctor-1", "action": "doctor", "profile": "dev", "status": "running", "values": actions[0][1]}], selected_id="doctor-1")
        window.handle_event({'type': 'profile', 'profile': 'dev', 'status': 'stopped'})
        root.update_idletasks()
        self.assertEqual(str(window.action_buttons["start"]["state"]), "normal")
        self.assertEqual(str(window.stop_button["state"]), "normal")
        window.action_buttons["start"].invoke()
        self.assertEqual(actions[-1][0], "ensure")
        self.assertEqual(actions[-1][1]["source_root"], "D:/changed-source")
        self.assertEqual(str(window._fields["source_root"]["state"]), "normal")
        window.stop_button.invoke()
        self.assertEqual(self.stops, ["doctor-1"])
        self.assertNotIn("password", window.state.report().lower())

    def test_selecting_task_retains_independent_error_and_report(self):
        window = self.window
        window.details_button.invoke()
        window.update_tasks([
            {"id": "dev", "action": "start", "profile": "dev", "status": "ready", "values": {}},
            {"id": "prod", "action": "doctor", "profile": "prod", "status": "running", "values": {}},
        ], selected_id="dev")
        window.handle_event({"task_id": "dev", "type": "error", "message": "Dev uyarısı", "remedy": "Dev adımı"})
        window.handle_event({"task_id": "prod", "type": "error", "message": "Prod uyarısı", "remedy": "Prod adımı"})
        self.root.update_idletasks()
        self.assertIn("Dev uyarısı", window.error_var.get())
        self.assertNotIn("Prod uyarısı", window.report_text.get("1.0", "end"))
        window.task_tree.selection_set("prod")
        window._select_task()
        self.assertEqual(window.selected_task_id(), "prod")
        self.assertIn("Prod uyarısı", window.error_var.get())

    def test_admin_prompt_is_nonmodal_and_dismissal_wipes_without_callback(self):
        window, root = self.window, self.root
        replies = []
        window.request_admin("task-1", replies.append)
        pending = window._admin_dialogs["task-1"]
        pending["variables"]["password"].set("temporary-private-value")
        self.assertIsNone(root.grab_current())
        polled = []
        root.after(0, lambda: polled.append(True))
        root.update()
        self.assertEqual(polled, [True])
        window.dismiss_admin("task-1")
        self.assertEqual(replies, [])
        self.assertEqual(pending["variables"]["password"].get(), "")
        self.assertNotIn("task-1", window._admin_dialogs)

    def test_admin_cancel_callback_runs_once(self):
        replies = []
        self.window.request_admin("task-1", replies.append)
        self.window._admin_dialogs["task-1"]["dialog"].destroy()
        self.window.dismiss_admin("task-1")
        self.assertEqual(replies, [None])

    def test_admin_submission_validates_masks_and_wipes_private_fields(self):
        from tkinter import ttk
        replies = []
        self.window.request_admin("task-1", replies.append)
        pending = self.window._admin_dialogs["task-1"]
        body = pending["dialog"].winfo_children()[0]
        entries = [child for child in body.winfo_children() if isinstance(child, ttk.Entry)]
        self.assertEqual([str(entry["show"]) for entry in entries], ["", "*", "*"])
        buttons = next(child for child in body.winfo_children() if isinstance(child, ttk.Frame))
        submit = next(child for child in buttons.winfo_children() if child["text"] == "Yönetici oluştur")
        values = pending["variables"]
        values["username"].set("invalid")
        values["password"].set(" safe-test-value-246 ")
        values["confirmation"].set(" safe-test-value-246 ")
        submit.invoke()
        self.assertEqual(replies, [])
        self.assertTrue(pending["dialog"].winfo_exists())
        values["username"].set("U12345")
        submit.invoke()
        self.assertEqual(replies, [{"username": "U12345", "password": " safe-test-value-246 "}])
        self.assertEqual(values["password"].get(), "")
        self.assertEqual(values["confirmation"].get(), "")
        self.assertTrue(submit.instate(['disabled']))
        self.window.request_admin("task-1", replies.append, rejection="password_too_common")
        self.assertIs(self.window._admin_dialogs["task-1"], pending)
        self.assertEqual(values["username"].get(), "U12345")
        labels = [child for child in body.winfo_children() if isinstance(child, ttk.Label) and child.cget('textvariable')]
        self.assertEqual(body.getvar(str(labels[0].cget('textvariable'))),
                         'Bu parola çok yaygın. Tahmin edilmesi daha zor bir parola seçin.')
        values["password"].set("second-test-password")
        values["confirmation"].set("second-test-password")
        submit.invoke()
        self.assertEqual(replies[1], {"username": "U12345", "password": "second-test-password"})
        self.window.dismiss_admin("task-1")
        self.assertTrue(all(variable.get() == "" for variable in values.values()))
        self.assertNotIn("task-1", self.window._admin_dialogs)

    def test_controller_and_native_window_keep_independent_work_progressing(self):
        from pathlib import Path
        from scripts.manager.controller import ManagerController
        from scripts.tests.manager.test_manager_controller import FakeSession
        sessions = []

        def factory(emit):
            session = FakeSession(emit)
            sessions.append(session)
            self.addCleanup(session.release.set)
            return session

        source_root = str(Path.cwd() / 'manager-source-fixture')
        self.window.variables["source_root"].set(source_root)
        self.window.handle_event({'type': 'profile', 'profile': 'dev', 'status': 'stopped'})
        self.root.update_idletasks()
        controller = ManagerController(self.root, lambda *_args, **_kwargs: self.window, source_root,
                                       session_factory=factory, browser_opener=lambda _url: True)
        self.window.on_action, self.window.on_stop = controller.action, controller.stop
        self.window.action_buttons["start"].invoke()
        self.assertTrue(sessions[0].started.wait(1))
        start_id = next(iter(controller.tasks))
        self.window.action_buttons["test-sources"].invoke()
        self.assertTrue(sessions[1].started.wait(1))
        source_id = self.window.selected_task_id()
        self.assertNotEqual(start_id, source_id)
        self.assertTrue(all(str(button["state"]) == "normal"
                            for action, button in self.window.action_buttons.items() if action != 'start'))
        self.assertEqual(str(self.window.action_buttons['start']['state']), 'disabled')
        self.window.variables["source_root"].set("D:/edited")
        self.assertEqual(str(self.window._fields["source_root"]["state"]), "normal")
        self.assertEqual(controller.tasks[start_id].values["source_root"], source_root)
        controller.events.put({"task_id": start_id, "type": "input", "kind": "admin"})
        controller.events.put({"task_id": source_id, "type": "status", "message": "Kaynak denetimi sürüyor"})
        controller.poll()
        self.root.update_idletasks()
        self.assertIn(start_id, self.window._admin_dialogs)
        self.assertIsNone(self.root.grab_current())
        self.assertNotIn("Kaynak denetimi sürüyor", self.window.status_var.get())
        self.window.details_button.invoke()
        self.root.update()
        self.assertIn("Kaynak denetimi sürüyor", self.window.status_var.get())
        self.window.stop_button.invoke()
        self.assertTrue(sessions[1].stopped)
        self.assertFalse(sessions[0].stopped)
        self.window.dismiss_admin(start_id)
        self.assertEqual(sessions[0].sent, [])

    def test_task_rows_have_distinct_short_identifiers(self):
        self.window.update_tasks([
            {"id": "abc123-one", "action": "bundle", "profile": "dev", "status": "running", "values": {"output": "C:/one"}},
            {"id": "def456-two", "action": "bundle", "profile": "dev", "status": "running", "values": {"output": "C:/two"}},
        ])
        first = self.window.task_tree.item("abc123-one", "values")
        second = self.window.task_tree.item("def456-two", "values")
        self.assertNotEqual(first, second)
        self.assertIn("abc123", " ".join(first))
        self.assertIn("def456", " ".join(second))

    def test_open_ready_uses_controller_callback_with_selected_task(self):
        window = self.window
        window.update_tasks([{"id": "dev", "action": "start", "profile": "dev", "status": "ready", "values": {}}], selected_id="dev")
        window.handle_event({"task_id": "dev", "type": "ready", "url": "http://127.0.0.1:8000/app/"})
        opened = []
        window.on_open = lambda url, task_id: opened.append((url, task_id))
        with patch("webbrowser.open", side_effect=AssertionError("browser invoked on Tk thread")):
            window._open_ready()
        self.assertEqual(opened, [("http://127.0.0.1:8000/app/", "dev")])


if __name__ == "__main__":
    unittest.main()
