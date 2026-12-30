"""Watcher drafts and delivery of previously queued reminders."""

from datetime import timedelta
from pathlib import Path
import uuid
from types import SimpleNamespace as NS
from unittest.mock import patch

from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from orgs.models import Project, ProjectRoleAssignment

from integrations.jira.workflow_models import JiraTrackedIssue, JiraReminderDelivery
from integrations.jira.reminder_notifications import (
    claim_dcc_reminders, deliver_dcc_reminder, finish_failure, finish_success, process_dcc_reminder_deliveries,
)
from tests.fixtures.jira_access import grant_jira
from tests.fixtures.workflow import CatalogTestMixin


@override_settings(JIRA_URL="https://jira.example.invalid")
class DccReminderTests(CatalogTestMixin, TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model

        self.user = get_user_model().objects.create_user("reminder-owner", password="pass")
        grant_jira(self.user, "watcher")
        self.project = Project.objects.get(slug="hys")
        ProjectRoleAssignment.objects.create(
            user=self.user,
            project=self.project,
            domain=ProjectRoleAssignment.Domain.JIRA,
            role=ProjectRoleAssignment.Role.OPERATOR,
        )
        self.record = JiraTrackedIssue.objects.create(
            issue="CHN-42",
            title="ECD title",
            owner=self.user,
        )
        self.record.projects.add(self.project)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

        self.url = f"/api/integrations/jira/records/{self.record.id}/reminder-draft/"
        self.payload = {"version": 1, "ccb_no": 142, "due_date": "2027-01-08"}

    def prepare_jira(self, factory, components=("HYS",), addresses=("reviewer@example.invalid",)):
        connector = factory.return_value
        connector.get_issue.return_value = NS(fields=NS(
            issuetype=NS(subtask=False), subtasks=[], components=[NS(name=name) for name in components],
        ))
        connector.get_open_subtask.return_value = [
            NS(fields=NS(assignee=NS(emailAddress=address))) for address in addresses
        ]
        return connector

    @patch("integrations.jira.reminder_service.jira_connector_for")
    def test_draft_is_private_repeatable_and_never_queued(self, factory):
        self.prepare_jira(factory)
        for _ in range(2):
            response = self.client.post(self.url, self.payload, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(response.json(), {
                "subject": "[Example hys] CCB 142 · Açık Görev Hatırlatması",
                "to": ["reviewer@example.invalid"],
                "issue": "CHN-42",
                "title": "ECD title",
                "jira_url": "https://jira.example.invalid/browse/CHN-42",
                "ccb_no": 142,
                "due_date": "2027-01-08",
            })
        self.assertFalse(JiraReminderDelivery.objects.exists())
        self.assertEqual(len(mail.outbox), 0)
        self.record.refresh_from_db()
        self.assertEqual(self.record.owner_id, self.user.pk)
        self.assertEqual(self.record.issue, "CHN-42")
        self.assertEqual(self.record.version, 1)
        self.assertEqual(list(self.record.projects.values_list("slug", flat=True)), ["hys"])

    @patch("integrations.jira.reminder_service.jira_connector_for")
    def test_multi_project_record_is_hidden(self, factory):
        self.record.projects.add(Project.objects.get(slug="aesa"))
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 404)
        factory.assert_not_called()

    @patch("integrations.jira.reminder_service.jira_connector_for")
    def test_single_project_subject_and_unique_recipients(self, factory):
        self.prepare_jira(factory, ("HYS", "HYS"), (
            "B@example.invalid", "a@example.invalid", "b@example.invalid", None, "invalid",
        ))
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["subject"], "[Example hys] CCB 142 · Açık Görev Hatırlatması")
        self.assertEqual(response.data["to"], ["a@example.invalid", "b@example.invalid"])

    @patch("integrations.jira.reminder_service.jira_connector_for")
    def test_no_valid_recipient_or_project_mismatch_never_returns_addresses(self, factory):
        self.prepare_jira(factory, addresses=(None, "invalid", "x@example.invalid\r\nBcc: y@example.invalid"))
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("example.invalid", str(response.data))
        self.prepare_jira(factory, ("AESA",))
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("reviewer@", str(response.data))

    @patch("integrations.jira.reminder_service.jira_connector_for")
    def test_version_is_rechecked_after_jira_lookup(self, factory):
        connector = self.prepare_jira(factory)

        def concurrent_change(*args):
            JiraTrackedIssue.objects.filter(pk=self.record.pk).update(version=2)
            return connector.get_open_subtask.return_value

        connector.get_open_subtask.side_effect = concurrent_change
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("reviewer@", str(response.data))

    def test_retired_enqueue_endpoint_cannot_send(self):
        response = self.client.post(
            f"/api/integrations/jira/records/{self.record.id}/reminders/",
            self.payload, format="json", HTTP_IDEMPOTENCY_KEY="old-frontend",
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(JiraReminderDelivery.objects.exists())

    def test_legacy_session_payload_is_rejected(self):
        response = self.client.post(
            self.url,
            {
                "version": 1,
                "ccb_no": 12,
                "due_date": "2026-09-10",
                "JSESSIONID": "must-not-be-accepted",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "JIRA_SESSION_CANONICAL_REQUIRED")

    @patch("integrations.jira.reminder_service.build_reminder_snapshot")
    def test_legacy_inactive_record_can_receive_reminders(self, build_snapshot):
        build_snapshot.return_value = {"to": ["recipient@example.test"]}
        self.record.active = False
        self.record.save(update_fields=("active",))

        response = self.client.post(
            self.url,
            {"version": 1, "ccb_no": 12, "due_date": "2026-09-10"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        build_snapshot.assert_called_once()

    @patch("integrations.jira.reminder_service.build_reminder_snapshot")
    def test_stale_record_version_is_rejected_before_jira_access(self, build_snapshot):
        self.record.version = 2
        self.record.save(update_fields=("version",))

        response = self.client.post(
            self.url,
            {"version": 1, "ccb_no": 12, "due_date": "2026-09-10"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        build_snapshot.assert_not_called()

    @patch("integrations.jira.reminder_service.build_reminder_snapshot")
    def test_unassigned_user_cannot_discover_or_draft_record(self, build_snapshot):
        from django.contrib.auth import get_user_model

        outsider = get_user_model().objects.create_user("reminder-outsider", password="pass")
        self.client.force_authenticate(grant_jira(outsider, "watcher"))

        response = self.client.post(
            self.url,
            {"version": 1, "ccb_no": 12, "due_date": "2026-09-10"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        build_snapshot.assert_not_called()

    @override_settings(
        AWCENTER_MAIL_TRANSPORT="django",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_notification_worker_delivers_claimed_reminder_with_stable_message_id(self):
        delivery = JiraReminderDelivery.objects.create(
            record=self.record,
            requested_by=self.user,
            idempotency_key="dcc-reminder-005",
            message_id="<dcc-reminder-test@awcenter>",
            subject="Reminder subject",
            context=reminder_snapshot(self.record)["context"],
            recipients=["recipient@example.test"],
        )
        delivery_id, token = claim_dcc_reminders()[0]

        delivered = deliver_dcc_reminder(delivery_id, token)

        self.assertTrue(delivered)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, JiraReminderDelivery.Status.SENT)
        self.assertEqual(delivery.recipient_count, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].extra_headers["Message-ID"], delivery.message_id)

    @override_settings(
        AWCENTER_MAIL_TRANSPORT="django",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_timeout_retries_and_claims_next_reminder_only_when_ready(self):
        from integrations.mail import send_html_email

        first = self.create_delivery("timeout-first")
        second = self.create_delivery("timeout-second")
        # Establish queue order explicitly: equal Windows clock ticks fall back
        # to random UUID ordering and do not imply insertion order.
        JiraReminderDelivery.objects.filter(pk=first.pk).update(
            created_at=second.created_at - timedelta(seconds=1),
        )

        def smtp_send(subject, body, recipients, **kwargs):
            if kwargs["message_id"] == first.message_id:
                second.refresh_from_db()
                self.assertEqual(second.status, JiraReminderDelivery.Status.PENDING)
                raise TimeoutError("private upstream timeout detail")
            send_html_email(subject, body, recipients, **kwargs)

        with patch("integrations.jira.reminder_notifications.send_html_email", side_effect=smtp_send):
            result = process_dcc_reminder_deliveries()
        self.assertEqual(result, {"processed": 2, "sent": 1, "failed": 1})
        first.refresh_from_db()
        self.assertEqual(first.error_code, "MAIL_DELIVERY_TIMEOUT")
        self.assertIsNotNone(first.next_attempt_at)
        self.assertIsNone(first.lease_token)
        first.next_attempt_at = timezone.now()
        first.save(update_fields=["next_attempt_at"])
        self.assertEqual(process_dcc_reminder_deliveries()["sent"], 1)
        first.refresh_from_db()
        self.assertEqual(first.status, JiraReminderDelivery.Status.SENT)
        self.assertEqual(mail.outbox[-1].extra_headers["Message-ID"], first.message_id)

    def test_expired_reminder_lease_cannot_send(self):
        delivery = self.create_delivery("expired")
        delivery_id, token = claim_dcc_reminders()[0]
        JiraReminderDelivery.objects.filter(pk=delivery_id).update(
            claim_expires_at=timezone.now() - timedelta(seconds=1),
        )
        with patch("integrations.jira.reminder_notifications.send_html_email") as smtp_send:
            self.assertFalse(deliver_dcc_reminder(delivery_id, token))
        smtp_send.assert_not_called()
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, JiraReminderDelivery.Status.CLAIMED)

    def test_timeout_after_reclaim_preserves_new_reminder_lease(self):
        delivery = self.create_delivery("reclaimed")
        delivery_id, token = claim_dcc_reminders()[0]
        new_token = uuid.uuid4()

        def timeout_after_reclaim(*args, **kwargs):
            JiraReminderDelivery.objects.filter(pk=delivery_id).update(lease_token=new_token)
            raise TimeoutError()

        with patch("integrations.jira.reminder_notifications.send_html_email", side_effect=timeout_after_reclaim):
            self.assertFalse(deliver_dcc_reminder(delivery_id, token))
        delivery.refresh_from_db()
        self.assertEqual(delivery.lease_token, new_token)
        self.assertEqual(delivery.status, JiraReminderDelivery.Status.CLAIMED)

    def create_delivery(self, key):
        return JiraReminderDelivery.objects.create(
            record=self.record, requested_by=self.user, idempotency_key=key,
            message_id=f"<{key}@awcenter>", subject="Reminder subject",
            context=reminder_snapshot(self.record)["context"],
            recipients=["recipient@example.invalid"],
        )

    @override_settings(NOTIFICATION_BATCH_SIZE=1)
    def test_due_retry_and_expired_claim_obey_batch_exclusions_and_old_worker_fence(self):
        now = timezone.now()
        retry = self.create_delivery("retry")
        expired = self.create_delivery("expired-claim")
        future = self.create_delivery("future")
        old_token = uuid.uuid4()
        JiraReminderDelivery.objects.filter(pk=retry.pk).update(
            status="failed", next_attempt_at=now, attempt_count=1, error_code="MAIL_DELIVERY_TIMEOUT",
        )
        JiraReminderDelivery.objects.filter(pk=expired.pk).update(
            status="claimed", claim_expires_at=now, lease_token=old_token,
        )
        JiraReminderDelivery.objects.filter(pk=future.pk).update(
            status="failed", next_attempt_at=now + timedelta(seconds=1),
        )
        claims = claim_dcc_reminders(now=now, limit=10, exclude_ids={expired.pk})
        self.assertEqual([pk for pk, _ in claims], [retry.pk])
        retry.refresh_from_db()
        self.assertEqual(retry.attempt_count, 2)
        self.assertEqual(retry.error_code, "")
        self.assertIsNone(retry.next_attempt_at)
        self.assertEqual(retry.claim_expires_at, now + timedelta(minutes=15))
        [(pk, token)] = claim_dcc_reminders(now=now)
        self.assertEqual(pk, expired.pk)
        self.assertNotEqual(token, old_token)
        self.assertEqual(claim_dcc_reminders(now=now), [])
        self.assertFalse(finish_success(pk, old_token, 1))
        self.assertFalse(finish_failure(pk, old_token, "STALE"))
        self.assertTrue(finish_success(pk, token, 1))
        self.assertFalse(finish_success(pk, token, 1))

    def test_timeout_after_lease_expiry_leaves_claim_recoverable(self):
        delivery = self.create_delivery("expired-timeout")
        delivery_id, token = claim_dcc_reminders()[0]

        def expired_timeout(*args, **kwargs):
            JiraReminderDelivery.objects.filter(pk=delivery_id).update(
                claim_expires_at=timezone.now() - timedelta(seconds=1),
            )
            raise TimeoutError()

        with patch("integrations.jira.reminder_notifications.send_html_email", side_effect=expired_timeout):
            self.assertFalse(deliver_dcc_reminder(delivery_id, token))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, JiraReminderDelivery.Status.CLAIMED)
        self.assertEqual(delivery.lease_token, token)
        self.assertEqual(delivery.error_code, "")

    @override_settings(
        AWCENTER_MAIL_TRANSPORT="django", NOTIFICATION_BATCH_SIZE=2,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_lease_overrun_is_not_reclaimed_again_in_same_pass(self):
        from integrations.mail import send_html_email

        first = self.create_delivery("overrun-first")
        second = self.create_delivery("overrun-second")

        def overrun(subject, body, recipients, **kwargs):
            if kwargs["message_id"] == first.message_id:
                JiraReminderDelivery.objects.filter(pk=first.pk).update(
                    claim_expires_at=timezone.now() - timedelta(seconds=1),
                )
            send_html_email(subject, body, recipients, **kwargs)

        with patch("integrations.jira.reminder_notifications.send_html_email", side_effect=overrun):
            process_dcc_reminder_deliveries()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.attempt_count, 1)
        self.assertEqual(first.status, JiraReminderDelivery.Status.CLAIMED)
        self.assertEqual(second.status, JiraReminderDelivery.Status.SENT)
        self.assertEqual(process_dcc_reminder_deliveries()["sent"], 1)
        first.refresh_from_db()
        self.assertEqual(first.status, JiraReminderDelivery.Status.SENT)


def reminder_snapshot(record):
    return {
        "subject": "[HYS] CCB - 12 toplantı gündemi",
        "recipients": ["recipient@example.test"],
        "context": {
            "issue": record.issue,
            "title": record.title,
            "jira_url": f"https://jira.example.test/browse/{record.issue}",
            "project_labels": ["HYS"],
            "ccb_no": 12,
            "due_date": "2026-09-10",
            "record_id": str(record.id),
            "record_version": record.version,
        },
    }


class ReminderRecipientRegressionTests(SimpleTestCase):
    @override_settings(JIRA_VERIFY_SSL=True, JIRA_CERTIFICATE_FILE=Path("/missing-fixture-ca"))
    def test_only_open_jira_assignees_receive_mail_with_no_fixed_extra_recipients(self):
        from integrations.jira.client import JiraConnector
        from integrations.jira.reminder_service import reminder_recipients
        issues = {
            "ROOT-1": NS(fields=NS(subtasks=[NS(key=f"SUB-{n}") for n in range(1, 5)])),
            "SUB-1": NS(fields=NS(status=NS(name="Open", statusCategory=NS(key="new")), assignee=NS(emailAddress="first@example.invalid"))),
            "SUB-2": NS(fields=NS(status=NS(name="Closed", statusCategory=NS(key="done")), assignee=NS(emailAddress="closed@example.invalid"))),
            "SUB-3": NS(fields=NS(status=NS(name="In Review", statusCategory=NS(key="indeterminate")), assignee=NS(emailAddress="FIRST@example.invalid"))),
            "SUB-4": NS(fields=NS(status=NS(name="Open", statusCategory=NS(key="new")), assignee=NS(emailAddress="invalid-address"))),
        }
        with patch("integrations.jira.client.JIRA") as jira:
            jira.return_value.search_issues.side_effect = [[issues[f"SUB-{n}"] for n in range(1, 5)], []]
            connector = JiraConnector("https://jira.example.invalid", "synthetic-session")
            connector.set_issue("ROOT-1")
            self.assertEqual(reminder_recipients(connector.get_open_subtask()), ["first@example.invalid"])
