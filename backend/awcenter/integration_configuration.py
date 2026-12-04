"""Integration configuration shared by Django and its worker commands."""

from django.conf import settings


def has_doors_target() -> bool:
    return bool(settings.DOORS_EXECUTABLE or settings.DOORS_DATABASE)
