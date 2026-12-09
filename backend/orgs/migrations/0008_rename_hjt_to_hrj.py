"""Rename the Hürjet branch in place to retain its project relations."""

from django.db import migrations


def rename_project(apps, schema_editor):
    projects = apps.get_model("orgs", "Project").objects.using(schema_editor.connection.alias)
    projects.filter(slug="hjt").update(slug="hrj", name="HRJ")


class Migration(migrations.Migration):
    dependencies = [("orgs", "0007_replace_active_project_catalog")]
    operations = [migrations.RunPython(rename_project, migrations.RunPython.noop)]
