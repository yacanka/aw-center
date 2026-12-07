"""Seed the new project branches and retire projects outside the active catalog."""

from django.db import migrations


NEW_PROJECTS = (
    ("gokbey_jandarma_mc_tei", "Gökbey Jandarma MC TEI"),
    ("gokbey_sivil_mc_hems", "Gökbey Sivil MC HEMS"),
    ("hurkus_2_tc", "Hürkuş-2 TC"),
    ("ogm_sah_10_ton_gmh", "OGM SAH / 10 TON GMH"),
)
RETIRED_PROJECTS = (
    "ozgur", "piku", "havasoj", "gokbey", "hurkus", "hurjet", "aksungur", "iha", "hurkus_aviyonik",
)


def replace_active_project_catalog(apps, schema_editor):
    alias = schema_editor.connection.alias
    projects = apps.get_model("orgs", "Project").objects.using(alias)
    statuses = apps.get_model("compliance", "DocumentStatus").objects.using(alias)
    for slug, name in NEW_PROJECTS:
        project, _ = projects.get_or_create(slug=slug, defaults={"name": name, "enabled": True})
        statuses.get_or_create(project_id=project.pk, value="unknown", defaults={"label": "Unknown"})

    projects.filter(slug="gokbey_jandarma").update(name="Gökbey Jandarma TC")
    projects.filter(slug="gokbey_sivil").update(name="Gökbey Sivil TC")
    projects.filter(slug__in=RETIRED_PROJECTS).update(enabled=False)


class Migration(migrations.Migration):
    dependencies = [("orgs", "0006_consolidate_panels")]
    operations = [migrations.RunPython(replace_active_project_catalog, migrations.RunPython.noop)]
