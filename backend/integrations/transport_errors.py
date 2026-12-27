"""Public read and connection failures for integrations. Never include provider text."""

from json import JSONDecodeError

from requests import exceptions


def http_failure(provider: str, status: int | None) -> tuple[str, str] | None:
    """Return safe detail and code for shared HTTP statuses. Providers handle access errors."""
    prefix = provider.upper()
    if status in (400, 422):
        return f"{provider} rejected the submitted request.", f"{prefix}_REQUEST_REJECTED"
    if status in (408, 504):
        return f"The request to {provider} timed out.", f"{prefix}_TIMEOUT"
    if status == 429:
        return f"{provider} received too many requests in a short time.", f"{prefix}_RATE_LIMITED"
    if isinstance(status, int) and 500 <= status < 600:
        return f"The {provider} service could not complete the request.", f"{prefix}_SERVICE_UNAVAILABLE"
    return None


def transport_failure(provider: str, error: BaseException) -> tuple[str, str] | None:
    """Classify typed failures only. The caller supplies a trusted service name."""
    prefix = provider.upper()
    if isinstance(error, exceptions.HTTPError):
        return http_failure(provider, getattr(error.response, "status_code", None))
    if isinstance(error, exceptions.SSLError):
        return f"AW Center could not establish a secure connection to {provider}.", f"{prefix}_TLS_FAILED"
    if isinstance(error, exceptions.ConnectTimeout):
        return f"The connection to {provider} timed out.", f"{prefix}_TIMEOUT"
    if isinstance(error, (exceptions.Timeout, TimeoutError)):
        return f"{provider} did not respond in time.", f"{prefix}_TIMEOUT"
    if isinstance(error, (exceptions.ConnectionError, ConnectionError)):
        return f"AW Center could not connect to {provider}.", f"{prefix}_CONNECTION_FAILED"
    if isinstance(error, exceptions.ChunkedEncodingError):
        return f"The response from {provider} was interrupted.", f"{prefix}_CONNECTION_FAILED"
    if isinstance(error, (exceptions.ContentDecodingError, exceptions.JSONDecodeError, JSONDecodeError)):
        return f"AW Center could not read the response from {provider}.", f"{prefix}_INVALID_RESPONSE"
    if isinstance(error, exceptions.TooManyRedirects):
        return f"{provider} kept redirecting the request.", f"{prefix}_INVALID_RESPONSE"
    return None
