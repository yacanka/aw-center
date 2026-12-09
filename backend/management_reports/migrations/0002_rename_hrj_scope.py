"""Keep historical report scopes accessible after the HRJ project rename."""

from hashlib import sha256

from django.db import migrations


def rename_project_scope(apps, schema_editor):
    snapshots = apps.get_model("management_reports", "ReportSnapshot").objects.using(schema_editor.connection.alias)
    for snapshot in snapshots.order_by().only("project_slugs", "payload").iterator():
        if "hjt" not in snapshot.project_slugs:
            continue

        slugs = sorted("hrj" if slug == "hjt" else slug for slug in snapshot.project_slugs)
        payload = snapshot.payload
        payload["project_slugs"] = slugs
        for project in payload.get("projects", []):
            if project["slug"] == "hjt":
                project.update(slug="hrj", display_name="HRJ")
        for priority in payload.get("priorities", []):
            if priority["project_slug"] == "hjt":
                priority.update(project_slug="hrj", project_name="HRJ")

        snapshots.filter(pk=snapshot.pk).update(
            project_slugs=slugs, scope_key=sha256(",".join(slugs).encode("utf-8")).hexdigest(), payload=payload,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("management_reports", "0001_initial"),
        ("orgs", "0008_rename_hjt_to_hrj"),
    ]
    operations = [migrations.RunPython(rename_project_scope, migrations.RunPython.noop)]
