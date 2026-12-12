"""Authentication selection at the outbound Jira transport boundary."""

from pathlib import Path
from unittest.mock import patch

import requests
from jira import JIRAError
from django.test import SimpleTestCase, override_settings

from integrations.jira.client import JiraConfigurationError, JiraConnector


@override_settings(DEBUG=False, JIRA_VERIFY_SSL=True, JIRA_CERTIFICATE_FILE=Path("/missing-ca.pem"))
class JiraAuthenticationTests(SimpleTestCase):
    def test_issue_writes_do_not_retry_an_ambiguous_post_or_fetch_the_result_again(self):
        fields = {"project": {"key": "TEST"}, "issuetype": {"name": "Task"}, "summary": "Example"}
        for method in ("create_issue", "create_subtask_from_fields"):
            with self.subTest(method=method), patch("requests.sessions.Session.request") as send, \
                    patch("jira.resilientsession.time.sleep"):
                connector = JiraConnector("https://jira.example.test", "fixture-session")
                create = getattr(connector, method)
                read_retries = connector.jira._session.max_retries
                self.assertGreater(read_retries, 0)
                send.side_effect = requests.ConnectionError("Response lost")
                with self.assertRaises(requests.ConnectionError):
                    create(fields)
                self.assertEqual(connector.jira._session.max_retries, read_retries)
                self.assertEqual([call.args[0].upper() for call in send.call_args_list], ["POST"])
                send.reset_mock(side_effect=True)
                response = requests.Response()
                response.status_code = 201
                response._content = b'{"key":"TEST-1","id":"1","self":"https://jira.example.test/issue/1"}'
                send.return_value = response
                self.assertEqual(create(fields).key, "TEST-1")
                self.assertEqual(connector.jira._session.max_retries, read_retries)
                self.assertEqual([call.args[0].upper() for call in send.call_args_list], ["POST"])

    def test_assignee_fallback_requires_a_definite_field_rejection(self):
        connector = JiraConnector("https://jira.example.test", "fixture-session")
        fields = {"assignee": {"name": "example"}}
        for status in (None, 503, 400):
            error = JIRAError("Assignee field is not on this screen", status_code=status)
            with self.subTest(status=status), patch.object(
                connector.jira, "create_issue", side_effect=[error, "created"]
            ) as create:
                if status == 400:
                    self.assertEqual(connector.create_subtask_from_fields(fields, "example"), "created")
                    self.assertEqual(create.call_count, 2)
                    self.assertEqual(create.call_args.kwargs["fields"], {"customfield_28701": fields["assignee"]})
                else:
                    with self.assertRaises(JIRAError):
                        connector.create_subtask_from_fields(fields, "example")
                    create.assert_called_once()

    @patch("integrations.jira.client.JIRA")
    def test_pat_uses_bearer_transport_without_a_session_cookie(self, jira):
        JiraConnector("https://jira.example.test", personal_access_token="fixture-token-value")
        self.assertEqual(jira.call_args.kwargs["token_auth"], "fixture-token-value")
        self.assertIs(jira.call_args.kwargs["options"]["verify"], True)
        self.assertEqual(jira.call_args.kwargs["timeout"], 10)
        jira.return_value._session.cookies.set.assert_not_called()

    @patch("integrations.jira.client.JIRA")
    def test_session_uses_only_a_scoped_cookie(self, jira):
        JiraConnector("https://jira.example.test/jira", "fixture-session-value")
        self.assertNotIn("token_auth", jira.call_args.kwargs)
        jira.return_value._session.cookies.set.assert_called_once_with(
            "JSESSIONID", "fixture-session-value", domain="jira.example.test", path="/jira",
        )

    @patch("integrations.jira.client.JIRA")
    def test_ambiguous_or_invalid_credentials_fail_before_transport_initialization(self, jira):
        for credentials in (
            {}, {"jira_session_id": "fixture-session", "personal_access_token": "fixture-token"},
            {"personal_access_token": "fixture\x00token"},
        ):
            with self.subTest(keys=list(credentials)), self.assertRaises(ValueError):
                JiraConnector("https://jira.example.test", **credentials)
        jira.assert_not_called()

    @override_settings(JIRA_VERIFY_SSL=False)
    @patch("integrations.jira.client.JIRA")
    def test_pat_cannot_disable_tls_verification_in_production(self, jira):
        with self.assertRaises(JiraConfigurationError):
            JiraConnector("https://jira.example.test", personal_access_token="fixture-token-value")
        jira.assert_not_called()
