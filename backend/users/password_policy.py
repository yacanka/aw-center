"""Shared acceptance boundary for passwords submitted through browser forms."""

from rest_framework import serializers

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


def new_password_field() -> serializers.CharField:
    """Self-service passwords use length only. Preserve the exact value accepted by login."""
    return serializers.CharField(
        min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH,
        write_only=True, trim_whitespace=False,
    )
