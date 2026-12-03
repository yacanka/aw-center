from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, connections

from compliance.identity import document_identity
from compliance.models import ComplianceDocument


class Command(BaseCommand):
    help = "Check a Compliance database for conflicting document identities before migration."

    def add_arguments(self, parser):
        parser.add_argument("--database", choices=tuple(connections), default=DEFAULT_DB_ALIAS)

    def handle(self, *args, **options):
        seen = {}
        count = 0
        documents = ComplianceDocument.objects.using(options["database"]).order_by("project_id", "pk")
        for pk, project_id, name, cover, number in documents.values_list(
            "pk", "project_id", "document_name", "cover_page__number", "document_no",
        ).iterator(chunk_size=1000):
            key = (project_id, *document_identity(name, cover, number))
            previous = seen.setdefault(key, pk)
            if previous != pk:
                count += 1
                if count <= 20:
                    self.stderr.write(f"Duplicate identity: {previous} / {pk}")
        if count:
            raise CommandError(f"Resolve {count} duplicate document identities before migrating.")
        self.stdout.write("No conflicting compliance document identities found.")
