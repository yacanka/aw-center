"""Canonical project organization and project-scoped authorization models."""

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.db.models.signals import post_delete, pre_delete
from django.dispatch import receiver

from jobs.storage import private_job_storage

from .ata import is_single_line, normalize_ata_chapter, validate_ata_chapter
from .project_catalog import PROJECT_FEATURES
from .doors_paths import MAX_DOORS_PATH_LENGTH, validate_doors_folder_path, validate_doors_module_path


def normalize_panel_name(name: str) -> str:
    """Match panel names consistently across SQLite, PostgreSQL and imports."""
    return name.strip().casefold()


def pending_numbering_uses(project, panel_id, *, ata=None, legacy_id=None):
    """Numbering drafts execute later and hold their reviewed selection in JSON."""
    drafts = project.cover_page_number_allocations.exclude(status="completed")
    if legacy_id is not None and drafts.filter(document_snapshot__panel=legacy_id).exclude(
        document_snapshot__has_key="panel_assignments",
    ).exists():
        return True
    selections = drafts.filter(document_snapshot__has_key="panel_assignments").values_list(
        "document_snapshot__panel_assignments", flat=True,
    )
    return any(
        entry.get("panel") == panel_id and (ata is None or ata in entry.get("ata_chapters", []))
        for entries in selections.iterator() if isinstance(entries, list)
        for entry in entries if isinstance(entry, dict)
    )


class ProjectGroup(models.Model):
    key = models.SlugField(unique=True)
    label = models.CharField(max_length=255)


class Project(models.Model):
    """Stable project identity shared by all enabled domains."""

    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True)
    enabled = models.BooleanField(default=True, db_index=True)
    group = models.ForeignKey(ProjectGroup, null=True, blank=True, on_delete=models.PROTECT)
    label = models.CharField(max_length=255, blank=True)
    order = models.PositiveIntegerField(default=0)
    artwork = models.CharField(max_length=32, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["name", "id"]
        permissions = [
            ("manage_project_roles", "Can manage project role assignments"),
        ]

    def __str__(self):
        return self.name


class ProjectCapability(models.Model):
    project = models.ForeignKey(Project, related_name="module_links", on_delete=models.CASCADE)
    domain = models.CharField(max_length=24)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("domain", "project"), name="unique_project_module"),
            models.CheckConstraint(condition=Q(domain__in=PROJECT_FEATURES),
                                   name="supported_project_domain"),
        ]


class ProjectConfiguration(models.Model):
    project = models.OneToOneField(Project, related_name="configuration", on_delete=models.CASCADE)
    dcc_controller = models.CharField(max_length=64, blank=True)
    dcc_label = models.CharField(max_length=255, blank=True)
    dcc_template_name = models.CharField(max_length=255, blank=True)
    mail_template_name = models.CharField(max_length=255, blank=True)
    doors_module_path = models.CharField(
        max_length=MAX_DOORS_PATH_LENGTH, blank=True, validators=[validate_doors_module_path],
    )
    doors_module_path_editable = models.BooleanField(default=True)
    numarator_formats = models.JSONField(default=list, blank=True)


class DoorsExportTarget(models.Model):
    """Allow a project to write only below this folder in the named DOORS database."""

    project = models.ForeignKey(Project, related_name="doors_export_targets", on_delete=models.CASCADE)
    database_id = models.CharField(max_length=128)
    folder_path = models.CharField(max_length=MAX_DOORS_PATH_LENGTH, validators=[validate_doors_folder_path])
    managed_by_project = models.BooleanField(default=False, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("database_id", "folder_path"), name="orgs_doors_export_target_unique"),
            models.UniqueConstraint(fields=("project",), condition=Q(managed_by_project=True),
                                    name="orgs_one_managed_doors_target"),
        ]

    def __str__(self):
        return f"{self.project}: {self.folder_path}"


class ProjectComponent(models.Model):
    """One normalized JIRA namespace for primary names and aliases."""

    project = models.ForeignKey(Project, related_name="component_names", on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    normalized = models.CharField(max_length=765, unique=True)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("position",)
        constraints = [models.UniqueConstraint(fields=("project", "position"), name="project_component_order")]


class ProjectCertificate(models.Model):
    project = models.OneToOneField(Project, related_name="certificate", on_delete=models.CASCADE)
    storage_key = models.CharField(max_length=255)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    version = models.PositiveIntegerField()


class ProjectCoverTemplate(models.Model):
    """Private Word template for single-document covers in Compliance Docs."""

    project = models.OneToOneField(Project, related_name="cover_template", on_delete=models.CASCADE)
    name = models.CharField(max_length=180)
    source = models.FileField(storage=private_job_storage, upload_to="project-cover-templates")
    sha256 = models.CharField(max_length=64)


class CatalogSettings(models.Model):
    """Shared cover rules for this installation (pk=1)."""

    match_text = models.CharField(max_length=255, blank=True)
    match_label = models.CharField(max_length=255, blank=True)
    default_label = models.CharField(max_length=255, blank=True)
    # Retain historical settings without using or exposing them in the application.
    dashboard_shares = models.JSONField(default=list, blank=True)
    version = models.PositiveIntegerField(default=0)


class ProjectChange(models.Model):
    project = models.ForeignKey(Project, null=True, related_name="changes", on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    version = models.PositiveIntegerField()
    action = models.CharField(max_length=32)
    fields = models.JSONField(default=list)
    import_id = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ResponsibilityRole(models.TextChoices):
    AS = "AS", "AS"
    CVE = "CVE", "CVE"
    PSK = "PSK", "PSK"
    IPT = "IPT", "IPT"
    SSB = "SSB", "SSB"
    AF = "Air Force", "Air Force"
    PCE = "PCE", "PCE"


class Panel(models.Model):
    """One named certification panel. The scalar ATA projects its first chapter."""

    name = models.CharField(max_length=255)
    discipline = models.CharField(max_length=255, blank=True)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="panels")
    ata = models.CharField(max_length=128, blank=True, default="", validators=[validate_ata_chapter])
    # Python casefold handles Unicode identically on both supported databases.
    name_key = models.CharField(max_length=765, editable=False, blank=True, default="")

    class Meta:
        ordering = ["project__name", "ata", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "name_key"],
                name="orgs_unique_project_panel_name",
            )
        ]

    def clean(self):
        super().clean()
        self.name_key = normalize_panel_name(self.name)
        if not self.name_key or not is_single_line(self.name):
            raise ValidationError({"name": "Use a nonempty single-line panel name."})
        if self.pk and type(self).objects.filter(pk=self.pk).exclude(project_id=self.project_id).exists():
            raise ValidationError({"project": "An existing panel cannot change projects."})

    @transaction.atomic
    def save(self, *args, **kwargs):
        legacy_ata = self._state.adding and self.ata
        if not self._state.adding:
            type(self).objects.select_for_update().only("pk").get(pk=self.pk)
            self.ata = self.ata_chapters.values_list("ata", flat=True).first() or ""
        if legacy_ata:
            self.ata = normalize_ata_chapter(self.ata)
        self.clean()
        if kwargs.get("update_fields") is not None and "name" in kwargs["update_fields"]:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"name_key"}
        super().save(*args, **kwargs)
        if legacy_ata:
            PanelAtaChapter.objects.create(
                panel=self, project_id=self.project_id, ata=self.ata, discipline=self.discipline,
            )

    def __str__(self):
        return f"{self.project.slug}: {self.name}"


class PanelAtaChapter(models.Model):
    panel = models.ForeignKey(Panel, on_delete=models.CASCADE, related_name="ata_chapters")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="panel_ata_chapters")
    ata = models.CharField(max_length=128, validators=[validate_ata_chapter])
    discipline = models.CharField(max_length=255, blank=True)
    legacy_panel_id = models.PositiveBigIntegerField(unique=True, null=True, editable=False)

    class Meta:
        ordering = ["ata", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["project", "ata"], name="orgs_unique_project_chapter"),
        ]

    def clean(self):
        super().clean()
        if not is_single_line(self.ata):
            raise ValidationError({"ata": "Use a single-line ATA chapter."})
        if self.panel_id and self.panel.project_id != self.project_id:
            raise ValidationError({"panel": "Panel must belong to the chapter's project."})

    @staticmethod
    def refresh_projection(panel_id):
        first = PanelAtaChapter.objects.filter(panel_id=panel_id).values_list("ata", flat=True).first()
        Panel.objects.filter(pk=panel_id).update(ata=first or "")

    @transaction.atomic
    def save(self, *args, **kwargs):
        self.ata = normalize_ata_chapter(self.ata)
        self.clean()
        old_panel_id = None
        if self.pk:
            old_panel_id = type(self).objects.values_list("panel_id", flat=True).get(pk=self.pk)
        panel_ids = {self.panel_id, old_panel_id} - {None}
        list(Panel.objects.select_for_update().filter(pk__in=panel_ids).order_by("pk").values_list("pk", flat=True))
        if self.pk:
            previous = type(self).objects.select_for_update().get(pk=self.pk)
            if previous.panel_id != old_panel_id:
                raise ValidationError({"panel": "The chapter's panel has changed. Refresh and try again."})
            if (previous.project_id, previous.panel_id, previous.ata) != (self.project_id, self.panel_id, self.ata):
                if previous.project_id != self.project_id or previous.is_in_use():
                    raise ValidationError({"ata": "Cannot move an ATA chapter in use or across projects."})
        super().save(*args, **kwargs)
        self.refresh_projection(self.panel_id)
        if old_panel_id and old_panel_id != self.panel_id:
            self.refresh_projection(old_panel_id)

    def is_in_use(self):
        return self.responsible_assignments.exists() or self.compliance_ata_links.exists() or pending_numbering_uses(
            self.project, self.panel_id, ata=self.ata, legacy_id=self.legacy_panel_id,
        )

    @transaction.atomic
    def delete(self, *args, **kwargs):
        Panel.objects.select_for_update().get(pk=self.panel_id)
        result = super().delete(*args, **kwargs)
        self.refresh_projection(self.panel_id)
        return result

    def __str__(self):
        return f"{self.panel} — {self.ata}"


@receiver(pre_delete, sender=Panel)
@receiver(pre_delete, sender=PanelAtaChapter)
def protect_pending_numbering(sender, instance, **kwargs):
    if sender is Panel:
        used = pending_numbering_uses(instance.project, instance.pk, legacy_id=instance.pk)
    else:
        used = pending_numbering_uses(
            instance.project, instance.panel_id, ata=instance.ata, legacy_id=instance.legacy_panel_id,
        )
    if used:
        raise ProtectedError("A pending cover page number allocation uses this selection.", [instance])


class Person(models.Model):
    """Global employee directory entry referenced by project assignments."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="directory_person", editable=False,
    )
    version = models.PositiveIntegerField(default=1, editable=False)
    person_id = models.CharField(unique=True, max_length=32, db_index=True)
    name = models.CharField(max_length=255, db_index=True)
    email = models.EmailField(db_index=True)

    class Meta:
        ordering = ["name", "person_id"]
        permissions = [
            ("manage_people_directory", "Can manage the global people directory"),
        ]

    def __str__(self):
        return self.name


class ResponsibleAssignment(models.Model):
    """Assign one responsibility to a whole project, a panel or one chapter."""

    version = models.PositiveIntegerField(default=1, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="contact_assignments")
    panel = models.ForeignKey(
        Panel, null=True, blank=True,
        on_delete=models.CASCADE,
        related_name="responsible_assignments",
    )
    ata_chapter = models.ForeignKey(
        PanelAtaChapter, on_delete=models.RESTRICT, null=True, blank=True,
        related_name="responsible_assignments",
    )
    person = models.ForeignKey(
        Person,
        on_delete=models.PROTECT,
        related_name="responsible_assignments",
    )
    responsibility_role = models.CharField(
        max_length=32,
        choices=ResponsibilityRole.choices,
    )

    class Meta:
        ordering = ["project__name", "panel__ata", "person__name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "person", "responsibility_role"],
                condition=Q(panel__isnull=True),
                name="orgs_unique_projectwide_assignment",
            ),
            models.CheckConstraint(
                condition=Q(panel__isnull=False) | Q(ata_chapter__isnull=True),
                name="orgs_chapter_requires_panel",
            ),
            models.UniqueConstraint(
                fields=["panel", "person", "responsibility_role"],
                condition=Q(ata_chapter__isnull=True),
                name="orgs_unique_panelwide_assignment",
            ),
            models.UniqueConstraint(
                fields=["ata_chapter", "person", "responsibility_role"],
                condition=Q(ata_chapter__isnull=False),
                name="orgs_unique_chapter_assignment",
            ),
        ]

    def clean(self):
        super().clean()
        if self.panel_id and self.panel.project_id != self.project_id:
            raise ValidationError({"panel": "Panel must belong to this project."})
        if self.ata_chapter_id and self.ata_chapter.panel_id != self.panel_id:
            raise ValidationError({"ata_chapter": "ATA chapter must belong to the selected panel."})

    @transaction.atomic
    def save(self, *args, **kwargs):
        previous = type(self).objects.select_for_update().order_by("pk").filter(pk=self.pk).first() if self.pk else None
        if self.panel_id:
            self.panel = Panel.objects.select_for_update().get(pk=self.panel_id)
            if not self.project_id:
                self.project_id = self.panel.project_id
        if self.ata_chapter_id:
            self.ata_chapter = PanelAtaChapter.objects.select_for_update().get(pk=self.ata_chapter_id)
        self.clean()
        person_ids = {self.person_id}
        if previous:
            person_ids.add(previous.person_id)
        list(Person.objects.select_for_update().filter(pk__in=person_ids).order_by("pk"))
        super().save(*args, **kwargs)
        if previous and (previous.project_id, previous.person_id) != (self.project_id, self.person_id):
            revoke_last_assignment(previous)

    def __str__(self):
        return f"{self.person} — {self.get_responsibility_role_display()}"


COMPLIANCE_PERMISSIONS = ("read", "edit", "add", "delete", "integrate")
ROLE_PERMISSIONS = {
    "viewer": ("read",),
    "editor": ("read", "edit", "add", "integrate"),
    "manager": COMPLIANCE_PERMISSIONS,
}


def permission_flags(permissions):
    return {f"can_{key}": key in permissions for key in COMPLIANCE_PERMISSIONS}


class ProjectGrantQuerySet(models.QuerySet):
    def update(self, **kwargs):
        # Existing role-based writers must also replace the associated flags on downgrade.
        if isinstance(kwargs.get("role"), str):
            for field, enabled in permission_flags(ROLE_PERMISSIONS.get(kwargs["role"], ())).items():
                kwargs.setdefault(field, enabled)
            kwargs.setdefault("version", models.F("version") + 1)
        return super().update(**kwargs)


class ProjectRoleAssignment(models.Model):
    """Grant one domain role to either a user or a group for one project."""

    objects = ProjectGrantQuerySet.as_manager()
    version = models.PositiveIntegerField(default=1, editable=False)
    can_read = models.BooleanField(default=False, editable=False)
    can_edit = models.BooleanField(default=False, editable=False)
    can_add = models.BooleanField(default=False, editable=False)
    can_delete = models.BooleanField(default=False, editable=False)
    can_integrate = models.BooleanField(default=False, editable=False)

    @property
    def permissions(self):
        return [key for key in COMPLIANCE_PERMISSIONS if getattr(self, f"can_{key}")]

    class Domain(models.TextChoices):
        COMPLIANCE = "compliance", "Compliance documents"
        ORGANIZATION = "organization", "Organization"
        JIRA = "jira", "JIRA"

    class Role(models.TextChoices):
        VIEWER = "viewer", "Viewer"
        EDITOR = "editor", "Editor"
        MANAGER = "manager", "Manager"
        OPERATOR = "operator", "Operator"
        PUBLISHER = "publisher", "Publisher"

    VALID_ROLES = {
        Domain.COMPLIANCE: {Role.VIEWER, Role.EDITOR, Role.MANAGER},
        Domain.ORGANIZATION: {Role.VIEWER, Role.MANAGER},
        Domain.JIRA: {Role.VIEWER, Role.OPERATOR, Role.PUBLISHER},
    }

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    domain = models.CharField(max_length=16, choices=Domain.choices)
    role = models.CharField(max_length=16, choices=Role.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="project_role_assignments",
    )
    group = models.ForeignKey(
        Group,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="project_role_assignments",
    )

    class Meta:
        ordering = ["project__name", "domain", "role", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(user__isnull=False, group__isnull=True) | Q(user__isnull=True, group__isnull=False)),
                name="orgs_project_role_exactly_one_subject",
            ),
            models.UniqueConstraint(
                fields=["project", "domain", "user"],
                condition=Q(user__isnull=False),
                name="orgs_unique_project_domain_user_role",
            ),
            models.UniqueConstraint(
                fields=["project", "domain", "group"],
                condition=Q(group__isnull=False),
                name="orgs_unique_project_domain_group_role",
            ),
        ]

    def clean(self):
        super().clean()
        if (self.user_id is None) == (self.group_id is None):
            raise ValidationError("Exactly one of user or group must be set.")
        if self.role not in self.VALID_ROLES.get(self.domain, set()):
            raise ValidationError({"role": "This role is not valid for the selected domain."})

    @transaction.atomic
    def save(self, *args, permissions=None, **kwargs):
        if self.domain == self.Domain.COMPLIANCE:
            if permissions is None:
                # A normal admin save must not replace custom flags with a preset.
                previous = None
                if not self._state.adding:
                    previous = type(self).objects.select_for_update().order_by("pk").get(pk=self.pk)
                    self.version = previous.version
                if previous and (previous.domain, previous.role) == (self.domain, self.role):
                    permissions = previous.permissions
                else:
                    permissions = ROLE_PERMISSIONS.get(self.role, ())
            flags = permission_flags(permissions)
            for field, enabled in flags.items():
                setattr(self, field, enabled)
            if self.pk:
                self.version += 1
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | set(flags) | {"version"}
        self.full_clean()
        return super().save(*args, **kwargs)

    @property
    def subject(self):
        return self.user or self.group

    def __str__(self):
        return f"{self.project.slug}:{self.domain}:{self.role}:{self.subject}"


class ProjectMailSettings(models.Model):
    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="mail_settings")
    version = models.PositiveIntegerField(default=1)
    config = models.JSONField(default=dict)


class ContactChange(models.Model):
    """Record scope and action without retaining contact addresses or message content."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=64)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)


def revoke_personal_access(project_ids, user_id):
    if user_id:
        ProjectRoleAssignment.objects.filter(
            user_id=user_id, project_id__in=project_ids, domain="compliance",
        ).delete()


def revoke_last_assignment(assignment):
    person = Person.objects.select_for_update().filter(pk=assignment.person_id).first()
    if person and person.user_id and not person.responsible_assignments.filter(project_id=assignment.project_id).exists():
        revoke_personal_access([assignment.project_id], person.user_id)


@receiver(post_delete, sender=ResponsibleAssignment)
def remove_orphaned_grant(sender, instance, **kwargs):
    # Also covers cascades from panel removal and queryset deletes.
    revoke_last_assignment(instance)
