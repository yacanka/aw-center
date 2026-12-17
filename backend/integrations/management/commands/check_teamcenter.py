"""Read-only check of the configured Teamcenter web tier."""

from django.core.management.base import BaseCommand, CommandError

from integrations.teamcenter.exceptions import TeamcenterError
from integrations.teamcenter.services import execute_with_client


class Command(BaseCommand):
    help = "Read the Teamcenter build and optionally verify one bounded Active Workspace search."

    def add_arguments(self, parser):
        parser.add_argument(
            "--search", action="store_true",
            help="Read a search term from standard input. Only the hit count is reported.",
        )

    def handle(self, *args, **options):
        term = ""
        if options["search"]:
            try:
                term = input().strip()
            except EOFError:
                term = ""
            if not 1 <= len(term) <= 512:
                raise CommandError("Supply 1 to 512 search characters on standard input.")

        def check(client):
            version = client.server_version()
            self.stdout.write(f"Teamcenter server version {version}")
            if term:
                page = client.search(term, limit=5)
                self.stdout.write(f"Active Workspace returned {len(page['results'])} hits on the first page.")

        try:
            execute_with_client(check)
        except TeamcenterError as error:
            raise CommandError(f"Teamcenter check failed ({type(error).__name__}).") from None
