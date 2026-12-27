"""Lease-fenced delivery of durable Watcher reminder emails."""

import logging
from datetime import timedelta

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from integrations.mail import MailUnavailable, send_html_email
from integrations.mail_delivery import (
    claim_deliveries, finish_delivery, iter_delivery_claims, owned_delivery,
)

from .workflow_models import JiraReminderDelivery

LOGGER = logging.getLogger(__name__)


def process_dcc_reminder_deliveries():
    processed = sent = failed = 0
    for delivery_id, lease_token in iter_delivery_claims(claim_dcc_reminders):
        processed += 1
        if deliver_dcc_reminder(delivery_id, lease_token):
            sent += 1
        else:
            failed += 1
    return {"processed": processed, "sent": sent, "failed": failed}


def claim_dcc_reminders(*, now=None, limit=None, exclude_ids=()):
    return claim_deliveries(
        JiraReminderDelivery.objects.order_by("created_at", "id"),
        lease_seconds=settings.NOTIFICATION_LOCK_SECONDS, now=now, limit=limit, exclude_ids=exclude_ids,
    )


def deliver_dcc_reminder(delivery_id, lease_token):
    try:
        delivery = owned_delivery(JiraReminderDelivery, delivery_id, lease_token).get()
    except JiraReminderDelivery.DoesNotExist:
        return False
    try:
        body = render_to_string("integrations/jira/reminder_email.html", delivery.context)
        send_html_email(
            delivery.subject,
            body,
            delivery.recipients,
            message_id=delivery.message_id,
        )
    except MailUnavailable:
        return finish_failure(delivery_id, lease_token, "MAIL_TRANSPORT_UNAVAILABLE")
    except TimeoutError:
        LOGGER.warning("DCC reminder SMTP operation timed out.", extra={"delivery_id": str(delivery_id)})
        return finish_failure(delivery_id, lease_token, "MAIL_DELIVERY_TIMEOUT")
    except Exception as error:
        LOGGER.warning(
            "DCC reminder delivery failed.",
            extra={"delivery_id": str(delivery_id), "error_type": type(error).__name__},
        )
        return finish_failure(delivery_id, lease_token, "MAIL_DELIVERY_FAILED")
    return finish_success(delivery_id, lease_token, len(delivery.recipients))


def finish_success(delivery_id, lease_token, recipient_count):
    now = timezone.now()
    return finish_delivery(
        JiraReminderDelivery, delivery_id, lease_token,
        status=JiraReminderDelivery.Status.SENT, recipient_count=recipient_count,
        sent_at=now, updated_at=now,
    )


def finish_failure(delivery_id, lease_token, error_code):
    finish_delivery(
        JiraReminderDelivery, delivery_id, lease_token,
        status=JiraReminderDelivery.Status.FAILED, error_code=error_code,
        next_attempt_at=timezone.now()
        + timedelta(seconds=max(int(settings.JIRA_REMINDER_RETRY_SECONDS), 30)),
    )
    return False
