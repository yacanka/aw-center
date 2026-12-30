"""Read-only contacts projection and versioned global administration."""
from collections import defaultdict

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response

from .access_policy import authorized_project_ids, enabled_for_module
from .mail_templates import default_mail_config, validate_mail_config
from .models import (
    COMPLIANCE_PERMISSIONS, ContactChange, Person, ProjectMailSettings,
    ProjectRoleAssignment, ResponsibleAssignment, revoke_personal_access,
)


class ContactConflict(APIException):
    status_code = 409
    default_code = "VERSION_CONFLICT"
    default_detail = "The record changed. Refresh the page and review the current settings."


def check_version(actual, value):
    expected = serializers.IntegerField(min_value=0).run_validation(value)
    if expected != actual:
        raise ContactConflict()


def access_admin(user):
    return user.is_active and (
        user.is_superuser or (user.is_staff and user.has_perm("orgs.manage_project_roles"))
    )


def admin_project(user, slug):
    if not access_admin(user):
        raise PermissionDenied()
    return get_object_or_404(enabled_for_module("organization"), slug=slug)


def record(project, actor, action, **details):
    ContactChange.objects.create(project=project, actor=actor, action=action, details=details)


@api_view(["GET"])
def directory(request):
    """Contacts do not confer access to the document catalog or the global people list."""
    user = request.user
    admin = access_admin(user)
    managers = set(authorized_project_ids(user, "organization", "manager"))
    people = admin or user.has_perm("orgs.manage_people_directory")
    projects = enabled_for_module("organization").prefetch_related("module_links")
    options = []
    for project in projects:
        manage = admin or project.pk in managers
        options.append({
            "slug": project.slug, "name": project.name, "can_manage": manage,
            "can_manage_people": manage and people, "can_manage_access": admin,
            "can_import_panels": manage and any(link.domain == "office" for link in project.module_links.all()),
        })
    assignments = ResponsibleAssignment.objects.filter(project__in=projects).select_related(
        "person", "project", "panel", "ata_chapter",
    )
    return Response({
        "can_manage": admin or bool(managers), "projects": options,
        "results": [{
            "id": row.pk, "project": row.project.slug, "project_name": row.project.name,
            "panel": row.panel_id, "panel_name": row.panel.name if row.panel_id else "",
            "panel_ata": row.ata_chapter.ata if row.ata_chapter_id else "",
            "ata_chapter": row.ata_chapter_id, "name": row.person.name, "email": row.person.email,
            "responsibility_role": row.responsibility_role,
        } for row in assignments],
    })


def _preview(person):
    projects = {row.project_id: row.project for row in person.responsible_assignments.select_related("project")}
    personal, inherited = defaultdict(set), defaultdict(set)
    if person.user_id:
        grants = ProjectRoleAssignment.objects.filter(project_id__in=projects, domain="compliance")
        for grant in grants.filter(user_id=person.user_id):
            personal[grant.project_id].update(grant.permissions)
        for grant in grants.filter(group__user=person.user_id):
            inherited[grant.project_id].update(grant.permissions)
    return {"projects": [{
        "slug": p.slug, "name": p.name, "personal": sorted(personal[p.pk]), "group": sorted(inherited[p.pk]),
    } for p in projects.values()]}


class LinkInput(serializers.Serializer):
    user_id = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True), allow_null=True,
    )
    version = serializers.IntegerField(min_value=1)
    reviewed_projects = serializers.ListField(child=serializers.DictField(), required=False)


@api_view(["GET", "POST"])
def account(request, project_slug, pk):
    project = admin_project(request.user, project_slug)
    if request.method == "GET":
        return Response(_preview(get_object_or_404(Person, pk=pk)))
    data = LinkInput(data=request.data)
    data.is_valid(raise_exception=True)
    user = data.validated_data["user_id"]
    try:
        with transaction.atomic():
            person = get_object_or_404(Person.objects.select_for_update(), pk=pk)
            check_version(person.version, data.validated_data["version"])
            if person.user_id != (user.pk if user else None):
                old_id = person.user_id
                # Assignment and grant edits do not change the person's own version.
                if old_id and data.validated_data.get("reviewed_projects") != _preview(person)["projects"]:
                    raise ContactConflict("Project access changed. Review the affected projects again.")
                affected = list(person.responsible_assignments.order_by().values_list("project_id", flat=True).distinct())
                person.user = user
                person.version += 1
                person.save(update_fields=["user", "version"])
                revoke_personal_access(affected, old_id)
                record(project, request.user, "account_changed", person=person.pk, old_user=old_id,
                       user=person.user_id, projects=sorted(set(affected)))
    except IntegrityError as error:
        raise ContactConflict("This account is already linked to another person.") from error
    return Response({"user_id": person.user_id, "username": user.username if user else "",
                     "version": person.version})


def _matrix(project):
    users = get_user_model().objects.filter(is_active=True).order_by("username")
    grants = list(ProjectRoleAssignment.objects.filter(project=project, domain="compliance"))
    group_permissions = {row.group_id: row.permissions for row in grants if row.group_id}
    inherited = defaultdict(set)
    for group_id, user_id in Group.objects.filter(pk__in=group_permissions).values_list("id", "user__id"):
        if user_id:
            inherited[user_id].update(group_permissions[group_id])
    automatic = project.contact_assignments.filter(person__user__is_active=True).order_by()
    return {
        "users": [{"id": row.pk, "username": row.username, "name": row.get_full_name()} for row in users],
        "groups": list(Group.objects.order_by("name").values("id", "name")),
        "grants": [{"user_id": row.user_id, "group_id": row.group_id,
                    "permissions": row.permissions, "version": row.version} for row in grants],
        "automatic": list(automatic.values_list("person__user_id", flat=True).distinct()),
        "inherited": {str(key): sorted(value) for key, value in inherited.items()},
    }


class GrantInput(serializers.Serializer):
    user_id = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True), allow_null=True, required=False,
    )
    group_id = serializers.PrimaryKeyRelatedField(queryset=Group.objects.all(), allow_null=True, required=False)
    permissions = serializers.ListField(child=serializers.ChoiceField(choices=COMPLIANCE_PERMISSIONS),
                                        max_length=len(COMPLIANCE_PERMISSIONS))
    version = serializers.IntegerField(min_value=0)

    def validate(self, attrs):
        if bool(attrs.get("user_id")) == bool(attrs.get("group_id")):
            raise serializers.ValidationError("Select one user or one group.")
        return attrs


@transaction.atomic
def _save_grant(project, actor, data):
    subject = {"user": data.get("user_id"), "group": data.get("group_id")}
    # Serialize first grants as well as updates and concurrent unlink operations.
    if subject["user"]:
        list(Person.objects.select_for_update().filter(user=subject["user"]))
    principal = subject["user"] or subject["group"]
    get_object_or_404(type(principal).objects.select_for_update(), pk=principal.pk)
    grants = ProjectRoleAssignment.objects.select_for_update().filter(project=project, domain="compliance")
    grant = grants.filter(**subject).order_by("pk").first()
    check_version(grant.version if grant else 0, data["version"])
    requested = set(data["permissions"])
    before = grant.permissions if grant else []
    if requested:
        if not grant:
            grant = ProjectRoleAssignment(project=project, domain="compliance", **subject)
        # A custom document grant never promotes someone to a status administrator.
        if grant.role != "manager" or requested != set(COMPLIANCE_PERMISSIONS):
            grant.role = "editor" if {"read", "edit", "add", "integrate"} <= requested else "viewer"
        grant.save(permissions=requested)
    elif grant:
        grant.delete()
    record(project, actor, "permissions_changed", user=getattr(subject["user"], "pk", None),
           group=getattr(subject["group"], "pk", None), before=before, after=sorted(requested))


@api_view(["GET", "PUT"])
def permissions(request, project_slug):
    project = admin_project(request.user, project_slug)
    if request.method == "PUT":
        data = GrantInput(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            _save_grant(project, request.user, data.validated_data)
        except IntegrityError as error:
            raise ContactConflict() from error
    return Response(_matrix(project))


@api_view(["GET", "PUT"])
def mail_settings(request, project_slug):
    project = admin_project(request.user, project_slug)
    if request.method == "GET":
        row = ProjectMailSettings.objects.filter(project=project).first()
        return Response({"config": row.config if row and row.config else default_mail_config(),
                         "version": row.version if row else 0})
    if not isinstance(request.data, dict):
        raise serializers.ValidationError("Provide the mail settings and version.")
    config = validate_mail_config(request.data.get("config"))
    try:
        with transaction.atomic():
            row = ProjectMailSettings.objects.select_for_update().filter(project=project).first()
            check_version(row.version if row else 0, request.data.get("version"))
            if not row:
                row = ProjectMailSettings(project=project, version=0)
            row.config = config
            row.version += 1
            row.save()
            record(project, request.user, "mail_settings_changed", version=row.version)
    except IntegrityError as error:
        raise ContactConflict() from error
    return Response({"config": config, "version": row.version})
