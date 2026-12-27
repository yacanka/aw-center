from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.utils.text import capfirst
from rest_framework.exceptions import APIException
from simple_history.admin import SimpleHistoryAdmin

from .models import (
    CertificationTargetRevision,
    ComplianceDocument,
    CoverPage,
    CoverPageNumberAllocation,
    DocumentPurgeAudit,
    ImportAudit,
    WorkflowEvent,
)
from .purging import purge_document


class ReadOnlyAdminMixin:
    """Expose audit evidence without allowing history rewrites in admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ImmutableEvidenceAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    """Expose audit evidence without allowing history rewrites in admin."""


class ImmutableHistoryAdmin(ReadOnlyAdminMixin, SimpleHistoryAdmin):
    """Expose historical state while preserving versioned domain mutations."""


@admin.register(ComplianceDocument)
class ComplianceDocumentAdmin(ImmutableHistoryAdmin):
    """Allow superusers to purge documents through a fenced path."""

    actions = None

    def has_delete_permission(self, request, obj=None):
        return bool(
            request.user.is_active
            and request.user.is_staff
            and request.user.is_superuser
        )

    def get_deleted_objects(self, objs, request):
        deleted_objects, model_count, perms_needed, protected = super().get_deleted_objects(
            objs, request
        )
        allocation_label = CoverPageNumberAllocation._meta.verbose_name
        allocation_prefix = f"{capfirst(allocation_label)}:"
        # Only completed allocations can be detached while preserving the number.
        if CoverPageNumberAllocation.objects.filter(document__in=objs).exclude(
            status=CoverPageNumberAllocation.Status.COMPLETED,
        ).exists():
            return deleted_objects, model_count, perms_needed, protected
        protected = [
            related
            for related in protected
            if not str(related).startswith(allocation_prefix)
        ]
        perms_needed.discard(allocation_label)
        return deleted_objects, model_count, perms_needed, protected

    def delete_model(self, request, obj):
        if request.POST.get("post") != "yes" or request.POST.get("version") != str(obj.version):
            raise PermissionDenied("Reopen the confirmation for the current document version.")
        try:
            purge_document(
                project=obj.project,
                document_id=obj.pk,
                expected_version=obj.version,
                operator=request.user,
                reason="Deleted through Django admin.",
            )
        except APIException as error:
            raise PermissionDenied(str(error)) from error


@admin.register(CertificationTargetRevision)
class CertificationTargetRevisionAdmin(ImmutableEvidenceAdmin):
    list_display = ("project", "version", "tc_date", "stc_date", "actor_username", "created_at")
    ordering = ("-created_at",)
    list_select_related = ("project",)


admin.site.register(CoverPage, ImmutableHistoryAdmin)
admin.site.register(CoverPageNumberAllocation, ImmutableEvidenceAdmin)
admin.site.register(WorkflowEvent, ImmutableEvidenceAdmin)
admin.site.register(ImportAudit, ImmutableEvidenceAdmin)
admin.site.register(DocumentPurgeAudit, ImmutableEvidenceAdmin)
