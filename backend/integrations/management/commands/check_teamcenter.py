"""Check Teamcenter availability without using personal sessions."""

from django.core.management.base import BaseCommand, CommandError

from integrations.probe_adapters import probe_teamcenter
from integrations.teamcenter.config import integration_status


class Command(BaseCommand):
    help = "Check Teamcenter configuration and web tier availability without credentials."

    def add_arguments(self, parser):
        parser.add_argument("--search", action="store_true", help="Search has moved to Developer > Teamcenter.")

    def handle(self, *args, **options):
        if options["search"]:
            raise CommandError("Connect in Integration Hub and run Search in Developer > Teamcenter.")
        if not integration_status()["configured"]:
            raise CommandError("Teamcenter configuration is missing or invalid.")
        result = probe_teamcenter()
        if result.status != "available":
            raise CommandError(result.detail)
        self.stdout.write("Teamcenter web tier is reachable. Verify your session in Integration Hub.")
