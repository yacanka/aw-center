from django.db import migrations, models


RENAMED_FIELDS = {
    "name": "document_name",
    "number": "document_no",
    "issue": "document_issue",
}


def rename_mapping_targets(mapping):
    return {
        source: RENAMED_FIELDS.get(target, target) if isinstance(target, str) else target
        for source, target in mapping.items()
        if target != "path"
    }


def rename_draft_fields(snapshot):
    snapshot = dict(snapshot)
    snapshot.pop("path", None)
    for old, new in RENAMED_FIELDS.items():
        if old in snapshot:
            snapshot.setdefault(new, snapshot.pop(old))
    return snapshot


def rewrite_json_fields(apps, schema_editor):
    alias = schema_editor.connection.alias
    for model, field, rename in (
        ("DoorsImportMapping", "mapping", rename_mapping_targets),
        ("CoverPageNumberAllocation", "document_snapshot", rename_draft_fields),
    ):
        queryset = apps.get_model("compliance", model).objects.using(alias)
        last_id = None
        while True:
            page = queryset.order_by("pk")
            if last_id is not None:
                page = page.filter(pk__gt=last_id)
            rows = list(page.values_list("pk", field)[:500])
            if not rows:
                break
            for row_id, original in rows:
                if isinstance(original, dict):
                    updated = rename(original)
                    if updated != original:
                        queryset.filter(pk=row_id).update(**{field: updated})
            last_id = rows[-1][0]


class Migration(migrations.Migration):
    dependencies = [("compliance", "0004_revision_notification_identity")]
    operations = [
        migrations.RemoveConstraint(
            model_name="compliancedocument", name="compliance_unique_cover_page_document_name",
        ),
        migrations.RenameField("compliancedocument", "name", "document_name"),
        migrations.RenameField("compliancedocument", "number", "document_no"),
        migrations.RenameField("compliancedocument", "issue", "document_issue"),
        migrations.RemoveField("compliancedocument", "path"),
        migrations.RenameField("historicalcompliancedocument", "name", "document_name"),
        migrations.RenameField("historicalcompliancedocument", "number", "document_no"),
        migrations.RenameField("historicalcompliancedocument", "issue", "document_issue"),
        migrations.RemoveField("historicalcompliancedocument", "path"),
        migrations.AlterModelOptions(
            name="compliancedocument", options={"ordering": ["-created_at", "document_name", "id"]},
        ),
        migrations.AddConstraint(
            model_name="compliancedocument",
            constraint=models.UniqueConstraint(
                fields=("project", "cover_page", "document_name"),
                name="compliance_unique_cover_page_document_name",
            ),
        ),
        # Legacy path values are discarded. The reverse no-op lets disposable
        # test databases reset the schema, without claiming to recover data.
        migrations.RunPython(rewrite_json_fields, migrations.RunPython.noop),
    ]
