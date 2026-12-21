"""Fresh installations opt into a catalog via import.

This replaces only the historical data insert. Already applied installations
retain their projects, primary keys and relationships without a data rewrite.
"""

from django.db import migrations


class Migration(migrations.Migration):
    replaces = [("orgs", "0002_seed_projects")]
    dependencies = [("orgs", "0001_baseline")]
    operations = []
