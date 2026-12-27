"""Database leases shared by the password-reset and JIRA reminder outboxes.

Callers supply the ordered, domain-scoped queryset and delivery policy. The
transaction ends before rendering or SMTP. No message content is read here.
"""

from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone


def delivery_batch_size():
    return max(int(settings.NOTIFICATION_BATCH_SIZE), 1)


def iter_delivery_claims(claim):
    """Claim just before sending, without reclaiming a slow delivery in the same pass."""
    attempted = set()
    for _ in range(delivery_batch_size()):
        claims = claim(limit=1, exclude_ids=attempted)
        if not claims:
            break
        delivery_id, token = claims[0]
        attempted.add(delivery_id)
        yield delivery_id, token


@transaction.atomic
def claim_deliveries(queryset, *, lease_seconds, now=None, limit=None, exclude_ids=(), clear_retry=True):
    """Reserve due rows in queue order and return opaque (id, lease token) pairs."""
    now = now or timezone.now()
    status = queryset.model.Status
    due = queryset.filter(
        Q(status=status.PENDING)
        | Q(status=status.FAILED, next_attempt_at__lte=now)
        | Q(status=status.CLAIMED, claim_expires_at__lte=now)
    ).exclude(pk__in=exclude_ids)
    locked = due.select_for_update(skip_locked=connection.features.has_select_for_update_skip_locked)
    size = delivery_batch_size()
    if limit is not None:
        size = min(size, limit)

    claims = []
    for row in list(locked[:size]):
        row.status = status.CLAIMED
        row.lease_token = uuid4()
        row.claimed_at = now
        row.claim_expires_at = now + timedelta(seconds=lease_seconds)
        row.attempt_count += 1
        row.error_code = ""
        fields = [
            "status", "lease_token", "claimed_at", "claim_expires_at",
            "attempt_count", "error_code", "updated_at",
        ]
        if clear_retry:
            row.next_attempt_at = None
            fields.append("next_attempt_at")
        row.save(update_fields=fields)
        claims.append((row.pk, row.lease_token))
    return claims


def owned_delivery(model, delivery_id, token):
    """Build a fresh ownership predicate for each read and each final write."""
    return model.objects.filter(
        pk=delivery_id,
        status=model.Status.CLAIMED,
        lease_token=token,
        claim_expires_at__gt=timezone.now(),
    )


@transaction.atomic
def finish_delivery(model, delivery_id, token, *, status, error_code="", next_attempt_at=None, **fields):
    """Release the lease only when its owner and expiry still match in the UPDATE."""
    return owned_delivery(model, delivery_id, token).update(
        status=status,
        error_code=error_code,
        lease_token=None,
        claim_expires_at=None,
        next_attempt_at=next_attempt_at,
        **fields,
    ) == 1
