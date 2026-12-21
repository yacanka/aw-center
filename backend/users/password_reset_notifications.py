"""Durable and fenced password-reset email delivery."""

import logging
import secrets
import time
import uuid
from datetime import timedelta
from urllib.parse import urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from integrations.mail import MailUnavailable, send_html_email
from integrations.mail_delivery import (
    claim_deliveries, finish_delivery, iter_delivery_claims, owned_delivery,
)

from .models import PasswordResetDelivery
from .email_policy import accounts_for_email
from .password_reset_tokens import (
    account_state_digest,
    current_token_timestamp,
    make_token_at,
)


LOGGER = logging.getLogger(__name__)
User = get_user_model()
REQUEST_COOLDOWN_SECONDS = 60
LEASE_SECONDS = 15 * 60
RETRY_SECONDS = 5 * 60
MIN_PUBLIC_RESPONSE_SECONDS = 0.2


def pad_password_reset_response(started_at):
    """Mask the normal known/unknown-account database timing difference."""

    remaining = MIN_PUBLIC_RESPONSE_SECONDS - (time.monotonic() - started_at)
    if remaining > 0:
        time.sleep(remaining)


@transaction.atomic
def enqueue_password_reset(user):
    """Materialize at most one live delivery for the current account state."""

    locked_user = User.objects.select_for_update().get(pk=user.pk)
    if not locked_user.is_active or not locked_user.email:
        return None, False

    now = timezone.now()
    state_digest = account_state_digest(locked_user)
    token_cutoff = now - timedelta(seconds=max(int(settings.PASSWORD_RESET_TIMEOUT), 1))
    active = PasswordResetDelivery.objects.filter(
        user=locked_user,
        state_digest=state_digest,
        token_timestamp__isnull=False,
        requested_at__gt=token_cutoff,
        status__in=(
            PasswordResetDelivery.Status.PENDING,
            PasswordResetDelivery.Status.CLAIMED,
            PasswordResetDelivery.Status.FAILED,
        ),
    ).order_by("requested_at")
    existing = active.first()
    if existing is not None:
        return existing, False

    recent_sent = PasswordResetDelivery.objects.filter(
        user=locked_user,
        state_digest=state_digest,
        status=PasswordResetDelivery.Status.SENT,
        requested_at__gte=now - timedelta(seconds=REQUEST_COOLDOWN_SECONDS),
    ).first()
    if recent_sent is not None:
        return recent_sent, False

    delivery_id = uuid.uuid4()
    delivery = PasswordResetDelivery.objects.create(
        id=delivery_id,
        user=locked_user,
        state_digest=state_digest,
        token_timestamp=current_token_timestamp(),
        message_id=f"<password-reset-{delivery_id.hex}@awcenter>",
        requested_at=now,
    )
    return delivery, True


def process_password_reset_deliveries():
    """Claim and deliver one bounded password-reset batch."""

    processed = sent = failed = 0
    for delivery_id, lease_token in iter_delivery_claims(claim_password_reset_deliveries):
        processed += 1
        outcome = deliver_password_reset(delivery_id, lease_token)
        if outcome == PasswordResetDelivery.Status.SENT:
            sent += 1
        elif outcome == PasswordResetDelivery.Status.FAILED:
            failed += 1
    return {"processed": processed, "sent": sent, "failed": failed}


def claim_password_reset_deliveries(*, now=None, limit=None, exclude_ids=()):
    return claim_deliveries(
        PasswordResetDelivery.objects.order_by("requested_at", "id"),
        lease_seconds=LEASE_SECONDS, now=now, limit=limit, exclude_ids=exclude_ids,
    )


def deliver_password_reset(delivery_id, lease_token):
    """Deliver only while the supplied lease owns the outbox row."""

    try:
        delivery = owned_delivery(PasswordResetDelivery, delivery_id, lease_token).select_related("user").get()
    except PasswordResetDelivery.DoesNotExist:
        return None

    cancellation_code = _cancellation_code(delivery)
    if cancellation_code:
        return _finish_cancelled(delivery_id, lease_token, cancellation_code)

    try:
        body = _render_password_reset(delivery)
        send_html_email(
            "Şifre sıfırlama",
            body,
            [delivery.user.email],
            message_id=delivery.message_id,
        )
    except MailUnavailable:
        return _finish_failure(delivery_id, lease_token, "MAIL_TRANSPORT_UNAVAILABLE")
    except TimeoutError:
        LOGGER.warning("Password-reset SMTP operation timed out.", extra={"delivery_id": str(delivery_id)})
        return _finish_failure(delivery_id, lease_token, "MAIL_DELIVERY_TIMEOUT")
    except Exception as exc:
        LOGGER.warning(
            "Password-reset notification delivery failed.",
            extra={
                "delivery_id": str(delivery_id),
                "error_type": type(exc).__name__,
            },
        )
        return _finish_failure(delivery_id, lease_token, "MAIL_DELIVERY_FAILED")
    return _finish_success(delivery_id, lease_token)


def _cancellation_code(delivery):
    user = delivery.user
    if not user.is_active or not user.email:
        return "ACCOUNT_UNAVAILABLE"
    # A pre-migration queued request must not pick one legacy duplicate account.
    if accounts_for_email(user.email).exclude(pk=user.pk).exists():
        return "ACCOUNT_UNAVAILABLE"
    if timezone.now() >= delivery.requested_at + timedelta(
        seconds=max(int(settings.PASSWORD_RESET_TIMEOUT), 1)
    ):
        return "TOKEN_EXPIRED_BEFORE_DELIVERY"
    if not secrets.compare_digest(delivery.state_digest, account_state_digest(user)):
        return "ACCOUNT_STATE_CHANGED"
    return ""


def _render_password_reset(delivery):
    uid = urlsafe_base64_encode(force_bytes(delivery.user_id))
    token = make_token_at(delivery.user, delivery.token_timestamp)
    reset_url = urlsplit(settings.FRONTEND_RESET_URL)
    fragmentless_url = urlunsplit(
        (reset_url.scheme, reset_url.netloc, reset_url.path, reset_url.query, "")
    )
    reset_link = f"{fragmentless_url}#{urlencode({'uid': uid, 'token': token})}"
    return render_to_string(
        "users/password_reset.html",
        {"reset_link": reset_link},
    )


def _finish_success(delivery_id, lease_token):
    updated = finish_delivery(
        PasswordResetDelivery, delivery_id, lease_token,
        status=PasswordResetDelivery.Status.SENT, sent_at=timezone.now(),
    )
    return PasswordResetDelivery.Status.SENT if updated else None


def _finish_failure(delivery_id, lease_token, error_code):
    updated = finish_delivery(
        PasswordResetDelivery, delivery_id, lease_token,
        status=PasswordResetDelivery.Status.FAILED, error_code=error_code,
        next_attempt_at=timezone.now() + timedelta(seconds=RETRY_SECONDS),
    )
    return PasswordResetDelivery.Status.FAILED if updated else None


def _finish_cancelled(delivery_id, lease_token, error_code):
    updated = finish_delivery(
        PasswordResetDelivery, delivery_id, lease_token,
        status=PasswordResetDelivery.Status.CANCELLED, error_code=error_code, cancelled_at=timezone.now(),
    )
    return PasswordResetDelivery.Status.CANCELLED if updated else None
