"""Authentication selection at the outbound Jira transport boundary."""

from pathlib import Path
from unittest.mock import call, patch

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

    def test_structured_assignee_error_replaces_only_the_assignee_once(self):
        connector = JiraConnector("https://jira.example.test", "fixture-session")
        common = {"summary": "Example", "labels": ["marker"], "priority": {"name": "Low"}}
        fields = {**common, "assignee": {"name": "example"}}
        response = requests.Response()
        response.status_code = 400
        response._content = b'{"errors":{"assignee":"Cannot be set"},"errorMessages":[]}'
        error = JIRAError("Cannot be set", status_code=400, response=response)
        with patch.object(connector.jira, "create_issue", side_effect=[error, "created"]) as create:
            self.assertEqual(connector.create_subtask_from_fields(fields, "example"), "created")
        self.assertEqual(fields, {**common, "assignee": {"name": "example"}})
        self.assertEqual(create.call_args_list, [
            call(fields=fields, prefetch=False),
            call(fields={**common, "customfield_28701": {"name": "example"}}, prefetch=False),
        ])

    def test_plain_text_field_validation_can_identify_the_assignee(self):
        response = requests.Response()
        response.status_code = 400
        response._content = b"Field 'assignee' cannot be set. It is not on the appropriate screen, or unknown."
        error = JIRAError(response.text, status_code=400, response=response)
        self.assertTrue(JiraConnector.is_default_assignee_error(error))

    def test_unrelated_or_ambiguous_rejections_do_not_repeat_a_post(self):
        connector = JiraConnector("https://jira.example.test", "fixture-session")
        fields = {"assignee": {"name": "example"}}
        for body in (
            b'{"errors":{"priority":"Field priority is unknown"}}',
            b'{"errors":{"assignee":"Invalid","priority":"Unknown"}}',
            b'{"errors":{"assignee":"Invalid"},"errorMessages":["Other error"]}',
            b'{"errors":null}',
        ):
            response = requests.Response()
            response.status_code = 400
            response._content = body
            error = JIRAError("Assignee field is not on this screen", status_code=400, response=response)
            with self.subTest(body=body):
                self.assert_single_subtask_write(connector, fields, error)
        for error in (
            JIRAError("Field priority is unknown", status_code=400),
            JIRAError("Field is not on this screen", status_code=400),
            JIRAError("Could not check assignee", status_code=400),
            requests.Timeout("Response lost"),
            requests.ConnectionError("Response lost"),
        ):
            with self.subTest(error=error):
                self.assert_single_subtask_write(connector, fields, error)

    def assert_single_subtask_write(self, connector, fields, error):
        with patch.object(connector.jira, "create_issue", side_effect=error) as create:
            with self.assertRaises(type(error)) as raised:
                connector.create_subtask_from_fields(fields, "example")
            self.assertIs(raised.exception, error)
            create.assert_called_once_with(fields=fields, prefetch=False)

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
