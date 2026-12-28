"""Canonical compliance-document aggregate and directly related evidence."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from simple_history.models import HistoricalRecords

from orgs.models import Panel, Project

from .identity import identity_value


class CertificationTargetRevision(models.Model):
    """Append-only snapshot of the project's certification dates and their editor."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="certification_target_revisions")
    version = models.PositiveIntegerField()
    tc_date = models.DateField(null=True, blank=True)
    stc_date = models.DateField(null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    actor_username = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["project", "version"], name="compliance_target_revision_unique"),
        ]


class DocumentStatus(models.Model):
    """Assignable vocabulary shared by users of one compliance project."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="compliance_statuses")
    value = models.CharField(max_length=128)
    label = models.CharField(max_length=128)
    publication_stage = models.CharField(max_length=12, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "value"], name="compliance_unique_project_status")]
        ordering = ["label", "value"]



class CoverPage(models.Model):
    """Canonical cover page shared by documents in one project."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="cover_pages",
    )
    number = models.CharField(max_length=32, blank=True, default="")
    number_key = models.CharField(max_length=96, blank=True, default="", editable=False)
    issue = models.CharField(max_length=255, null=True, blank=True)
    version = models.PositiveBigIntegerField(default=1)
    history = HistoricalRecords(excluded_fields=["number_key"])

    class Meta:
        ordering = ["project__name", "number"]
        indexes = [models.Index(fields=["project", "number_key"], name="compliance_cover_number_key")]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "number"],
                condition=~Q(number=""),
                name="compliance_unique_project_cover_page",
            )
        ]

    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is None or "number" in fields:
            self.number_key = identity_value(self.number)
            if fields is not None:
                kwargs["update_fields"] = set(fields) | {"number_key"}
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project.slug}: {self.number}"


class CoverPageNumberAllocation(models.Model):
    """Track one idempotent Numarator allocation through local document creation."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        ALLOCATED = "allocated", "Allocated"
        USE_PENDING = "use_pending", "Use pending"
        COMPLETED = "completed", "Completed"
        RECONCILIATION_REQUIRED = "reconciliation_required", "Reconciliation required"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.PROTECT,
        related_name="cover_page_number_allocations",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cover_page_number_allocations",
    )
    client_operation_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    document_snapshot = models.JSONField()
    format_code = models.CharField(max_length=100)
    context_data = models.JSONField(default=dict, blank=True)
    credential_fingerprint = models.CharField(max_length=16)
    status = models.CharField(
        max_length=32,
        choices=Status.choices,
        default=Status.REQUESTED,
        db_index=True,
    )
    remote_id = models.PositiveBigIntegerField(null=True, blank=True)
    remote_number = models.CharField(max_length=200, blank=True)
    remote_status = models.CharField(max_length=20, blank=True)
    remote_request_id = models.CharField(max_length=128, blank=True)
    cover_page = models.OneToOneField(
        CoverPage,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="number_allocation",
    )
    document = models.OneToOneField(
        "ComplianceDocument",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cover_page_number_allocation",
    )
    current_job = models.ForeignKey(
        "jobs.Job",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cover_page_number_allocations",
    )
    version = models.PositiveBigIntegerField(default=1)
    error_code = models.CharField(max_length=64, blank=True)
    error_detail = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "actor", "client_operation_id"],
                name="compliance_unique_cover_allocation_request",
            ),
        ]
        indexes = [models.Index(fields=["project", "status", "updated_at"])]


class ComplianceDocumentQuerySet(models.QuerySet):
    def bulk_create(self, objs, *args, **kwargs):
        documents = list(objs)
        for document in documents:
            document._set_identity_keys()
        return super().bulk_create(documents, *args, **kwargs)


class HistoricalArchiveFields(models.Model):
    """Keep pre-deletion-policy metadata exclusively on immutable history rows."""

    is_archived = models.BooleanField(default=False, db_index=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, db_constraint=False,
        on_delete=models.DO_NOTHING, related_name="+",
    )
    archive_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        abstract = True


class ComplianceDocument(models.Model):
    """Project-scoped compliance register document with optimistic versioning."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="compliance_documents",
    )
    panel = models.ForeignKey(
        Panel,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="compliance_documents",
    )
    cover_page = models.ForeignKey(
        CoverPage,
        on_delete=models.PROTECT,
        related_name="compliance_documents",
    )
    document_name = models.CharField(max_length=256)
    company = models.CharField(max_length=128, blank=True, default="")
    company_key = models.CharField(max_length=384, blank=True, default="", editable=False)
    signature_panel = models.JSONField(default=list, blank=True)
    document_no = models.CharField(max_length=64, null=True, blank=True)
    document_name_key = models.CharField(max_length=768, blank=True, default="", editable=False)
    document_no_key = models.CharField(max_length=192, blank=True, default="", editable=False)
    document_issue = models.CharField(max_length=255, null=True, blank=True)
    responsible = models.CharField(max_length=1024, null=True, blank=True)
    cat = models.CharField(max_length=12, null=True, blank=True)
    moc = models.CharField(max_length=1, null=True, blank=True)
    moc_values = models.JSONField(default=list, blank=True)
    mom_no = models.CharField(max_length=128, null=True, blank=True)
    requirements = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=128,
        default="unknown",
        db_index=True,
        editable=False,
    )
    target_date = models.DateField(null=True, blank=True, db_index=True)
    revised_target_date = models.DateField(null=True, blank=True, db_index=True)
    release_date = models.DateField(null=True, blank=True, db_index=True)
    notes = models.TextField(null=True, blank=True)
    version = models.PositiveBigIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    panel_snapshot = models.JSONField(default=dict, blank=True, editable=False)
    history = HistoricalRecords(
        bases=[HistoricalArchiveFields], excluded_fields=["document_name_key", "document_no_key", "company_key"],
    )
    objects = ComplianceDocumentQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "document_name", "id"]
        permissions = [("export_to_doors", "Can export compliance documents to DOORS")]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "company_key", "document_no_key"],
                condition=~Q(document_no_key=""),
                name="compliance_unique_doc_number",
            ),
            models.UniqueConstraint(
                fields=["project", "company_key", "document_name_key"],
                condition=Q(document_no_key=""),
                name="compliance_uniq_unnumbered_name",
            ),
        ]
        indexes = [
            models.Index(fields=["project", "document_name_key"], name="compliance_doc_name_lookup"),
            models.Index(fields=["project", "status"]),
        ]

    @property
    def current_target_date(self):
        """Use the revised target for due calculations when one is recorded."""
        return self.revised_target_date or self.target_date

    @property
    def moc_text(self):
        """Lossless workbook and DOORS value, with a fallback for legacy M."""
        return ", ".join(self.moc_values) or self.moc

    def clean(self):
        super().clean()
        if not self.document_name or not self.document_name.strip():
            raise ValidationError({"document_name": "Document name is required."})
        if self.cover_page_id and self.cover_page.project_id != self.project_id:
            raise ValidationError({"cover_page": "Cover page must belong to the project."})
        if self.panel_id and self.panel.project_id != self.project_id:
            raise ValidationError({"panel": "Panel must belong to the project."})
        self._set_identity_keys()

    def _set_identity_keys(self):
        self.company_key = identity_value(self.company)
        self.document_name_key = identity_value(self.document_name)
        self.document_no_key = identity_value(self.document_no)

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields is None:
            self._set_identity_keys()
        else:
            fields = set(update_fields)
            if "company" in fields:
                self.company_key = identity_value(self.company)
                fields.add("company_key")
            if "document_name" in fields:
                self.document_name_key = identity_value(self.document_name)
                fields.add("document_name_key")
            if "document_no" in fields:
                self.document_no_key = identity_value(self.document_no)
                fields.add("document_no_key")
            kwargs["update_fields"] = fields
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.document_name


class DocumentPanel(models.Model):
    document = models.ForeignKey(ComplianceDocument, on_delete=models.CASCADE, related_name="panel_links")
    panel = models.ForeignKey(Panel, on_delete=models.PROTECT, related_name="compliance_panel_links")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["document", "panel"], name="compliance_unique_document_panel")]


class DocumentAtaChapter(models.Model):
    document = models.ForeignKey(ComplianceDocument, on_delete=models.CASCADE, related_name="ata_links")
    ata = models.CharField(max_length=128)
    panel_chapter = models.ForeignKey(
        "orgs.PanelAtaChapter", null=True, blank=True, on_delete=models.PROTECT, related_name="compliance_ata_links",
    )

    class Meta:
        constraints = [models.UniqueConstraint(fields=["document", "ata"], name="compliance_unique_document_ata")]


class WorkflowEvent(models.Model):
    """Immutable actor-attributed lifecycle transition."""

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        IMPORT = "import", "Import"
        SYSTEM = "system", "System"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(
        ComplianceDocument,
        on_delete=models.CASCADE,
        related_name="workflow_events",
    )
    sequence = models.PositiveIntegerField()
    previous_status = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=128)
    effective_date = models.DateField()
    reason = models.CharField(max_length=255)
    source = models.CharField(max_length=16, choices=Source.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    actor_username = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["document", "sequence"],
                name="compliance_unique_document_workflow_sequence",
            )
        ]
        indexes = [models.Index(fields=["document", "created_at"])]


class DocumentFollow(models.Model):
    """A private subscription. It grants no document or integration access."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    document = models.ForeignKey(ComplianceDocument, on_delete=models.CASCADE, related_name="follows")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "document"], name="compliance_unique_follow"),
        ]


class RevisionCheck(models.Model):
    """Last verified publication for one subscriber, source and technical document or cover."""

    class Provider(models.TextChoices):
        DOCPROOF = "docproof", "DocProof"
        TEAMCENTER = "teamcenter", "Teamcenter"

    class Target(models.TextChoices):
        DOCUMENT = "document", "Document"
        COVER = "cover", "Cover page"

    follow = models.ForeignKey(DocumentFollow, on_delete=models.CASCADE, related_name="checks")
    provider = models.CharField(max_length=16, choices=Provider.choices)
    target = models.CharField(max_length=12, choices=Target.choices)
    number = models.CharField(max_length=64)
    registered_issue = models.CharField(max_length=255, blank=True)
    published_issue = models.CharField(max_length=255, blank=True)
    checked_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["follow", "target", "provider"], name="compliance_unique_revision_check",
            ),
        ]


class ImportAudit(models.Model):
    """Sanitized evidence for preview/confirm tabular imports."""

    class Status(models.TextChoices):
        PROCESSING = "processing", "Processing"
        SUCCESS = "success", "Success"
        PARTIAL = "partial", "Partial"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="compliance_import_audits",
    )
    source_filename = models.CharField(max_length=255)
    source_size = models.PositiveBigIntegerField(default=0)
    source_sha256 = models.CharField(max_length=64, editable=False)
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="compliance_import_audits",
    )
    request_id = models.CharField(max_length=64, blank=True)
    header_row = models.PositiveSmallIntegerField(null=True)
    mapped_columns = models.JSONField(default=list)
    unmapped_columns = models.JSONField(default=list)
    missing_columns = models.JSONField(default=list)
    total_rows = models.PositiveIntegerField(default=0)
    created_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    unchanged_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    skipped_summary = models.JSONField(default=list)
    rejected_count = models.PositiveIntegerField(default=0)
    error_summary = models.JSONField(default=list)
    warning_count = models.PositiveIntegerField(default=0)
    warning_summary = models.JSONField(default=list)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROCESSING)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)
    duration_ms = models.PositiveIntegerField(null=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["project", "started_at"])]


class DoorsImportMapping(models.Model):
    """Last successful source-to-target mapping for one project/module pair."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="doors_import_mappings",
    )
    module_path = models.CharField(max_length=1024)
    mapping = models.JSONField(default=dict)
    source_columns = models.JSONField(default=list)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="updated_doors_import_mappings",
    )
    successful_at = models.DateTimeField()

    class Meta:
        ordering = ["-successful_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "module_path"],
                name="compliance_unique_doors_import_mapping",
            )
        ]
        indexes = [models.Index(fields=["project", "successful_at"])]


class DocumentPurgeAudit(models.Model):
    """Content-free durable evidence for an explicitly purged document."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_id = models.UUIDField(unique=True, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.PROTECT,
        related_name="compliance_document_purge_audits",
    )
    document_version = models.PositiveBigIntegerField(editable=False)
    purged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="compliance_document_purge_audits",
    )
    purged_by_username = models.CharField(max_length=150)
    reason = models.CharField(max_length=255)
    purged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-purged_at"]
        indexes = [models.Index(fields=["project", "purged_at"])]


class DoorsExportBinding(models.Model):
    """Retain ownership evidence even after the source document has been purged."""

    project = models.ForeignKey(Project, related_name="doors_export_bindings", on_delete=models.CASCADE)
    document_id = models.UUIDField()
    module_id = models.CharField(max_length=255)
    object_number = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("module_id", "object_number"), name="compdoc_doors_unique_object"),
            models.UniqueConstraint(fields=("module_id", "document_id"), name="compdoc_doors_unique_document"),
        ]


class DoorsExportReview(models.Model):
    """Keep the approval fingerprints private and follow normal job retention."""

    job = models.OneToOneField("jobs.Job", primary_key=True, related_name="doors_export_review", on_delete=models.CASCADE)
    source_sha256 = models.CharField(max_length=64)
    target_sha256 = models.CharField(max_length=64)
    can_apply = models.BooleanField()


class DeveloperResetState(models.Model):
    """Durable development-only write pause, released explicitly or after reset."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    active = models.BooleanField(default=False)
    generation = models.UUIDField(default=uuid.uuid4, editable=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="compliance_reset_singleton")]
