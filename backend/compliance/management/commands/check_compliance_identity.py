from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, connections

from compliance.identity import identity_key, panel_key
from compliance.models import ComplianceDocument


class Command(BaseCommand):
    help = "Check a Compliance database for conflicting document identities."

    def add_arguments(self, parser):
        parser.add_argument("--database", choices=tuple(connections), default=DEFAULT_DB_ALIAS)

    def handle(self, *args, **options):
        seen = {}
        count = 0
        documents = ComplianceDocument.objects.using(options["database"]).prefetch_related("panel_links").order_by(
            "project_id", "pk",
        )
        for doc in documents.iterator(chunk_size=400):
            pk, project_id = doc.pk, doc.project_id
            ids = [link.panel_id for link in doc.panel_links.all()]
            if not ids and not doc.panel_snapshot and doc.panel_id is not None:
                ids.append(doc.panel_id)
            key = (project_id, *identity_key(doc.document_name, doc.document_no, doc.company, panel_key(ids)))
            previous = seen.setdefault(key, pk)
            if previous != pk:
                count += 1
                if count <= 20:
                    self.stderr.write(f"Project {project_id}, duplicate {key[1]}: {previous} / {pk}")
        if count:
            raise CommandError(f"Resolve {count} duplicate document identities.")
        self.stdout.write("No conflicting compliance document identities found.")
