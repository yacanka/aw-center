"""Measure the configured assessment provider with synthetic comments only."""

from getpass import GetPassWarning, getpass
from statistics import median
from time import perf_counter
from warnings import catch_warnings, simplefilter

from django.core.management.base import BaseCommand, CommandError

from ddf.assessment_policy import DdfPolicyConfigurationError, assessment_prompt
from ddf.views import REVIEW_TYPES
from integrations.assessment import AssessmentServiceError, request_assessment


class Command(BaseCommand):
    help = "Measure typical (5) and long (100 comments) synthetic DDF requests without saving records."

    def add_arguments(self, parser):
        parser.add_argument("--runs", type=int, choices=range(1, 11), default=3)

    def handle(self, *args, **options):
        try:
            with catch_warnings():
                simplefilter("error", GetPassWarning)
                token = getpass("AI Chat token: ").strip()
        except (EOFError, GetPassWarning):
            raise CommandError("Run the benchmark from a terminal with hidden input.") from None
        if not token:
            raise CommandError("An AI Chat token is required.")
        failures = 0
        for label, size in (("typical", 5), ("long", 100)):
            elapsed = []
            successful = 0
            for _ in range(options["runs"]):
                comments = [f"\n{index + 1}) Please clarify revision {index + 1} in the document.\n"
                            for index in range(size)]
                try:
                    prompt = assessment_prompt(comments)
                except DdfPolicyConfigurationError as error:
                    raise CommandError(error.default_code) from None
                start = perf_counter()
                try:
                    result = [part.strip() for part in request_assessment(prompt, token=token).split(",")]
                    if len(result) == size and all(part in REVIEW_TYPES for part in result):
                        successful += 1
                    else:
                        self.stderr.write(f"{label}: ASSESSMENT_RESPONSE_INVALID")
                except AssessmentServiceError as error:
                    if error.code == "ASSESSMENT_CONFIGURATION_ERROR":
                        raise CommandError(error.code) from None
                    self.stderr.write(f"{label}: {error.code}")
                elapsed.append(perf_counter() - start)
            failures += len(elapsed) - successful
            self.stdout.write(f"{label}: {successful}/{len(elapsed)} valid; "
                              f"median={median(elapsed):.3f}s max={max(elapsed):.3f}s")
        if failures:
            raise CommandError(f"{failures} synthetic assessment requests failed.")
