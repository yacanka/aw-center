"""Full DOORS paths used for project destination authorization."""

import unicodedata

from django.core.exceptions import ValidationError


MAX_DOORS_PATH_LENGTH = 1024


def validate_doors_module_path(value):
    validate_doors_folder_path(value)
    if value.count("/") < 2:
        raise ValidationError("Include the module name and its parent folder or project.")


def validate_doors_folder_path(value):
    """Accept an absolute, unambiguous folder path with exact segment spelling."""
    if not isinstance(value, str) or not value.startswith('/') or len(value) > MAX_DOORS_PATH_LENGTH:
        raise ValidationError("Enter an absolute DOORS path starting with /.")
    segments = value[1:].split('/')
    if any(not segment or segment != segment.strip() or segment in {'.', '..'} for segment in segments):
        raise ValidationError("Use a full DOORS path with non-empty folder and item names.")
    if any(character in '\\:*?"<>|' or unicodedata.category(character).startswith('C') for character in value):
        raise ValidationError("The DOORS path contains an unsupported character.")
