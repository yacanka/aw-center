"""Notification identity and independent-connection regressions."""

from tests.fixtures.workflow import seed_projects
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
import uuid

from django.core import mail
from django.db import connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from orgs.models import Panel, Person, Project, ResponsibleAssignment

from compliance.models import ComplianceDocument, CoverPage, NotificationLog, TrackingProfile
from compliance.notifications import (
    _finish_success, claim_notifications, deliver_notification,
    materialize_profile_events, notification_event_key, notification_is_enabled, scan_notifications,
)


@override_settings(
    DEBUG=False,
    AWCENTER_DEPLOYMENT_MODE="windows-native",
    AWCENTER_MAIL_TRANSPORT="django",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="no-reply@example.invalid",
)
class NotificationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        seed_projects()
        project, _ = Project.objects.get_or_create(slug="hys", defaults={"name": "Ozgur"})
        panel = Panel.objects.create(project=project, name="Panel", discipline="Systems", ata="27")
        person = Person.objects.create(person_id="notification-race", name="Engineer", email="engineer@example.invalid")
        ResponsibleAssignment.objects.create(panel=panel, person=person, responsibility_role="AS")
        self.profile = TrackingProfile.objects.create(
            document=ComplianceDocument.objects.create(
                project=project, panel=panel, document_name="Test document", document_no="DOC-ONE",
                cover_page=CoverPage.objects.create(project=project, number="CP-RACE"),
            ),
            notification_enabled=True, notification_events=["revision_available"],
            docproof_status="revision_available", docproof_issue="B",
        )

    def race(self, operation):
        barrier = Barrier(2)
        def run():
            try:
                barrier.wait(timeout=5)
                return operation()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(lambda _: run(), range(2), timeout=15))

    def test_concurrent_materialization_and_claim_produce_one_delivery(self):
        self.assertCountEqual(self.race(lambda: materialize_profile_events(self.profile)), [0, 1])
        claims = self.race(lambda: claim_notifications(limit=1))
        self.assertCountEqual([len(result) for result in claims], [0, 1])
        log_id, token = next(result[0] for result in claims if result)
        self.assertTrue(deliver_notification(log_id, token))
        self.assertFalse(deliver_notification(log_id, token))
        self.assertEqual(NotificationLog.objects.get().attempt_count, 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_concurrent_scans_send_one_message(self):
        results = self.race(scan_notifications)
        self.assertEqual(sum(result["sent"] for result in results), 1)
        self.assertEqual(NotificationLog.objects.get().status, NotificationLog.Status.SENT)
        self.assertEqual(len(mail.outbox), 1)

    def test_materialization_waits_for_number_update_and_reads_cleared_evidence(self):
        changed, release, started = Event(), Event(), Event()
        def update_number():
            try:
                with transaction.atomic():
                    document = ComplianceDocument.objects.select_for_update().get(pk=self.profile.document_id)
                    document.document_no = "DOC-TWO"
                    document.save(update_fields=["document_no"])
                    TrackingProfile.objects.filter(pk=self.profile.pk).update(
                        docproof_status="never_checked", docproof_issue="",
                    )
                    changed.set()
                    if not release.wait(5):
                        raise TimeoutError("Number update was not released")
            finally:
                connections.close_all()
        def materialize():
            try:
                started.set()
                return materialize_profile_events(self.profile)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            writer = pool.submit(update_number)
            try:
                self.assertTrue(changed.wait(5))
                scanner = pool.submit(materialize)
                self.assertTrue(started.wait(5))
            finally:
                release.set()
            writer.result(timeout=5)
            self.assertEqual(scanner.result(timeout=5), 0)
        self.assertEqual(NotificationLog.objects.count(), 0)

    def test_reclaimed_delivery_rejects_old_completion_and_keeps_message_id(self):
        materialize_profile_events(self.profile)
        log_id, old_token = claim_notifications()[0]
        message_id = NotificationLog.objects.get(pk=log_id).message_id
        NotificationLog.objects.filter(pk=log_id).update(claim_expires_at=timezone.now() - timedelta(seconds=1))
        _, new_token = claim_notifications()[0]
        self.assertNotEqual(old_token, new_token)
        self.assertFalse(_finish_success(log_id, old_token, 1))
        self.assertTrue(deliver_notification(log_id, new_token))
        self.assertEqual(NotificationLog.objects.get(pk=log_id).message_id, message_id)
        self.assertEqual(len(mail.outbox), 1)


@override_settings(
    DEBUG=False,
    AWCENTER_MAIL_TRANSPORT="django",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="no-reply@example.invalid",
)
class NotificationIdentityTests(TransactionTestCase):
    def setUp(self):
        super().setUp()
        seed_projects()

    def test_revision_scans_preserve_claims_and_do_not_resend_existing_events(self):
        project, _ = Project.objects.get_or_create(slug="hys", defaults={"name": "HYS"})
        cover = CoverPage.objects.create(project=project, number="CP-REVISION")
        saved = []
        for status in ("sent", "pending", "claimed", "failed", "cancelled"):
            document = ComplianceDocument.objects.create(
                project=project, cover_page=cover, document_name=status, document_no=f"DOC-{status}",
            )
            profile = TrackingProfile.objects.create(
                document=document, notification_enabled=True,
                notification_events=["revision_available"], docproof_status="revision_available", docproof_issue="B",
            )
            key = notification_event_key(profile, "revision_available", "B")
            token = uuid.uuid4() if status == "claimed" else None
            log = NotificationLog.objects.create(
                profile_id=profile.pk, event_type="revision_available", event_key=key,
                message_id=f"<{key}@awcenter>", status=status, lease_token=token,
                claim_expires_at=timezone.now() + timedelta(minutes=10) if token else None,
                attempt_count=2, recipient_count=1 if status == "sent" else 0,
                sent_at=timezone.now() if status == "sent" else None,
                error_code="MAIL_DELIVERY_TIMEOUT" if status == "failed" else "",
            )
            saved.append(NotificationLog.objects.values().get(pk=log.pk))
        for before in saved:
            profile = TrackingProfile.objects.get(pk=before["profile_id"])
            self.assertEqual(materialize_profile_events(profile), 0)
            # A cancelled event becomes deliverable again when its evidence is active.
            expected = {**before, "status": "pending"} if before["status"] == "cancelled" else before
            self.assertEqual(NotificationLog.objects.values().get(pk=before["id"]), expected)
            self.assertTrue(notification_is_enabled(profile, before["event_type"], before["event_key"]))
        self.assertEqual(NotificationLog.objects.count(), 5)
        sent = NotificationLog.objects.get(status="sent")
        self.assertEqual(sent.attempt_count, 2)
        TrackingProfile.objects.exclude(pk=sent.profile_id).update(notification_enabled=False)
        self.assertEqual(scan_notifications()["sent"], 0)
        self.assertEqual(len(mail.outbox), 0)
        document = sent.profile.document
        document.document_no = "DOC-NEW"
        document.save(update_fields=["document_no"])
        self.assertEqual(materialize_profile_events(sent.profile), 1)
        self.assertEqual(materialize_profile_events(sent.profile), 0)
        self.assertEqual(NotificationLog.objects.count(), 6)
