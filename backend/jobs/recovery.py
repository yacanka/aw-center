from awcenter.error_guidance import guidance_for


def recovery_hint(error_code):
    """Use the same public recovery advice as the HTTP error envelope."""

    return guidance_for(error_code, 400).recovery_hint
