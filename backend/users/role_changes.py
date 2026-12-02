"""Concurrency and permission-impact information for shared role administration."""

import hashlib
import json

from django.contrib.auth.models import Group
from django.db.models import Count, F
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, PermissionDenied

from .dashboard_role import DASHBOARD_USER_GROUP


class RoleVersionConflict(APIException):
    status_code = 409
    default_code = "VERSION_CONFLICT"
    default_detail = "The role changed. Reopen its current permissions before saving."


def role_version(group):
    permissions = sorted(permission.pk for permission in group.permissions.all())
    state = json.dumps([group.pk, group.name, permissions], separators=(",", ":"))
    return hashlib.sha256(state.encode()).hexdigest()


def role_impact(group):
    members = group.user_set.all()
    # Count distinct members for each permission also inherited via a different group.
    others = Group.objects.exclude(pk=group.pk).filter(user__in=members).order_by()
    inherited = others.values("permissions").annotate(count=Count("user", distinct=True))
    return {
        "member_count": members.count(),
        "other_role_members": {str(row["permissions"]): row["count"] for row in inherited if row["permissions"]},
    }


def role_for_write(pk, version):
    # Acquire the database write lock before reading the version, also on SQLite.
    Group.objects.filter(pk=pk).update(name=F("name"))
    group = get_object_or_404(Group.objects.prefetch_related("permissions__content_type"), pk=pk)
    if group.name == DASHBOARD_USER_GROUP:
        raise PermissionDenied("The built-in Dashboard User role cannot be changed or deleted.")
    if version != role_version(group):
        raise RoleVersionConflict()
    return group
