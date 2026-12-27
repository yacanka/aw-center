"""DCC JIRA snapshot project-resolution tests."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from jobs.contracts import JobExecutionFailure
from projects.registry import GOKBEY_DCC_CONTROLLER
from projects.types import ProjectDefinition

from integrations.jira.document_snapshot import DccSnapshotError, build_panel_values, capture_dcc_snapshot
from integrations.jira.document_job import load_snapshot, render_snapshot
from integrations.jira.service.text_parsing import extract_text_from_text
from integrations.jira.services.template_resolver import DccTemplateNotFoundError, InvalidDccTemplateNameError


class DccDocumentSnapshotTests(SimpleTestCase):
    def test_invalid_snapshot_identifies_format_without_exposing_content(self):
        for payload, detail in (("[]", "incomplete"), ('{"private":', "decode")):
            with self.subTest(payload=payload), self.assertRaises(JobExecutionFailure) as caught:
                source = Mock()
                source.read_text.return_value = payload
                load_snapshot(source)
            self.assertEqual(caught.exception.code, "DCC_SNAPSHOT_INVALID")
            self.assertIn(detail, str(caught.exception))
            self.assertNotIn("private", str(caught.exception))

    @patch("integrations.jira.document_job.rendering_project")
    @patch("integrations.jira.document_job.resolve_dcc_template_path")
    def test_template_resolution_distinguishes_configuration_and_missing_file(self, resolve, _project):
        for error, detail in ((DccTemplateNotFoundError("private"), "missing"),
                              (InvalidDccTemplateNameError("private"), "name")):
            resolve.side_effect = error
            with self.subTest(error=type(error)), self.assertRaises(JobExecutionFailure) as caught:
                render_snapshot({}, Mock())
            self.assertEqual(caught.exception.code, "DCC_TEMPLATE_UNAVAILABLE")
            self.assertIn(detail, str(caught.exception))
            self.assertNotIn("private", str(caught.exception))

    @patch("integrations.jira.document_snapshot.panel_fields", return_value=({}, None, None))
    def test_panel_classification_follows_the_configured_controller(self, extract_fields):
        panel = SimpleNamespace(fields={"summary": "Panel"})
        for controller, expected in ((None, False), (GOKBEY_DCC_CONTROLLER, True)):
            with self.subTest(controller=controller):
                project = ProjectDefinition(slug="custom", dcc_controller=controller)
                build_panel_values([panel], project)
                extract_fields.assert_called_with(panel.fields, expected)

    def test_multiple_resolved_projects_are_rejected_as_ambiguous(self):
        connector = Mock()
        connector.current_user.return_value = {"name": "jira-user"}
        connector.get_issue.return_value = SimpleNamespace(fields=SimpleNamespace(components=[]))
        definitions = (SimpleNamespace(slug="ozgur"), SimpleNamespace(slug="hys"))

        with (
            patch("integrations.jira.document_snapshot.validate_parent_issue"),
            patch(
                "integrations.jira.document_snapshot.resolve_projects_from_jira_components",
                return_value=definitions,
            ),
            self.assertRaises(DccSnapshotError) as raised,
        ):
            capture_dcc_snapshot(connector, "CHN-42", SimpleNamespace())

        self.assertEqual(raised.exception.code, "DCC_PROJECT_AMBIGUOUS")

    def test_missing_legacy_comment_markers_do_not_create_partial_values(self):
        self.assertEqual(extract_text_from_text("unstructured", "Start: ", " End"), "")
        self.assertEqual(extract_text_from_text("unstructured", "", " End"), "")
        self.assertEqual(extract_text_from_text("unstructured", "Start: ", ""), "")
