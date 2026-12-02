"""Queue a synthetic translation and analysis through the normal local worker."""

from io import BytesIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from docx import Document

from automations.workflow_services import create_workflow_run
from awcenter.file_security import WORD_DOCUMENT_POLICY, validate_uploaded_file


class Command(BaseCommand):
    help = "Queue synthetic Word translation and analysis. Follow the run in the owner's Job Center."

    def add_arguments(self, parser):
        parser.add_argument("--owner-id", type=int, required=True)
        parser.add_argument("--direction", choices=("en2tr", "tr2en"), default="en2tr")

    def handle(self, *args, **options):
        owner = get_user_model().objects.filter(pk=options["owner_id"], is_active=True).first()
        if owner is None:
            raise CommandError("Select an active Job Center owner.")
        document = Document()
        if options["direction"] == "en2tr":
            document.add_heading("Revision history", level=1)
            document.add_paragraph("The first revision was approved.")
        else:
            document.add_heading("Revizyon geçmişi", level=1)
            document.add_paragraph("İlk revizyon onaylandı.")
        source = BytesIO()
        document.save(source)
        upload = SimpleUploadedFile(
            "synthetic-model-check.docx", source.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        validate_uploaded_file(upload, WORD_DOCUMENT_POLICY)
        workflow, _ = create_workflow_run(
            owner, "translate-and-analyze", {"translate_type": options["direction"]},
            upload, key=f"model-smoke-{uuid4()}",
        )
        self.stdout.write(f"Queued workflow {workflow.pk}. Check both steps and the model set in the private analysis report.")
