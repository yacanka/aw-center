"""Explicit application grants for JIRA tests."""

from django.contrib.auth.models import Permission


def grant_jira(user, *tools):
    for tool in tools:
        codename = "publish_jira_minutes" if tool == "publish" else f"use_jira_{tool}"
        user.user_permissions.add(Permission.objects.get(content_type__app_label="integrations", codename=codename))
    return type(user).objects.get(pk=user.pk)
