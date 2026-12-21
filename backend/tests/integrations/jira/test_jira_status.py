"""Watcher completion and reminder recipient selection share Jira semantics."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
from django.test import SimpleTestCase
from integrations.jira.client import JiraConnector, JiraSubtaskLimitExceeded


class JiraOpenSubtaskTests(SimpleTestCase):
    def test_done_category_and_terminal_fallbacks_do_not_receive_reminders(self):
        connector = JiraConnector.__new__(JiraConnector)
        connector.issue_key = "CHN-1"
        tasks = {
            "CHN-2": NS(fields=NS(status=NS(name="In Review", statusCategory=NS(key="indeterminate")))),
            "CHN-3": NS(fields=NS(status=NS(name="Accepted", statusCategory=NS(key="done")))),
            "CHN-4": NS(fields=NS(status=NS(name="Done"))),
            "CHN-5": NS(fields=NS(status=NS(name="Closed"))),
        }
        connector.jira = Mock()
        connector.jira.search_issues.side_effect = [list(tasks.values()), []]
        self.assertEqual(connector.get_open_subtask(), [tasks["CHN-2"]])

    def test_subtask_queries_respect_server_pages_and_check_the_boundary(self):
        connector = JiraConnector.__new__(JiraConnector)
        connector.issue_key = "CHN-1"
        connector.jira = Mock()
        task = NS(fields=NS(status=NS(name="Open")))
        connector.jira.search_issues.side_effect = [[task], [task], []]
        self.assertEqual(len(connector.get_open_subtask(2)), 2)
        self.assertEqual([call.kwargs["startAt"] for call in connector.jira.search_issues.call_args_list], [0, 1, 2])
        connector.jira.search_issues.side_effect = [[task], [task], [task]]
        with self.assertRaises(JiraSubtaskLimitExceeded):
            connector.get_open_subtask(2)
        connector.jira.issue.assert_not_called()

    def test_field_names_are_expanded_only_for_watcher_details(self):
        connector = JiraConnector.__new__(JiraConnector)
        connector.issue_key = "CHN-1"
        connector.jira = Mock()
        connector.get_issue()
        connector.jira.issue.assert_called_with("CHN-1")
        connector.get_issue(include_field_names=True)
        connector.jira.issue.assert_called_with("CHN-1", expand="names")
