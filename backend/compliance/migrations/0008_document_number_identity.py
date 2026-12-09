from django.db import migrations, models


def verify_document_keys(apps, schema_editor):
    documents = apps.get_model("compliance", "ComplianceDocument").objects.using(schema_editor.connection.alias)
    rows = documents.order_by("project_id", "pk").values_list(
        "pk", "project_id", "document_name", "document_no", "document_name_key", "document_no_key",
    )
    seen = {}
    for pk, project, name, number, old_name_key, old_number_key in rows.iterator(chunk_size=1000):
        name_key = name.strip().casefold()
        number_key = (number or "").strip().casefold()
        key = (project, "number", number_key) if number_key else (project, "name", name_key)
        if key in seen:
            raise RuntimeError(
                f"Project {project}, duplicate {key[1]}: {seen[key]} / {pk}. "
                "Run check_compliance_identity and resolve the reported conflicts before migrating."
            )
        seen[key] = pk
        if (old_name_key, old_number_key) != (name_key, number_key):
            documents.filter(pk=pk).update(document_name_key=name_key, document_no_key=number_key)


class Migration(migrations.Migration):

    dependencies = [
        ('compliance', '0007_document_panels'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='compliancedocument',
            name='compliance_unique_document_identity',
        ),
        migrations.RunPython(verify_document_keys, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='compliancedocument',
            name='cover_page_no_key',
        ),
        migrations.AddIndex(
            model_name='compliancedocument',
            index=models.Index(fields=['project', 'document_name_key'], name='compliance_doc_name_lookup'),
        ),
        migrations.AddConstraint(
            model_name='compliancedocument',
            constraint=models.UniqueConstraint(condition=models.Q(('document_no_key', ''), _negated=True), fields=('project', 'document_no_key'), name='compliance_unique_doc_number'),
        ),
        migrations.AddConstraint(
            model_name='compliancedocument',
            constraint=models.UniqueConstraint(condition=models.Q(('document_no_key', '')), fields=('project', 'document_name_key'), name='compliance_uniq_unnumbered_name'),
        ),
    ]
