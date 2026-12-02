from io import StringIO

from django.core.management import call_command
from docx import Document

from jobs.models import Job
from jobs.tests.base import JobTestCase


class ModelSmokeTests(JobTestCase):
    def test_queues_a_synthetic_document_through_the_two_step_worker_recipe(self):
        output = StringIO()
        call_command("queue_model_smoke", owner_id=self.user.pk, stdout=output)
        job = Job.objects.get(owner=self.user)
        self.assertEqual(job.kind, "word.translate")
        self.assertEqual(job.workflow_run.total_steps, 2)
        self.assertIn(str(job.workflow_run.pk), output.getvalue())
        with job.input_file.open("rb") as source:
            self.assertEqual(Document(source).paragraphs[-1].text, "The first revision was approved.")
