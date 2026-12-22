import hashlib
import hmac
import json
from datetime import timedelta

from cryptography.fernet import InvalidToken
from django.conf import settings
from projects import configuration as project_configuration
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from integrations.credential_keys import credential_cipher, decode_master_key
from orgs.access_policy import authorized_project_ids
from orgs.models import Project, ProjectRoleAssignment

from .models import PersonalIntegrationConnection


PROVIDERS = {
    "ai-chat": "AI_API_URL",
    "teamcenter": "TEAMCENTER_BASE_URL",
    "docproof": "DOCPROOF_URL",
    "numarator": "NUMARATOR_BASE_URL",
}
State = PersonalIntegrationConnection.State
CIPHERTEXT_PREFIX = "derived-v1:"


class ConnectionsError(RuntimeError):
    def __init__(self, detail, code, status=409, **extra):
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.status = status
        self.extra = extra


def provider_origin(provider):
    return str(getattr(settings, PROVIDERS[provider], None) or "").strip().rstrip("/")


def provider_configured(provider):
    if provider == "teamcenter":
        from integrations.teamcenter.config import integration_status

        return integration_status()["configured"]
    if provider == "ai-chat":
        from integrations.ai.config import configuration_status

        return configuration_status() == "configured"
    return bool(
        provider_origin(provider)
        and (provider != "numarator" or project_configuration.numarator_project_formats())
    )


def can_connect(owner, provider):
    if not owner.is_active or not provider_configured(provider):
        return False
    if provider in {"ai-chat", "teamcenter"}:
        return True
    project_ids = authorized_project_ids(
        owner, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.EDITOR,
    )
    projects = Project.objects.filter(enabled=True, pk__in=project_ids)
    if provider == "numarator":
        formats = project_configuration.numarator_project_formats()
        return projects.filter(slug__in=formats).exists()
    return projects.exists()


def _cipher(provider):
    try:
        return credential_cipher(provider)
    except ValueError:
        raise _storage_unavailable() from None


def seal_credential(owner, provider, credential):
    payload = json.dumps([str(owner.pk), provider, provider_origin(provider), credential])
    return CIPHERTEXT_PREFIX + _cipher(provider).encrypt(payload.encode()).decode("ascii")


def _unseal(record):
    cipher = _cipher(record.provider)
    if not record.ciphertext.startswith(CIPHERTEXT_PREFIX):
        # Older records cannot be opened with the derived key. Let their owner reconnect.
        raise _required()
    try:
        owner_id, provider, origin, credential = json.loads(
            cipher.decrypt(record.ciphertext.removeprefix(CIPHERTEXT_PREFIX).encode("ascii"))
        )
        if (
            (owner_id, provider, origin)
            != (str(record.owner_id), record.provider, provider_origin(record.provider))
            or not isinstance(credential, str)
            or not credential
        ):
            raise ValueError
        return credential
    except InvalidToken:
        raise _storage_unavailable() from None
    except (ValueError, TypeError, UnicodeError):
        raise _required() from None


def credential_fingerprint(owner, provider, credential):
    # Keep allocation identities stable across a reconnect after changing the encryption format.
    try:
        master = settings.INTEGRATION_CREDENTIAL_ENCRYPTION_KEY
        decode_master_key(master)
    except ValueError:
        raise _storage_unavailable() from None
    message = json.dumps([str(owner.pk), provider, provider_origin(provider), credential]).encode()
    return "v2:" + hmac.new(master.encode("ascii"), message, hashlib.sha256).hexdigest()[:13]


def _required():
    return ConnectionsError("Connect this integration before continuing.", "INTEGRATION_CONNECTION_REQUIRED")


def _storage_unavailable():
    return ConnectionsError(
        "Personal integration storage is unavailable.", "INTEGRATION_STORAGE_UNAVAILABLE", 503,
    )


def connection_changed():
    return ConnectionsError("The integration connection changed. Try again.", "INTEGRATION_CONNECTION_CHANGED")


def _records(owner, provider):
    return PersonalIntegrationConnection.objects.filter(owner_id=owner.pk, provider=provider)


def _cas(record):
    return PersonalIntegrationConnection.objects.filter(pk=record.pk, version=record.version, state=record.state)


def _clear(record):
    return _cas(record).update(
        state=State.DISCONNECTED, version=F("version") + 1, ciphertext="", expires_at=None,
    )


def _expired(record):
    return record.expires_at is not None and record.expires_at <= timezone.now()


def _terminal_check(record):
    from jobs.models import Job, JobStatus

    return record.provider == "numarator" and Job.objects.filter(
        owner_id=record.owner_id, kind="integrations.validate_numarator_connection",
        idempotency_key=f"numarator-connect:{record.version}",
        status__in=(JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.RECONCILIATION_REQUIRED, JobStatus.SUCCEEDED),
    ).exists()


def connection_status(owner, provider):
    record = _records(owner, provider).first()
    if record and record.state != State.DISCONNECTED:
        try:
            valid = (
                not _expired(record)
                and not (record.state == State.CHECKING and _terminal_check(record))
                and bool(_unseal(record))
            )
        except ConnectionsError as error:
            # A temporarily missing or mismatched key must not erase stored credentials.
            valid = error.code == "INTEGRATION_STORAGE_UNAVAILABLE"
        if not valid:
            _clear(record)
            record.refresh_from_db()
    return {"state": record.state if record else State.DISCONNECTED, "version": record.version if record else 0}


def _active_credential(owner, provider, *, fence=False, with_version=False):
    records = _records(owner, provider)
    # On SQLite acquire the writer lock before reading the credential snapshot.
    if fence and not records.filter(state=State.CONNECTED).update(version=F("version")):
        raise _required()
    if not get_user_model().objects.filter(pk=owner.pk, is_active=True).exists() or not can_connect(owner, provider):
        raise _required()
    record = records.first()
    if not record or record.state != State.CONNECTED or _expired(record):
        raise _required()
    credential = _unseal(record)
    return (credential, record.version) if with_version else credential


def require_credential(owner, provider, *, with_version=False):
    return _active_credential(owner, provider, with_version=with_version)


def fence_credential(owner, provider, *, with_version=False):
    """Obtain the same write fence used by disconnect inside an atomic operation."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Credential fencing requires an open transaction.")
    return _active_credential(owner, provider, fence=True, with_version=with_version)


def invalidate_credential(owner, provider, credential, *, version=None):
    records = _records(owner, provider).filter(state=State.CONNECTED)
    if version is not None:
        records = records.filter(version=version)
    record = records.first()
    if record:
        try:
            if hmac.compare_digest(_unseal(record), credential):
                _clear(record)
        except ConnectionsError:
            return


def clear_ephemeral_connection(owner):
    sessions = PersonalIntegrationConnection.objects.filter(owner=owner, provider__in=("docproof", "teamcenter"))
    sessions.exclude(state=State.DISCONNECTED).update(
        state=State.DISCONNECTED, version=F("version") + 1, ciphertext="", expires_at=None,
    )


def pending_credential(owner, provider, version):
    record = _records(owner, provider).filter(version=version, state=State.CHECKING).first()
    if not record or _expired(record) or not can_connect(owner, provider):
        raise _required()
    return _unseal(record)


def finish_validation(owner, provider, version, valid):
    rows = _records(owner, provider).filter(version=version, state=State.CHECKING)
    if valid:
        return bool(rows.filter(expires_at__gt=timezone.now()).update(
            state=State.CONNECTED,
            expires_at=timezone.now() + timedelta(hours=1) if provider in {"docproof", "teamcenter"} else None,
        ))
    return bool(rows.update(
        state=State.DISCONNECTED, version=F("version") + 1, ciphertext="", expires_at=None,
    ))


def start_validation(owner, provider, credential, *, enqueue=None):
    """Claim a validation version and enqueue asynchronous work in the same transaction."""
    if not can_connect(owner, provider):
        raise ConnectionsError("This integration is unavailable for this account.", "INTEGRATION_CONNECTION_FORBIDDEN", 403)
    # Expire a lost validation attempt before claiming the slot.
    connection_status(owner, provider)
    ciphertext = seal_credential(owner, provider, credential)
    record, _ = _records(owner, provider).get_or_create(owner=owner, provider=provider)
    version = record.version + 1
    with transaction.atomic():
        if record.state != State.DISCONNECTED or not _cas(record).update(
            state=State.CHECKING, version=version, ciphertext=ciphertext,
            expires_at=timezone.now() + timedelta(minutes=10),
        ):
            raise connection_changed()
        if enqueue is not None:
            enqueue(owner, version)
    return version


@transaction.atomic
def disconnect(owner, provider, *, confirm=False, version=None, before_clear=None):
    """Clear the connection under its write fence, including dependent cleanup."""
    records = _records(owner, provider).exclude(state=State.DISCONNECTED)
    if not records.update(version=F("version")):
        return
    record = records.get()
    if (version is not None or confirm) and version != record.version:
        raise connection_changed()
    if before_clear is not None and record.state == State.CONNECTED:
        try:
            fingerprint = credential_fingerprint(owner, provider, _unseal(record))
        except ConnectionsError:
            fingerprint = None
        if fingerprint:
            before_clear(owner, fingerprint, record.version)
    if not _clear(record):
        raise connection_changed()
