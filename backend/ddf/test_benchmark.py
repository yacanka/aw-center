from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class AssessmentBenchmarkTests(SimpleTestCase):
    @patch("ddf.management.commands.benchmark_ddf_assessment.getpass", return_value="test-owner-token")
    @patch("ddf.management.commands.benchmark_ddf_assessment.request_assessment")
    @patch("ddf.management.commands.benchmark_ddf_assessment.assessment_prompt")
    def test_counts_valid_synthetic_replies_and_reports_failed_batch(self, prompt, upstream, _token):
        prompt.side_effect = lambda comments: str(len(comments))
        upstream.side_effect = lambda count, *, token: ", ".join(["Bilgi Görüşü"] * int(count)) if count == "5" else "invalid"
        out, error = StringIO(), StringIO()
        with self.assertRaises(CommandError):
            call_command("benchmark_ddf_assessment", runs=1, stdout=out, stderr=error)
        self.assertEqual([len(call.args[0]) for call in prompt.call_args_list], [5, 100])
        self.assertIn("typical: 1/1 valid", out.getvalue())
        self.assertIn("long: 0/1 valid", out.getvalue())
        self.assertIn("ASSESSMENT_RESPONSE_INVALID", error.getvalue())
