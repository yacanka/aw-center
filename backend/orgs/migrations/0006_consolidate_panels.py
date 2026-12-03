from itertools import groupby

from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError

from orgs.ata import normalize_ata_chapter


def consolidate_panels(apps, schema_editor):
    alias = schema_editor.connection.alias

    def table(app, model):
        return apps.get_model(app, model).objects.using(alias)

    panels = table("orgs", "Panel")
    chapters = table("orgs", "PanelAtaChapter")
    roles = table("orgs", "ResponsibleAssignment")
    documents = table("compliance", "ComplianceDocument")
    history = table("compliance", "HistoricalComplianceDocument")
    panel_links = table("compliance", "DocumentPanel")
    ata_links = table("compliance", "DocumentAtaChapter")
    # Materialize before changing this table. SQLite iteration over a table being
    # updated on the same connection can skip rows.
    originals = sorted(panels.all().iterator(), key=lambda p: (p.project_id, p.name.strip().casefold(), p.pk))
    for (project_id, name_key), group in groupby(originals, key=lambda p: (p.project_id, p.name.strip().casefold())):
        members = list(group)
        canonical = next((p for p in members if not p.ata), members[0])
        codes = []
        for panel in [canonical, *(p for p in members if p.pk != canonical.pk)]:
            chapter = None
            if panel.ata:
                code = normalize_ata_chapter(panel.ata)
                chapter = chapters.create(
                    project_id=project_id, panel_id=canonical.pk, ata=code,
                    discipline=panel.discipline, legacy_panel_id=panel.pk,
                )
                codes.append(code)
            roles.filter(panel_id=panel.pk).update(
                panel_id=canonical.pk, ata_chapter_id=chapter.pk if chapter else None,
            )
            snapshot = {"panel_assignments": [{
                "panel": canonical.pk, "name": panel.name,
                "ata_chapters": [chapter.ata] if chapter else [],
            }], "unassigned_ata_chapters": []}
            selected = documents.filter(panel_id=panel.pk)
            for doc_id in selected.values_list("pk", flat=True).iterator():
                panel_links.create(document_id=doc_id, panel_id=canonical.pk)
                if chapter:
                    ata_links.create(document_id=doc_id, ata=chapter.ata, panel_chapter_id=chapter.pk)
            selected.update(panel_id=canonical.pk, panel_snapshot=snapshot)
            history.filter(panel_id=panel.pk).update(panel_id=canonical.pk, panel_snapshot=snapshot)
        panels.filter(pk__in=[p.pk for p in members if p.pk != canonical.pk]).delete()
        panels.filter(pk=canonical.pk).update(name_key=name_key, ata=min(codes, default=""))
    if schema_editor.connection.vendor == "postgresql":
        # Flush deferred FK checks before installing constraints in this transaction.
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


def reverse_empty_catalog(apps, schema_editor):
    # Migration test databases can roll back an empty catalog; deployed data
    # requires restoring a pre-upgrade backup to recover the previous schema.
    if apps.get_model("orgs", "Panel").objects.using(schema_editor.connection.alias).exists():
        raise IrreversibleError("Consolidated panel data requires restoring the pre-upgrade backup.")


class Migration(migrations.Migration):
    dependencies = [("orgs", "0005_panel_chapters"), ("compliance", "0007_document_panels")]
    operations = [
        migrations.RemoveConstraint("panel", "orgs_unique_project_panel_ata"),
        migrations.RemoveConstraint("panel", "orgs_unique_project_empty_ata_name"),
        migrations.RemoveConstraint("responsibleassignment", "orgs_unique_panel_person_responsibility"),
        migrations.RunPython(consolidate_panels, reverse_empty_catalog),
        migrations.AddConstraint("panel", models.UniqueConstraint(
            fields=["project", "name_key"], name="orgs_unique_project_panel_name",
        )),
        migrations.AddConstraint("responsibleassignment", models.UniqueConstraint(
            fields=["panel", "person", "responsibility_role"], condition=models.Q(ata_chapter__isnull=True),
            name="orgs_unique_panelwide_assignment",
        )),
        migrations.AddConstraint("responsibleassignment", models.UniqueConstraint(
            fields=["ata_chapter", "person", "responsibility_role"], condition=models.Q(ata_chapter__isnull=False),
            name="orgs_unique_chapter_assignment",
        )),
    ]
