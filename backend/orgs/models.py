"""Canonical project organization and project-scoped authorization models."""

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.db.models.signals import pre_delete
from django.dispatch import receiver


from .ata import is_single_line, normalize_ata_chapter, validate_ata_chapter
from .doors_paths import MAX_DOORS_PATH_LENGTH, validate_doors_folder_path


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
            models.CheckConstraint(condition=Q(domain__in=("jira", "organization", "compliance")),
                                   name="supported_project_domain"),
        ]


class ProjectConfiguration(models.Model):
    project = models.OneToOneField(Project, related_name="configuration", on_delete=models.CASCADE)
    dcc_controller = models.CharField(max_length=64, blank=True)
    dcc_label = models.CharField(max_length=255, blank=True)
    dcc_template_name = models.CharField(max_length=255, blank=True)
    mail_template_name = models.CharField(max_length=255, blank=True)
    numarator_formats = models.JSONField(default=list, blank=True)


class DoorsExportTarget(models.Model):
    """Allow a project to write only below this folder in the named DOORS database."""

    project = models.ForeignKey(Project, related_name="doors_export_targets", on_delete=models.CASCADE)
    database_id = models.CharField(max_length=128)
    folder_path = models.CharField(max_length=MAX_DOORS_PATH_LENGTH, validators=[validate_doors_folder_path])

    class Meta:
        constraints = [models.UniqueConstraint(fields=("database_id", "folder_path"), name="orgs_doors_export_target_unique")]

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


class CatalogSettings(models.Model):
    """Shared cover rules and trusted shares for this installation (pk=1)."""

    match_text = models.CharField(max_length=255, blank=True)
    match_label = models.CharField(max_length=255, blank=True)
    default_label = models.CharField(max_length=255, blank=True)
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
    """Assign a directory person to a responsibility within one panel."""

    panel = models.ForeignKey(
        Panel,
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
        ordering = ["panel__project__name", "panel__ata", "person__name", "id"]
        constraints = [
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

    @property
    def project(self):
        return self.panel.project

    def clean(self):
        super().clean()
        if self.ata_chapter_id and self.ata_chapter.panel_id != self.panel_id:
            raise ValidationError({"ata_chapter": "ATA chapter must belong to the selected panel."})

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.ata_chapter_id:
            Panel.objects.select_for_update().only("pk").get(pk=self.panel_id)
            self.ata_chapter = PanelAtaChapter.objects.select_for_update().get(pk=self.ata_chapter_id)
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.person} — {self.get_responsibility_role_display()}"


class ProjectRoleAssignment(models.Model):
    """Grant one domain role to either a user or a group for one project."""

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

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    @property
    def subject(self):
        return self.user or self.group

    def __str__(self):
        return f"{self.project.slug}:{self.domain}:{self.role}:{self.subject}"
