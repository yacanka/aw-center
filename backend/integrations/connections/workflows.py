"""Coordinate personal connection state with each provider's validation and cleanup."""

from functools import partial

from integrations import docproof
from integrations.teamcenter import services as teamcenter
from integrations.numarator import connection as numarator

from . import ai_chat, service


def connect(owner, provider, credential):
    if provider == "numarator":
        service.start_validation(owner, provider, credential, enqueue=numarator.enqueue_validation)
    else:
        version = service.start_validation(owner, provider, credential)
        try:
            ciphertext = None
            if provider == "docproof":
                member = docproof.validate_connection(credential)
                ciphertext = service.seal_credential(owner, provider, credential, docproof_user=member)
            else:
                validator = {"ai-chat": ai_chat.validate_connection, "teamcenter": teamcenter.validate_connection}
                validator[provider](credential)
            if not service.finish_validation(owner, provider, version, True, validated_ciphertext=ciphertext):
                raise service.connection_changed()
        except Exception:
            service.finish_validation(owner, provider, version, False)
            raise
    return service.connection_status(owner, provider)


def _disconnect_numarator(owner, fingerprint, version, *, confirm):
    count = numarator.open_allocations(owner, fingerprint)
    if count and not confirm:
        raise service.ConnectionsError(
            "Open allocations will need this same key or reconciliation after disconnecting.",
            "NUMARATOR_OPEN_ALLOCATIONS",
            open_allocations=count, connection_version=version,
        )
    numarator.stop_queued_work(owner, fingerprint)


def disconnect(owner, provider, *, confirm=False, version=None):
    before_clear = partial(_disconnect_numarator, confirm=confirm) if provider == "numarator" else None
    service.disconnect(owner, provider, confirm=confirm, version=version, before_clear=before_clear)
