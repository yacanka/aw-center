"""Project-authorized personal document subscriptions and their revision snapshots."""

from django.db.models import F

from orgs.access_policy import authorized_project_ids
from orgs.models import ProjectRoleAssignment
from users.dashboard_role import DASHBOARD_USER_GROUP

from .models import DocumentFollow


def active_follows(user):
    if not user.is_active:
        return DocumentFollow.objects.none()
    project_ids = authorized_project_ids(
        user, ProjectRoleAssignment.Domain.COMPLIANCE, ProjectRoleAssignment.Role.VIEWER,
    )
    return DocumentFollow.objects.filter(
        user=user, document__project_id__in=project_ids,
        document__cover_page__project_id=F("document__project_id"),
    ).exclude(user__groups__name=DASHBOARD_USER_GROUP).select_related("document__project", "document__cover_page")
