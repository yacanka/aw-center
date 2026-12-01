"""Durable, deterministic compliance notification delivery."""

import hashlib
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from orgs.models import Person
from integrations.mail import MailUnavailable, send_html_email

from .reset_guard import lock_reset_state
from .models import ComplianceDocument, NotificationLog, NotificationPolicy, TrackingProfile


LOGGER = logging.getLogger(__name__)
SUPPORTED_EVENTS = frozenset(("overdue", "due_soon", "revision_available"))
DUE_SOON_DAYS = 7


def scan_notifications(*, project_slug=None):
    """Materialize active events, then claim and deliver a bounded batch."""

    with lock_reset_state() as state:
        if state and state.active:
            return {"processed": 0, "materialized": 0, "sent": 0, "failed": 0, "cancelled": 0}
        materialized, cancelled, claims = _prepare_scan(project_slug)

    sent = failed = 0
    attempted = set()
    for index in range(max(int(settings.COMPDOC_NOTIFICATION_BATCH_SIZE), 1)):
        if index:
            with lock_reset_state() as state:
                if state and state.active:
                    break
                claims = claim_notifications(project_slug=project_slug, limit=1, exclude_ids=attempted)
        if not claims:
            break
        log_id, lease_token = claims[0]
        attempted.add(log_id)
        if deliver_notification(log_id, lease_token):
            sent += 1
        elif NotificationLog.objects.filter(
            pk=log_id, status=NotificationLog.Status.CANCELLED,
        ).exists():
            cancelled += 1
        else:
            failed += 1
    return {
        "processed": materialized + sent + failed + cancelled,
        "materialized": materialized, "sent": sent, "failed": failed, "cancelled": cancelled,
    }


def _prepare_scan(project_slug):
    profiles = TrackingProfile.objects.filter(
        notification_enabled=True,
        document__is_archived=False,
        document__project__enabled=True,
    ).select_related("document", "document__project", "document__panel")
    if project_slug:
        profiles = profiles.filter(document__project__slug=project_slug)

    materialized = 0
    for profile in _notification_batches(profiles):
        materialized += materialize_profile_events(profile)
        TrackingProfile.objects.filter(pk=profile.pk).update(
            notification_checked_at=timezone.now()
        )

    cancelled = cancel_ineligible_notifications(project_slug=project_slug)
    return materialized, cancelled, claim_notifications(project_slug=project_slug, limit=1)


def _notification_batches(queryset):
    # Close each read cursor before starting a SQLite write transaction.
    last_id = None
    while True:
        page = queryset.order_by("pk")
        if last_id is not None:
            page = page.filter(pk__gt=last_id)
        batch = list(page[:100])
        if not batch:
            return
        yield from batch
        last_id = batch[-1].pk


def notification_event_key(profile, event_type, evidence):
    legacy_key = hashlib.sha256(f"{profile.pk}:{event_type}:{evidence}".encode()).hexdigest()
    if event_type != "revision_available":
        return legacy_key
    number = (profile.document.document_no or "").strip()
    return hashlib.sha256(f"{legacy_key}:{number}".encode()).hexdigest()


@transaction.atomic
def materialize_profile_events(profile, *, today=None):
    """Materialize current persisted evidence under the document write fence."""

    if not ComplianceDocument.objects.select_for_update().filter(
        pk=profile.document_id,
    ).first():
        return 0
    profile = TrackingProfile.objects.select_for_update(of=("self",)).select_related(
        "document", "document__project",
    ).filter(pk=profile.pk).first()
    if (
        profile is None
        or not profile.notification_enabled
        or profile.document.is_archived
        or not profile.document.project.enabled
    ):
        return 0

    policy = NotificationPolicy.objects.filter(
        project=profile.document.project,
        is_active=True,
    ).first()
    created = 0
    for event_type, evidence in detect_events(profile, today=today).items():
        if event_type not in set(profile.notification_events or []):
            continue
        if policy and not policy.event_rules.get(event_type, {}).get("enabled", True):
            continue
        event_key = notification_event_key(profile, event_type, evidence)
        message_id = f"<{event_key}@awcenter>"
        log, was_created = NotificationLog.objects.get_or_create(
            event_key=event_key,
            defaults={
                "profile": profile,
                "event_type": event_type,
                "message_id": message_id,
            },
        )
        if not was_created and log.status == NotificationLog.Status.CANCELLED:
            NotificationLog.objects.filter(
                pk=log.pk,
                status=NotificationLog.Status.CANCELLED,
            ).update(
                status=NotificationLog.Status.PENDING,
                error_code="",
                next_attempt_at=None,
            )
        created += int(was_created)
    return created


def detect_events(profile, *, today=None):
    document = profile.document
    current_day = today or timezone.localdate()
    events = {}
    target = document.current_target_date
    if document.status == "to_be_issued" and target and not document.release_date:
        remaining_days = (target - current_day).days
        if remaining_days < 0:
            events["overdue"] = target.isoformat()
        elif remaining_days <= DUE_SOON_DAYS:
            events["due_soon"] = target.isoformat()
    if profile.docproof_status == "revision_available" and profile.docproof_issue:
        events["revision_available"] = profile.docproof_issue
    return events


@transaction.atomic
def claim_notifications(*, now=None, project_slug=None, limit=None, exclude_ids=()):
    """Fence pending or expired claims and return opaque claim pairs."""

    current_time = now or timezone.now()
    queryset = NotificationLog.objects.filter(
        Q(status=NotificationLog.Status.PENDING)
        | Q(status=NotificationLog.Status.FAILED, next_attempt_at__lte=current_time)
        | Q(status=NotificationLog.Status.CLAIMED, claim_expires_at__lte=current_time)
    ).filter(
        profile__notification_enabled=True,
        profile__document__is_archived=False,
        profile__document__project__enabled=True,
    )
    if project_slug:
        queryset = queryset.filter(profile__document__project__slug=project_slug)
    queryset = queryset.order_by("created_at", "id")
    queryset = queryset.exclude(pk__in=exclude_ids)
    if connection.features.has_select_for_update_skip_locked:
        queryset = queryset.select_for_update(skip_locked=True)
    else:
        queryset = queryset.select_for_update()
    batch_size = max(int(settings.COMPDOC_NOTIFICATION_BATCH_SIZE), 1)
    if limit is not None:
        batch_size = min(batch_size, limit)
    logs = list(queryset[:batch_size])
    claimed = []
    for log in logs:
        token = uuid.uuid4()
        log.status = NotificationLog.Status.CLAIMED
        log.lease_token = token
        log.claimed_at = current_time
        log.claim_expires_at = current_time + timedelta(
            seconds=max(int(settings.COMPDOC_NOTIFICATION_LOCK_SECONDS), 30)
        )
        log.attempt_count += 1
        log.error_code = ""
        log.save(
            update_fields=(
                "status",
                "lease_token",
                "claimed_at",
                "claim_expires_at",
                "attempt_count",
                "error_code",
                "updated_at",
            )
        )
        claimed.append((log.pk, token))
    return claimed


def deliver_notification(log_id, lease_token):
    """Send one claimed message and complete it only while its fence is owned."""

    try:
        log = NotificationLog.objects.select_related(
            "profile__document__project",
            "profile__document__panel",
        ).get(
            pk=log_id, status=NotificationLog.Status.CLAIMED, lease_token=lease_token,
            claim_expires_at__gt=timezone.now(),
        )
        if not notification_is_enabled(log.profile, log.event_type, log.event_key):
            return _finish_cancelled(log_id, lease_token)
        recipients = resolve_recipients(log.profile)
        if not recipients:
            return _finish_failure(log_id, lease_token, "NO_RECIPIENTS")
        send_notification_email(log, recipients)
        return _finish_success(log_id, lease_token, len(recipients))
    except NotificationLog.DoesNotExist:
        return False
    except MailUnavailable:
        return _finish_failure(log_id, lease_token, "MAIL_TRANSPORT_UNAVAILABLE")
    except TimeoutError:
        LOGGER.warning("Compliance SMTP operation timed out.", extra={"notification_id": str(log_id)})
        return _finish_failure(log_id, lease_token, "MAIL_DELIVERY_TIMEOUT")
    except Exception:
        LOGGER.exception(
            "Compliance notification delivery failed.",
            extra={"notification_id": str(log_id)},
        )
        return _finish_failure(log_id, lease_token, "MAIL_DELIVERY_FAILED")


def resolve_recipients(profile):
    document = profile.document
    if not document.panel_id:
        return []
    people = Person.objects.filter(
        responsible_assignments__panel_id=document.panel_id,
    ).exclude(email="")
    if profile.responsible_mode == TrackingProfile.ResponsibleMode.CUSTOM:
        people = people.filter(pk__in=profile.responsible_people.values("pk"))
    return sorted(set(people.values_list("email", flat=True)))


def notification_is_enabled(profile, event_type, event_key=None):
    if (
        not profile.notification_enabled
        or profile.document.is_archived
        or not profile.document.project.enabled
        or event_type not in set(profile.notification_events or [])
    ):
        return False
    evidence = detect_events(profile).get(event_type)
    if evidence is None:
        return False
    if event_key:
        current_key = notification_event_key(profile, event_type, evidence)
        if current_key != event_key:
            return False
    policy = NotificationPolicy.objects.filter(
        project=profile.document.project,
        is_active=True,
    ).first()
    return not policy or policy.event_rules.get(event_type, {}).get("enabled", True)


def cancel_ineligible_notifications(*, project_slug=None):
    current_time = timezone.now()
    claimable = Q(
        status__in=(NotificationLog.Status.PENDING, NotificationLog.Status.FAILED)
    ) | Q(
        status=NotificationLog.Status.CLAIMED,
        claim_expires_at__lte=current_time,
    )
    queryset = NotificationLog.objects.filter(claimable).select_related(
        "profile__document__project"
    )
    if project_slug:
        queryset = queryset.filter(profile__document__project__slug=project_slug)
    cancelled = 0
    for log in _notification_batches(queryset):
        if notification_is_enabled(log.profile, log.event_type, log.event_key):
            continue
        cancelled += NotificationLog.objects.filter(claimable, pk=log.pk).update(
            status=NotificationLog.Status.CANCELLED,
            error_code="NOTIFICATION_DISABLED",
            lease_token=None,
            claim_expires_at=None,
            next_attempt_at=None,
        )
    return cancelled


def send_notification_email(log, recipients):
    document = log.profile.document
    safe_document_name = " ".join(str(document.document_name).splitlines()).strip()
    context = {
        "document": document,
        "event_type": log.event_type,
        "project": document.project,
    }
    body = render_to_string("compliance/compdoc_notification.html", context)
    send_html_email(
        f"AW Center compliance alert: {safe_document_name}",
        body,
        recipients,
        message_id=log.message_id,
    )


@transaction.atomic
def _finish_success(log_id, lease_token, recipient_count):
    updated = NotificationLog.objects.filter(
        pk=log_id,
        status=NotificationLog.Status.CLAIMED,
        lease_token=lease_token,
        claim_expires_at__gt=timezone.now(),
    ).update(
        status=NotificationLog.Status.SENT,
        recipient_count=recipient_count,
        error_code="",
        lease_token=None,
        claim_expires_at=None,
        next_attempt_at=None,
        sent_at=timezone.now(),
    )
    return updated == 1


@transaction.atomic
def _finish_failure(log_id, lease_token, error_code):
    NotificationLog.objects.filter(
        pk=log_id,
        status=NotificationLog.Status.CLAIMED,
        lease_token=lease_token,
        claim_expires_at__gt=timezone.now(),
    ).update(
        status=NotificationLog.Status.FAILED,
        error_code=error_code,
        lease_token=None,
        claim_expires_at=None,
        next_attempt_at=timezone.now()
        + timedelta(seconds=max(int(settings.COMPDOC_NOTIFICATION_RETRY_SECONDS), 30)),
    )
    return False


@transaction.atomic
def _finish_cancelled(log_id, lease_token):
    NotificationLog.objects.filter(
        pk=log_id,
        status=NotificationLog.Status.CLAIMED,
        lease_token=lease_token,
        claim_expires_at__gt=timezone.now(),
    ).update(
        status=NotificationLog.Status.CANCELLED,
        error_code="NOTIFICATION_DISABLED",
        lease_token=None,
        claim_expires_at=None,
        next_attempt_at=None,
    )
    return False
