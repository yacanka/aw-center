"""Read-only validation, including installations without any projects."""

from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, ProgrammingError
from rest_framework.exceptions import ValidationError

from projects.catalog import project_data, validate_data
from projects.configuration import catalog_queryset, normalize_component


class Command(BaseCommand):
    help = "Check the integrity of stored project definitions without changing them."

    def handle(self, *args, **options):
        try:
            for project in catalog_queryset():
                try:
                    validate_data(project_data(project))
                except ValidationError as error:
                    raise CommandError(f"Invalid catalog entry: {project.slug}") from error
                if project.group_id and not project.group:
                    raise CommandError(f"Invalid project group: {project.slug}")
                if any(c.normalized != normalize_component(c.name) for c in project.component_names.all()):
                    raise CommandError(f"Invalid component index: {project.slug}")
        except (OperationalError, ProgrammingError) as error:
            raise CommandError("Project tables unavailable. Run migrations first.") from error
        self.stdout.write(self.style.SUCCESS("Project registry integrity check passed."))
