from django import forms
from django.contrib import admin
from django.db import transaction
from django.db.models import Q

from .models import (
    DoorsExportTarget,
    Panel,
    PanelAtaChapter,
    Person,
    Project,
    ProjectRoleAssignment,
    ResponsibleAssignment,
    normalize_panel_name,
    pending_numbering_uses,
)



class GlobalProjectRoleAdminMixin:
    """Restrict project and role administration to the explicit global grant."""

    @staticmethod
    def _can_manage(request):
        return bool(
            request.user.is_active
            and request.user.is_staff
            and (
                request.user.is_superuser
                or request.user.has_perm("orgs.manage_project_roles")
            )
        )

    def has_module_permission(self, request):
        return self._can_manage(request)

    def has_view_permission(self, request, obj=None):
        return self._can_manage(request)

    def has_add_permission(self, request):
        return self._can_manage(request)

    def has_change_permission(self, request, obj=None):
        return self._can_manage(request)

    def has_delete_permission(self, request, obj=None):
        return self._can_manage(request)


@admin.register(Project)
class ProjectAdmin(GlobalProjectRoleAdminMixin, admin.ModelAdmin):
    """All project changes go through the versioned management service."""

    list_display = ("name", "slug", "enabled")
    list_filter = ("enabled",)
    search_fields = ("name", "slug")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DoorsExportTarget)
class DoorsExportTargetAdmin(GlobalProjectRoleAdminMixin, admin.ModelAdmin):
    list_display = ("project", "database_id", "folder_path")
    list_filter = ("project",)
    search_fields = ("database_id", "folder_path", "project__name")

    @staticmethod
    def _can_manage(request):
        return bool(request.user.is_active and request.user.is_staff and request.user.is_superuser)


class ProjectRoleAssignmentForm(forms.ModelForm):
    class Meta:
        model = ProjectRoleAssignment
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = Q(enabled=True, module_links__isnull=False)
        if self.instance.pk:
            choices |= Q(pk=self.instance.project_id)
        self.fields["project"].queryset = Project.objects.filter(choices).distinct()


@admin.register(ProjectRoleAssignment)
class ProjectRoleAssignmentAdmin(GlobalProjectRoleAdminMixin, admin.ModelAdmin):
    form = ProjectRoleAssignmentForm
    list_display = ("project", "domain", "role", "user", "group")
    list_filter = ("project", "domain", "role")
    autocomplete_fields = ("user", "group")


class PanelForm(forms.ModelForm):
    def clean(self):
        values = super().clean()
        name = values.get("name")
        project_id = self.instance.project_id or getattr(values.get("project"), "pk", None)
        if name and project_id and Panel.objects.filter(
            project_id=project_id, name_key=normalize_panel_name(name),
        ).exclude(pk=self.instance.pk).exists():
            self.add_error("name", "A panel with this name already exists in the project.")
        return values


class CatalogAdmin(GlobalProjectRoleAdminMixin, admin.ModelAdmin):
    def get_deleted_objects(self, objs, request):
        deleted, counts, permissions, protected = super().get_deleted_objects(objs, request)
        for obj in objs:
            if isinstance(obj, Panel):
                if pending_numbering_uses(obj.project, obj.pk, legacy_id=obj.pk):
                    protected.append(f"Pending number allocation for {obj}")
                    continue
                chapters = obj.ata_chapters.all()
            else:
                chapters = [obj]
            for chapter in chapters:
                if pending_numbering_uses(chapter.project, chapter.panel_id, ata=chapter.ata, legacy_id=chapter.legacy_panel_id):
                    protected.append(f"Pending number allocation for {chapter}")
        return deleted, counts, permissions, protected


@admin.register(Panel)
class PanelAdmin(CatalogAdmin):
    form = PanelForm
    list_display = ("name", "project", "discipline")
    list_filter = ("project",)
    exclude = ("ata",)

    def get_readonly_fields(self, request, obj=None):
        return ("project",) if obj else ()


@admin.register(PanelAtaChapter)
class PanelAtaChapterAdmin(CatalogAdmin):
    list_display = ("ata", "panel", "project", "discipline")
    list_filter = ("project",)

    def get_readonly_fields(self, request, obj=None):
        return ("panel", "project", "ata") if obj else ()

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        for chapter in queryset:
            chapter.delete()


class ContactReadOnlyAdmin(GlobalProjectRoleAdminMixin, admin.ModelAdmin):
    """All writes use the versioned contact administration paths."""

    def has_change_permission(self, request, obj=None):
        return False

    has_add_permission = has_change_permission
    has_delete_permission = has_change_permission


admin.site.register(Person, ContactReadOnlyAdmin)
admin.site.register(ResponsibleAssignment, ContactReadOnlyAdmin)
