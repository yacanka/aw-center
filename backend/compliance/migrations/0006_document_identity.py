from django.db import migrations, models


def populate_identity(apps, schema_editor):
    document_model = apps.get_model("compliance", "ComplianceDocument")
    documents = document_model.objects.using(schema_editor.connection.alias)
    records = documents.order_by("project_id", "pk").values_list(
        "pk", "project_id", "document_name", "cover_page__number", "document_no",
    )
    identities = {}
    conflicts = []
    changes = []
    for pk, project_id, name, cover, number in records.iterator(chunk_size=500):
        keys = tuple("" if value is None else str(value).strip().casefold() for value in (name, cover, number))
        existing = identities.setdefault((project_id, *keys), pk)
        if existing != pk and len(conflicts) < 20:
            conflicts.append(f"{existing} / {pk}")
        changes.append(document_model(
            pk=pk, document_name_key=keys[0], cover_page_no_key=keys[1], document_no_key=keys[2],
        ))
        if len(changes) == 500:
            documents.bulk_update(changes, ["document_name_key", "cover_page_no_key", "document_no_key"])
            changes.clear()
    if conflicts:
        raise RuntimeError("Resolve duplicate document identities before migration. Document UUID pairs: " + "; ".join(conflicts))
    documents.bulk_update(changes, ["document_name_key", "cover_page_no_key", "document_no_key"])


def populate_cover_keys(apps, schema_editor):
    cover_model = apps.get_model("compliance", "CoverPage")
    covers = cover_model.objects.using(schema_editor.connection.alias)
    changes = []
    for pk, number in covers.values_list("pk", "number").iterator(chunk_size=500):
        changes.append(cover_model(pk=pk, number_key=number.strip().casefold()))
        if len(changes) == 500:
            covers.bulk_update(changes, ["number_key"])
            changes.clear()
    covers.bulk_update(changes, ["number_key"])


class Migration(migrations.Migration):
    dependencies = [("compliance", "0005_document_fields")]
    operations = [
        migrations.AlterField("coverpage", "number", models.CharField(blank=True, default="", max_length=32)),
        migrations.AlterField("historicalcoverpage", "number", models.CharField(blank=True, default="", max_length=32)),
        migrations.AddField("coverpage", "number_key", models.CharField(blank=True, default="", editable=False, max_length=96)),
        migrations.RunPython(populate_cover_keys, migrations.RunPython.noop),
        migrations.AddIndex("coverpage", models.Index(fields=["project", "number_key"], name="compliance_cover_number_key")),
        migrations.AddField("compliancedocument", "document_name_key", models.CharField(blank=True, default="", editable=False, max_length=768)),
        migrations.AddField("compliancedocument", "cover_page_no_key", models.CharField(blank=True, default="", editable=False, max_length=96)),
        migrations.AddField("compliancedocument", "document_no_key", models.CharField(blank=True, default="", editable=False, max_length=192)),
        migrations.RunPython(populate_identity, migrations.RunPython.noop),
        migrations.RemoveConstraint("compliancedocument", "compliance_unique_cover_page_document_name"),
        migrations.AddConstraint(
            "compliancedocument",
            models.UniqueConstraint(
                fields=("project", "document_name_key", "cover_page_no_key", "document_no_key"),
                name="compliance_unique_document_identity",
            ),
        ),
    ]
