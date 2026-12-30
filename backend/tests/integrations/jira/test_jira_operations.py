"""Exercise JIRA Data Center operations at the HTTP boundary without live credentials."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests
from django.test import SimpleTestCase, override_settings
from jira import JIRAError

from integrations.jira.client import JiraConnector
from integrations.jira.document_snapshot import DccSnapshotError, fetch_panels
from integrations.jira.watcher_fields import issue_detail_fields


def response(value, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = value if isinstance(value, bytes) else json.dumps(value).encode()
    result._content_consumed = True
    return result


def search_page(*keys, start=0, total=None):
    return response({
        "startAt": start, "total": len(keys) if total is None else total,
        "names": {"customfield_45004": "Classification", "summary": "Panel title"},
        "issues": [{"key": key, "fields": {"summary": key, "status": {"name": "Done"}}}
                   for key in keys],
    })


@override_settings(JIRA_VERIFY_SSL=True, JIRA_CERTIFICATE_FILE=Path("/missing-ca.pem"))
class JiraOperationTests(SimpleTestCase):
    def setUp(self):
        self.send = self.enterContext(patch("requests.sessions.Session.request"))
        self.connector = JiraConnector("https://jira.example.test/jira", "fixture-session")
        self.connector.set_issue("DOC-7")

    def test_dcc_uses_one_projected_search_preserving_parent_order(self):
        self.send.return_value = search_page("DOC-2", "DOC-5")
        parent = SimpleNamespace(fields=SimpleNamespace(
            subtasks=[SimpleNamespace(key="DOC-5"), SimpleNamespace(key="DOC-2")],
        ))
        panels = fetch_panels(self.connector, parent)
        self.send.assert_called_once()
        self.assertEqual([item.fields.summary for item in panels], ["DOC-5", "DOC-2"])
        self.assertEqual(self.send.call_args.args[1], "https://jira.example.test/jira/rest/api/2/search")
        params = self.send.call_args.kwargs["params"]
        self.assertIn("comment", params["fields"])
        self.assertIn("customfield_45004", params["fields"])
        self.assertNotIn("*all", params["fields"])
        self.assertNotIn("attachment", params["fields"])

    def test_dcc_refuses_missing_or_invalid_subtasks(self):
        self.send.return_value = search_page("DOC-2")
        parent = SimpleNamespace(fields=SimpleNamespace(
            subtasks=[SimpleNamespace(key="DOC-2"), SimpleNamespace(key="DOC-5")],
        ))
        with self.assertRaises(DccSnapshotError):
            fetch_panels(self.connector, parent)
        self.send.assert_called_once()
        parent.fields.subtasks = [SimpleNamespace(key='DOC-1" OR status = "Open')]
        with self.assertRaises(DccSnapshotError):
            fetch_panels(self.connector, parent)
        self.send.assert_called_once()

    def test_bulk_restores_order_and_duplicates_with_names_across_server_pages(self):
        self.send.side_effect = [
            search_page("DOC-1", total=2), search_page("DOC-2", start=1, total=2),
        ]
        issues = self.connector.get_issues_bulk(
            ["DOC-2", "DOC-1", "DOC-2"], include_field_names=True,
        )
        self.assertEqual([issue.key for issue in issues], ["DOC-2", "DOC-1", "DOC-2"])
        self.assertEqual(issues[0].raw["names"]["customfield_45004"], "Classification")
        self.assertIn({"id": "summary", "label": "Panel title", "value": "DOC-2"},
                      issue_detail_fields(issues[0]))
        self.assertEqual(self.connector.get_issue_key(), "DOC-7")
        calls = [call.kwargs["params"] for call in self.send.call_args_list]
        self.assertEqual([params["startAt"] for params in calls], [0, 1])
        self.assertEqual(calls[0]["expand"], "names")
        self.assertEqual(calls[0]["jql"].count("DOC-2"), 1)

    def test_bulk_validates_the_whole_batch_before_io_and_bounds_query_size(self):
        self.assertEqual(self.connector.get_issues_bulk([]), [])
        for keys in (["DOC-1", 'DOC-2") OR project = X'], ["DOC-1"] * 201, ["DOC-0"], ["DOC-1\n"]):
            with self.subTest(keys=keys[:2]), self.assertRaises(ValueError):
                self.connector.get_issues_bulk(keys)
        self.send.assert_not_called()
        keys = [f"DOC-{index}" for index in range(1, 201)]
        self.send.side_effect = [search_page(*keys[index:index+50]) for index in range(0, 200, 50)]
        self.assertEqual([i.key for i in self.connector.get_issues_bulk(keys)], keys)
        self.assertEqual(self.send.call_count, 4)

    def test_inconsistent_or_unexpected_results_never_look_complete(self):
        for pages in (
            [search_page("DOC-1")],
            [search_page("DOC-1", "DOC-1")],
            [search_page("DOC-1", "DOC-8")],
            [search_page("DOC-1", total=2), search_page(start=1, total=2)],
            [search_page("DOC-1", total=2), search_page("DOC-2", start=0, total=2)],
            [response({"issues": ["invalid"]})],
        ):
            self.send.side_effect = pages
            with self.subTest(length=len(pages)), self.assertRaises(JIRAError):
                self.connector.get_issues_bulk(["DOC-1", "DOC-2"])
        self.send.side_effect = [search_page("DOC-2")]
        issues = self.connector.get_issues_bulk(["DOC-1", "DOC-2"], allow_missing=True)
        self.assertIsNone(issues[0])
        self.assertEqual(issues[1].key, "DOC-2")

    def test_search_detects_an_exceeded_limit_instead_of_truncating_results(self):
        self.send.return_value = search_page("DOC-1", total=3)
        with self.assertRaises(JIRAError):
            self.connector.search_issues("project = DOC ORDER BY key ASC", max_items=2)
        self.send.assert_called_once()
        for query, limit in (("", 5), ("project = DOC", 0), ("project = DOC", 201)):
            with self.assertRaises(ValueError):
                self.connector.search_issues(query, max_items=limit)
        self.send.assert_called_once()

    def test_mutations_use_the_selected_key_and_exact_values_once_without_following_redirects(self):
        self.send.side_effect = [
            response(b"", 204), response(b"", 204), response({"id": "30"}, 201),
            response(b"", 204), response(b"", 201),
        ]
        self.connector.update_issue({"summary": "New title"})
        self.connector.transition_issue("11", fields={"resolution": {"id": "3"}})
        self.assertEqual(self.connector.add_comment("Reviewed")["id"], "30")
        self.connector.assign_issue("exact-user")
        self.connector.create_issue_link("Blocks", "DOC-8")
        expected = [
            ("PUT", "issue/DOC-7", {"fields": {"summary": "New title"}}),
            ("POST", "issue/DOC-7/transitions", {
                "transition": {"id": "11"}, "fields": {"resolution": {"id": "3"}},
            }),
            ("POST", "issue/DOC-7/comment", {"body": "Reviewed"}),
            ("PUT", "issue/DOC-7/assignee", {"name": "exact-user"}),
            ("POST", "issueLink", {
                "type": {"name": "Blocks"}, "inwardIssue": {"key": "DOC-7"},
                "outwardIssue": {"key": "DOC-8"},
            }),
        ]
        self.assertEqual(len(self.send.call_args_list), len(expected))
        for call, (method, path, payload) in zip(self.send.call_args_list, expected, strict=True):
            self.assertEqual(call.args, (method, f"https://jira.example.test/jira/rest/api/2/{path}"))
            self.assertEqual(call.kwargs["json"], payload)
            self.assertFalse(call.kwargs["allow_redirects"])

    def test_lost_or_redirected_writes_do_not_retry_or_change_read_policy(self):
        operations = (
            lambda: self.connector.update_issue({"summary": "New title"}),
            lambda: self.connector.transition_issue(11),
            lambda: self.connector.add_comment("Reviewed"),
            lambda: self.connector.assign_issue(None),
            lambda: self.connector.create_issue_link("Blocks", "DOC-8"),
        )
        retries = self.connector.jira._session.max_retries
        with patch("jira.resilientsession.time.sleep"):
            for operation in operations:
                self.send.reset_mock()
                self.send.side_effect = [requests.ConnectionError("Response lost"), response(b"", 307)]
                with self.assertRaises(requests.ConnectionError):
                    operation()
                with self.assertRaises(JIRAError):
                    operation()
                self.assertEqual(self.send.call_count, 2)
                self.assertEqual(self.connector.jira._session.max_retries, retries)

    def test_invalid_write_inputs_cannot_change_a_path_or_trigger_fuzzy_user_selection(self):
        for operation in (
            lambda: self.connector.update_issue({}),
            lambda: self.connector.transition_issue("Done"),
            lambda: self.connector.add_comment("   "),
            lambda: self.connector.assign_issue(""),
            lambda: self.connector.create_issue_link("Blocks", "DOC-8/other"),
            lambda: self.connector.create_issue_link("Blocks", "DOC-7"),
            lambda: self.connector.search_users(""),
            lambda: self.connector.search_users("name", max_results=0),
            lambda: self.connector.download_attachment("../42"),
        ):
            with self.assertRaises(ValueError):
                operation()
        self.send.assert_not_called()

    def test_workflow_user_and_paged_comment_reads_remain_bounded(self):
        self.send.side_effect = [
            response({"transitions": [{"id": "11", "name": "Complete"}]}),
            response([{"name": "example"}]),
            response({"startAt": 0, "total": 2, "comments": [{"id": "1"}]}),
            response({"startAt": 1, "total": 2, "comments": [{"id": "2"}]}),
            response({"changelog": {"startAt": 0, "total": 1, "histories": [{"id": "4"}]}}),
            response({"changelog": {"startAt": 0, "total": 9, "histories": [{"id": "4"}]}}),
        ]
        self.assertEqual(self.connector.get_transitions()[0]["id"], "11")
        self.assertEqual(self.connector.search_users("exam", max_results=10), [{"name": "example"}])
        self.assertEqual(self.connector.get_comments(), [{"id": "1"}, {"id": "2"}])
        self.assertEqual(self.connector.get_changelog(), [{"id": "4"}])
        with self.assertRaises(JIRAError):
            self.connector.get_changelog()
        params = [call.kwargs["params"] for call in self.send.call_args_list]
        self.assertEqual(params[0]["expand"], "transitions.fields")
        self.assertEqual(params[1]["username"], "exam")
        self.assertEqual(params[1]["maxResults"], 10)
        self.assertEqual([params[2]["startAt"], params[3]["startAt"]], [0, 1])
        self.assertEqual(params[4]["expand"], "changelog")

    def test_attachment_uses_fixed_origin_and_context_path_and_ignores_provider_urls(self):
        self.send.side_effect = [
            response({"id": "42", "size": 4, "filename": "Review #1.txt",
                      "content": "https://untrusted.invalid/not-allowed"}),
            response(b"data"),
        ]
        self.assertEqual(self.connector.download_attachment(42, max_bytes=4), b"data")
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args_list[0].args, (
            self.connector.jira._session, "GET",
            "https://jira.example.test/jira/rest/api/2/attachment/42",
        ))
        self.assertEqual(self.send.call_args.args, (
            self.connector.jira._session, "GET",
            "https://jira.example.test/jira/secure/attachment/42/Review%20%231.txt",
        ))
        self.assertTrue(all(call.kwargs["stream"] for call in self.send.call_args_list))
        self.assertTrue(all(not call.kwargs["allow_redirects"] for call in self.send.call_args_list))

    def test_attachment_rejects_traversal_size_mismatches_and_redirects(self):
        for metadata in (
            {"id": "42", "size": 4, "filename": "../outside"},
            {"id": "42", "size": 4, "filename": "%2e%2e%2foutside"},
            {"id": "42", "size": 5, "filename": "file.txt"},
            {"id": "43", "size": 1, "filename": "file.txt"},
        ):
            self.send.reset_mock()
            self.send.return_value = response(metadata)
            with self.assertRaises(JIRAError):
                self.connector.download_attachment("42", max_bytes=4)
            self.send.assert_called_once()
        for content in (response(b"", 302), response(b"extra"), response(b"few")):
            self.send.side_effect = [
                response({"id": "42", "size": 4, "filename": "file.txt"}), content,
            ]
            with self.assertRaises(JIRAError):
                self.connector.download_attachment("42", max_bytes=4)

    def test_attachment_stops_at_the_first_oversized_chunk_and_closes_the_response(self):
        body = response(b"")

        def chunks(chunk_size):
            yield b"abc"
            yield b"de"
            self.fail("A large download must be stopped immediately.")

        body.iter_content = chunks
        self.send.side_effect = [response({"id": "42", "size": 4, "filename": "file.txt"}), body]
        with patch.object(body, "close") as close:
            with self.assertRaises(JIRAError):
                self.connector.download_attachment("42")
            close.assert_called_once()
