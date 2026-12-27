"""The shared notification worker processes account and JIRA outboxes only."""

from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command, get_commands
from django.core.management.base import CommandError
from django.db import OperationalError, connection
from django.test import TestCase, override_settings

from integrations.jira.workflow_models import JiraReminderDelivery
from users.models import PasswordResetDelivery
from users.password_reset_notifications import enqueue_password_reset


@override_settings(
    AWCENTER_MAIL_TRANSPORT="django",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="no-reply@example.invalid",
)
class NotificationWorkerTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("worker-user", email="reset@example.invalid")
        self.output = StringIO()
        self.signals = patch("integrations.management.commands.run_notification_worker.signal.signal")
        self.signals.start()
        self.addCleanup(self.signals.stop)

    def run_once(self, **options):
        call_command("run_notification_worker", once=True, stdout=self.output, stderr=StringIO(), **options)

    def test_worker_continues_jira_reminders_after_password_reset_timeout(self):
        reset, _ = enqueue_password_reset(self.user)
        reminder = JiraReminderDelivery.objects.create(
            requested_by=self.user, idempotency_key="worker-timeout",
            message_id="<worker-timeout@awcenter>", subject="Reminder",
            context={}, recipients=["recipient@example.invalid"],
        )
        with patch("users.password_reset_notifications.send_html_email", side_effect=TimeoutError()):
            self.run_once()
        reset.refresh_from_db()
        reminder.refresh_from_db()
        self.assertEqual(reset.status, PasswordResetDelivery.Status.FAILED)
        self.assertEqual(reminder.status, JiraReminderDelivery.Status.SENT)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("password_reset_failed=1", self.output.getvalue())
        self.assertIn("dcc_sent=1", self.output.getvalue())
        self.assertNotIn("compliance_", self.output.getvalue())
        self.assertNotIn("run_compdoc_notification_worker", get_commands())

    def test_worker_signals_startup_before_smtp_and_heartbeats_after_the_scan(self):
        reset, _ = enqueue_password_reset(self.user)
        with TemporaryDirectory() as temporary:
            ready = Path(temporary) / "notification-ready"
            heartbeat = Path(temporary) / "notification"
            observed = []

            def smtp_timeout(*args, **kwargs):
                observed.append((ready.is_file(), heartbeat.is_file()))
                raise TimeoutError

            with patch.dict("os.environ", {"AWCENTER_NOTIFICATION_READY_FILE": str(ready)}), \
                 patch("users.password_reset_notifications.send_html_email", side_effect=smtp_timeout):
                self.run_once(heartbeat_file=str(heartbeat))

            self.assertEqual(observed, [(True, False)])
            self.assertTrue(heartbeat.is_file())
            reset.refresh_from_db()
            self.assertEqual(reset.error_code, "MAIL_DELIVERY_TIMEOUT")

    def test_worker_does_not_signal_startup_when_the_notification_database_is_unavailable(self):
        with TemporaryDirectory() as temporary:
            ready = Path(temporary) / "notification-ready"
            ready.touch()
            with patch.dict("os.environ", {"AWCENTER_NOTIFICATION_READY_FILE": str(ready)}), \
                 patch.object(connection, "cursor", side_effect=OperationalError("fixture detail")):
                with self.assertRaisesMessage(CommandError, "Notification queue database is unavailable") as caught:
                    self.run_once()
            self.assertFalse(ready.exists())
            self.assertNotIn("fixture detail", str(caught.exception))
