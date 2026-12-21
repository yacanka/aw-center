"""Initial business project catalog; keep aligned with the technical registry."""

from django.db import migrations


PROJECTS = (
    ("ozgur", "Özgür", False),
    ("piku", "Piku", False),
    ("aesa", "AESA", True),
    ("havasoj", "Havasoj", False),
    ("hys", "HYS", True),
    ("blok30", "Blok 30", True),
    ("blok4050", "Blok 40/50", True),
    ("gokbey", "Gökbey", False),
    ("hurjet", "Hürjet", False),
    ("gokbey_jandarma", "Gökbey Jandarma TC", True),
    ("gokbey_sivil", "Gökbey Sivil TC", True),
    ("hurkus", "Hürkuş", False),
    ("havasoj_stc1", "Havasoj STC1", True),
    ("havasoj_stc2", "Havasoj STC2", True),
    ("hyeu", "HYEU", True),
    ("hurkus_aviyonik", "Hürkuş Aviyonik", False),
    ("hrj", "HRJ", True),
    ("hsp", "HSP", True),
    ("navy", "Navy", True),
    ("bkm", "BKM", True),
    ("mmu", "MMU", True),
    ("aksungur", "AKSUNGUR", False),
    ("iha", "İHA", False),
    ("gokbey_jandarma_mc_tei", "Gökbey Jandarma MC TEI", True),
    ("gokbey_sivil_mc_hems", "Gökbey Sivil MC HEMS", True),
    ("hurkus_2_tc", "Hürkuş-2 TC", True),
    ("ogm_sah_10_ton_gmh", "OGM SAH / 10 TON GMH", True),
)


def seed_projects(apps, schema_editor):
    projects = apps.get_model("orgs", "Project").objects.using(schema_editor.connection.alias)
    for slug, name, enabled in PROJECTS:
        projects.get_or_create(slug=slug, defaults={"name": name, "enabled": enabled})


class Migration(migrations.Migration):
    dependencies = [("orgs", "0001_baseline")]
    operations = [migrations.RunPython(seed_projects, migrations.RunPython.noop)]
