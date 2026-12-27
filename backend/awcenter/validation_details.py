"""Turn public serializer errors into readable field and row descriptions."""

import re
from itertools import islice

from rest_framework.exceptions import ErrorDetail


_LABELS = {
    "username": "Registration number",
    "document_no": "Document number",
    "document_name": "Document name",
    "job_id": "Selected job",
    "new_password": "New password",
    "old_password": "Current password",
    "non_field_errors": "",
    "__all__": "",
    "detail": "",
}
_SAFE_MESSAGES = {
    # DRF's default strings interpolate the submitted choice or database key.
    "invalid_choice": "Choose one of the available options.",
    "does_not_exist": "The selected item is no longer available.",
    "incorrect_type": "Select an item from the list.",
    "not_a_list": "Provide a list of items.",
    "not_a_dict": "Provide the fields for a single item.",
}


def public_validation_errors(value):
    """Keep the original field structure without reflecting rejected identifiers."""

    if isinstance(value, ErrorDetail) and value.code in _SAFE_MESSAGES:
        return ErrorDetail(_SAFE_MESSAGES[value.code], code=value.code)
    if isinstance(value, dict):
        return {key: public_validation_errors(item) for key, item in value.items()}
    if isinstance(value, list):
        return [public_validation_errors(item) for item in value]
    return value


def _label(key):
    if isinstance(key, int) or (isinstance(key, str) and key.isdecimal() and len(key) <= 8):
        return f"Row {int(key) + 1}"
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,63}", key):
        return ""
    return _LABELS.get(key, key.replace("_", " ").capitalize())


def _describe(value, path=()):
    if isinstance(value, dict):
        for key, item in value.items():
            label = _label(key)
            yield from _describe(item, (*path, label) if label else path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            nested = isinstance(item, (dict, list))
            yield from _describe(item, (*path, _label(index)) if nested else path)
    elif isinstance(value, str) and value.strip():
        label = " · ".join(path)
        message = value.strip()
        if label and message in ("Required.", "This field is required.", "This field may not be blank."):
            yield f"{label} is required."
        else:
            yield f"{label} — {message}" if label else message


def validation_detail(errors):
    """Bound the summary for a toast while leaving all field errors available to forms."""

    messages = list(islice(_describe(errors), 6))
    if len(messages) > 5:
        messages[-1] = "Additional fields also need correction."
    summary = " ".join(messages)
    return summary if len(summary) <= 600 else summary[:599] + "…"
