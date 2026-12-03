from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("compliance", "0006_document_identity"), ("orgs", "0005_panel_chapters")]
    operations = [
        migrations.AddField("compliancedocument", "panel_snapshot", models.JSONField(blank=True, default=dict, editable=False)),
        migrations.AddField("historicalcompliancedocument", "panel_snapshot", models.JSONField(blank=True, default=dict, editable=False)),
        migrations.AddField("importaudit", "warning_count", models.PositiveIntegerField(default=0)),
        migrations.AddField("importaudit", "warning_summary", models.JSONField(default=list)),
        migrations.CreateModel(
            name="DocumentPanel",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="panel_links", to="compliance.compliancedocument")),
                ("panel", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="compliance_panel_links", to="orgs.panel")),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("document", "panel"), name="compliance_unique_document_panel")]},
        ),
        migrations.CreateModel(
            name="DocumentAtaChapter",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ata", models.CharField(max_length=128)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ata_links", to="compliance.compliancedocument")),
                ("panel_chapter", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="compliance_ata_links", to="orgs.panelatachapter")),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("document", "ata"), name="compliance_unique_document_ata")]},
        ),
    ]
