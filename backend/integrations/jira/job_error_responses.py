"""Sanitized HTTP responses for DCC preview failures."""

from awcenter.api_errors import error_response


def unexpected_capture_response(logger, error):
    """Log an unexpected capture failure and return a safe response."""

    logger.error("DCC preview capture failed failure_type=%s", type(error).__name__)
    return error_response(
        "The DCC source could not be previewed.", code="DCC_CAPTURE_FAILED",
        response_status=502,
    )


def snapshot_error_response(error):
    """Map a safe snapshot failure to its intended HTTP status."""

    return error_response(
        str(error), code=error.code, response_status=error.response_status
    )
