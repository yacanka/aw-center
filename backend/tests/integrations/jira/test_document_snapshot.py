"""DCC JIRA snapshot project-resolution tests."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from projects.registry import GOKBEY_DCC_CONTROLLER
from projects.types import ProjectDefinition

from integrations.jira.document_snapshot import DccSnapshotError, build_panel_values, capture_dcc_snapshot
from integrations.jira.service.text_parsing import extract_text_from_text


class DccDocumentSnapshotTests(SimpleTestCase):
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
