"""Connect the shared AI client to personal AI Chat credentials."""

from contextlib import contextmanager

from integrations.ai import client
from integrations.ai.config import resolve_configuration
from integrations.ai.contracts import AIRequestPolicy, AIServiceError, ChatMessage

from . import service


@contextmanager
def owner_configuration(owner):
    """Resolve and, if rejected upstream, invalidate this owner's credential."""
    try:
        token, version = service.require_credential(owner, "ai-chat", with_version=True)
    except service.ConnectionsError as error:
        raise AIServiceError(error.detail, error.code, error.status) from None
    try:
        yield resolve_configuration(token)
    except AIServiceError as error:
        if error.code == "AI_AUTH_REJECTED":
            service.invalidate_credential(owner, "ai-chat", token, version=version)
            raise AIServiceError("Reconnect AI Chat to continue.", "INTEGRATION_CONNECTION_REQUIRED", 409) from None
        raise


def validate_connection(credential: str) -> None:
    """Validate one token with a bounded request containing no application data."""
    try:
        client.complete_text(
            [ChatMessage("user", "Reply with OK only.")],
            policy=AIRequestPolicy("connection-check", 2048, 64 * 1024, 3, 6),
            configuration=resolve_configuration(credential),
            accept_plain_text=lambda text: text.strip() == "OK",
        )
    except AIServiceError as error:
        if error.code == "AI_AUTH_REJECTED":
            raise service.ConnectionsError("AI Chat rejected the token.", "INTEGRATION_CREDENTIAL_INVALID", 400) from None
        raise service.ConnectionsError(error.detail, error.code, error.response_status) from None
