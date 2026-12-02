"""User decision operations for Action Center attention items."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import ActionCenterDecision

SNOOZE_DURATION = timedelta(days=1)


def hidden_item_keys(user):
    """Read current decisions once before bounding each attention source."""

    return set(ActionCenterDecision.objects.filter(user=user).filter(
        Q(acknowledged_at__isnull=False) | Q(snoozed_until__gt=timezone.now())
    ).values_list("item_key", flat=True))


@transaction.atomic
def record_attention_decision(user, item_key, action):
    """Persist one bounded dismiss or 24-hour snooze decision."""

    now = timezone.now()
    values = decision_values(action, now)
    decision, _ = ActionCenterDecision.objects.update_or_create(
        user=user,
        item_key=item_key,
        defaults=values,
    )
    return decision


def decision_values(action, now):
    """Return mutually exclusive terminal or temporary decision timestamps."""

    if action == "dismiss":
        return {"acknowledged_at": now, "snoozed_until": None}
    return {"acknowledged_at": None, "snoozed_until": now + SNOOZE_DURATION}
