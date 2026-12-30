"""Contract checks for the Active Workspace profile and Teamcenter SOA."""

import json
from io import StringIO
from cryptography.fernet import Fernet
from django.core.management.base import CommandError
from integrations.connections import service
from integrations.probe_adapters import ProbeOutcome
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from requests import Response, Session
from requests.exceptions import ChunkedEncodingError
from rest_framework.test import APIClient

from integrations.teamcenter.client import TeamcenterClient
from integrations.teamcenter.exceptions import TeamcenterProtocolError
from integrations.teamcenter.models import ModelReference, PropertyUpdate
from integrations.teamcenter.services import build_client_config


def reply(data, status=200):
    response = Response()
    response.status_code = status
    response._content = json.dumps(data).encode()
    response._content_consumed = True
    return response


SESSION = json.dumps({"jsessionid": "test-session", "xsrf_token": "test%2Btoken", "_csrf": "test-cookie"})


@override_settings(
    INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode(),
    TEAMCENTER_BASE_URL="https://tc.example.test/tc",
    TEAMCENTER_SERVICE_ROOT="RestServices",
)
class ConnectorTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="reader", is_staff=True)
        self.client.force_authenticate(self.user)
        self.connect()
        self.post = self.enterContext(patch.object(Session, "post", autospec=True))
        self.post.return_value = reply({"serverVersion": "V2506.0.1", "private": "internal"})

    def connect(self):
        version = service.start_validation(self.user, "teamcenter", SESSION)
        self.assertTrue(service.finish_validation(self.user, "teamcenter", version, True))

    def request(self, name, **data):
        return self.client.post(reverse("teamcenter_" + name), data, format="json")

    def test_workflow_separates_stages_from_release_statuses_in_one_read(self):
        self.post.return_value = reply({"modelObjects": {"R": {"props": {
            "process_stage_list": {"dbValues": ["P"], "uiValues": ["Review"]},
            "release_status_list": {"dbValues": [], "uiValues": []},
        }}}})
        response = self.request("workflow_status", uid="R", type="ItemRevision")
        self.assertEqual(response.data, {"stages": [{"uid": "P", "label": "Review"}], "release_statuses": []})
        self.post.assert_called_once()
        self.post.return_value = reply({"modelObjects": {"R": {"props": {}}}})
        self.assertEqual(self.request("workflow_status", uid="R").status_code, 502)

    @override_settings(TEAMCENTER_FMS_FILES_URL="https://files.example.test/fmsRest/v1/files/")
    @patch.object(Session, "send", autospec=True)
    def test_download_checks_membership_and_keeps_ticket_and_session_out_of_browser(self, send):
        self.post.side_effect = [
            reply({"modelObjects": {"D": {"props": {"ref_list": {"dbValues": ["F", "G"]}}}}}),
            reply({"modelObjects": {"F": {"type": "ImanFile", "props": {
                "original_file_name": {"dbValues": ["drawing.pdf"]},
            }}}}),
            reply({"tickets": [[{"uid": "F", "type": "ImanFile"}], ["opaque+sample="]]}),
        ]
        response = Response()
        response.status_code = 200
        response._content = b"sample data"
        response._content_consumed = True
        send.return_value = response
        result = self.request("download_dataset", dataset={"uid": "D", "type": "Dataset"}, file_uid="F")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.content, b"sample data")
        self.assertIn("drawing.pdf", result["Content-Disposition"])
        self.assertEqual(result["Cache-Control"], "no-store")
        self.assertNotIn("opaque", str(result.headers))
        self.assertTrue(self.post.call_args.args[1].endswith("/Core-2006-03-FileManagement/getFileReadTickets"))
        request = send.call_args.args[1]
        self.assertEqual(request.url, "https://files.example.test/fmsRest/v1/files/opaque%2Bsample%3D")
        self.assertFalse(send.call_args.kwargs["allow_redirects"])
        for name in ("Cookie", "X-XSRF-TOKEN", "Authorization"):
            self.assertNotIn(name, request.headers)

    @override_settings(TEAMCENTER_FMS_FILES_URL="https://files.example.test/files")
    @patch.object(Session, "get", autospec=True)
    def test_rejects_unbound_ticket_or_invalid_download_without_disclosing_ticket(self, get):
        for ticket, status, headers in (
            ({"other": "private-example"}, 200, {}),
            ({"F": "../traversal"}, 200, {}),
            ({"F": "private-example"}, 302, {"Location": "https://other.example.test/"}),
            ({"F": "private-example"}, 200, {"Content-Type": "text/html"}),
            ({"F": "private-example"}, 200, {"Content-Length": "123"}),
            ({"F": "private-example"}, 200, {"Content-Length": str(11 * 1024 * 1024)}),
        ):
            with self.subTest(status=status, headers=headers):
                self.post.side_effect = [
                    reply({"modelObjects": {"D": {"props": {"ref_list": {"dbValues": ["F"]}}}}}),
                    reply({"modelObjects": {"F": {"type": "ImanFile", "props": {
                        "original_file_name": {"dbValues": ["valid.pdf"]},
                    }}}}),
                    reply({"tickets": ticket}),
                ]
                get.reset_mock()
                get.return_value = reply({}, status)
                get.return_value.headers.update(headers)
                result = self.request("download_dataset", dataset={"uid": "D"})
                self.assertEqual(result.status_code, 502)
                self.assertNotIn("private-example", str(result.data))
                self.assertEqual(get.call_count, int(ticket.get("F") == "private-example"))

    @override_settings(TEAMCENTER_FMS_FILES_URL="https://files.example.test/files")
    def test_download_refuses_unrelated_or_ambiguous_files_before_minting_tickets(self):
        for opts in ({}, {"file_uid": "other"}):
            self.post.return_value = reply({"modelObjects": {"D": {"props": {"ref_list": {"dbValues": ["A", "B"]}}}}})
            result = self.request("download_dataset", dataset={"uid": "D"}, **opts)
            self.assertEqual(result.status_code, 400)
        self.assertEqual(self.post.call_count, 2)

    def test_both_reads_require_staff_and_downloading_requires_an_explicit_https_root(self):
        for url in ("", "https://user:pass@example.test", "http://files.example.test/files"):
            with self.settings(TEAMCENTER_FMS_FILES_URL=url):
                self.assertEqual(self.request("download_dataset", dataset={"uid": "D"}).status_code, 503)
        self.user.is_staff = False
        for name in ("workflow_status", "download_dataset"):
            self.assertEqual(self.request(name).status_code, 403)
        self.post.assert_not_called()

    def test_probe_validates_cookie_session_and_only_returns_version_and_status(self):
        cookies = {}

        def inspect(session, url, **kwargs):
            cookies.update(session.cookies.get_dict())
            self.assertEqual(session.headers["X-XSRF-TOKEN"], "test+token")
            self.assertFalse(kwargs["allow_redirects"])
            self.assertTrue(kwargs["verify"])
            self.assertEqual(url, "https://tc.example.test/tc/RestServices/Core-2007-01-Session/getTCSessionInfo")
            return self.post.return_value

        self.post.side_effect = inspect
        response = self.request("probe")
        self.post.assert_called_once()
        self.assertEqual(cookies, {
            "JSESSIONID": "test-session", "XSRF-TOKEN": "test%2Btoken", "_csrf": "test-cookie",
        })
        self.assertEqual(response.data, {
            "connected": True, "service_root": "RestServices", "server_version": "V2506.0.1",
        })

    def test_probe_never_reports_success_for_expired_or_invalid_sessions(self):
        for payload, status in [({}, 302), ({"message": "internal"}, 200), ({}, 403),
                                ({"className": "com.teamcenter.soa.exceptions.InvalidUserException"}, 200)]:
            self.post.return_value = reply(payload, status)
            with self.subTest(status=status):
                if service.connection_status(self.user, "teamcenter")["state"] == "disconnected":
                    self.connect()
                response = self.request("probe")
                self.assertEqual(response.status_code, 502)
                self.assertNotIn("internal", str(response.data))

    def test_only_catalog_services_can_use_the_session(self):
        with TeamcenterClient(build_client_config(SESSION)) as client:
            for path in ("https://other.example/test", "../other", "unknown/service"):
                with self.assertRaises(TeamcenterProtocolError):
                    client.call(path, {}, idempotent=True)
        self.post.assert_not_called()

    def test_diagnostic_checks_only_the_web_tier(self):
        output = StringIO()
        with patch("integrations.management.commands.check_teamcenter.probe_teamcenter",
                   return_value=ProbeOutcome("available", "private")):
            call_command("check_teamcenter", stdout=output)
        self.assertIn("reachable", output.getvalue())
        self.assertNotIn("private", output.getvalue())
        with self.assertRaisesMessage(CommandError, "Integration Hub"):
            call_command("check_teamcenter", "--search")
        self.post.assert_not_called()

    def test_automation_iterator_bounds_and_duplicate_page_detection(self):
        def page(*uids):
            return reply({"totalFound": 10, "plain": list(uids), "modelObjects": {uid: {} for uid in uids}})

        self.post.side_effect = [page("A", "B"), page("C"), page("A"), page("A")]
        with TeamcenterClient(build_client_config(SESSION)) as client:
            hits = list(client.iter_search("part", maximum=3, page_size=2))
            self.assertEqual([hit["uid"] for hit in hits], ["A", "B", "C"])
            self.assertEqual(self.post.call_args.kwargs["json"]["body"]["searchInput"]["maxToReturn"], 1)
            with self.assertRaises(TeamcenterProtocolError):
                list(client.iter_search("part", maximum=5, page_size=1))

    def test_stream_failure_is_sanitized_and_closed(self):
        self.post.return_value = Mock(status_code=200, headers={})
        self.post.return_value.iter_content.side_effect = ChunkedEncodingError("internal")
        response = self.request("probe")
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("internal", str(response.data))
        self.post.return_value.close.assert_called_once()

    def test_search_preserves_hit_order_handles_escaped_cells_and_excludes_related_models(self):
        self.post.return_value = reply({"totalFound": 8, "ServiceData": {
            "plain": ["B", "A"],
            "modelObjects": {
                "A": {"type": "Item", "props": {"object_name": {"dbValues": ["Part"]}}},
                "B": {"type": "ItemRevision", "props": {
                    "awp0CellProperties": {"dbValues": [r"Revision\:C", r"Name\:A\:B", "invalid"]},
                    "release_status_list": {"dbValues": ["X"], "uiValues": ["Released"]},
                }},
                "X": {"type": "ReleaseStatus", "private": "unrelated"},
            },
        }})
        response = self.request("search", text="  Part  ", start=2, limit=2)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["next_start"], 4)
        first, second = response.data["results"]
        self.assertEqual((first["uid"], first["name"], first["revision"]), ("B", r"A\:B", "C"))
        self.assertEqual(first["statuses"], ["Released"])
        self.assertEqual(second["name"], "Part")
        self.assertNotIn("unrelated", str(response.data))
        self.assertTrue(self.post.call_args.args[1].endswith(
            "/RestServices/Internal-AWS2-2025-06-Finder/performSearchViewModel6"
        ))
        body = self.post.call_args.kwargs["json"]["body"]
        search = body["searchInput"]
        self.assertEqual(search["providerName"], "Awp0FullTextSearchProvider")
        self.assertEqual(search["searchCriteria"]["searchString"], "Part")
        self.assertEqual((search["maxToLoad"], search["maxToReturn"], search["startIndex"]), (2, 2, 2))
        self.assertIn("awp0CellProperties", search["attributesToInflate"])

    def test_empty_search_and_malformed_data_are_distinct(self):
        self.post.return_value = reply({"totalFound": 0, "serviceData": {}})
        self.assertEqual(self.request("search", text="missing").data, {
            "total": 0, "results": [], "start": 0, "next_start": None,
        })
        for data in ({"plain": ["missing"]}, {"plain": "invalid"}, {"partialErrors": ["private"]}):
            self.post.return_value = reply({"serviceData": data})
            response = self.request("search", text="missing")
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("private", str(response.data))

    def test_related_pages_use_one_batch_and_request_only_related_ids(self):
        self.post.side_effect = [
            reply({"modelObjects": {"A": {"props": {"revision_list": {"dbValues": ["B", "C", "B"]}}}}}),
            reply({"modelObjects": {"C": {"type": "ItemRevision"}}}),
        ]
        response = self.request("related", object={"uid": "A"}, relation="revision_list", start=1, limit=1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total"], 2)
        self.assertEqual(response.data["results"][0]["uid"], "C")
        self.assertIsNone(response.data["next_start"])
        first, second = self.post.call_args_list
        self.assertEqual(first.kwargs["json"]["body"]["attributes"], ["revision_list"])
        self.assertEqual(second.kwargs["json"]["body"], {"uids": ["C"]})
        self.assertIs(first.args[0], second.args[0])

    def test_compare_distinguishes_changed_empty_and_unavailable(self):
        self.post.return_value = reply({"modelObjects": {
            "A": {"props": {"name": {"dbValues": ["a"]}, "status": {"dbValues": []}}},
            "B": {"props": {"name": {"dbValues": ["b"]}, "status": {"dbValues": []}}},
        }})
        response = self.request("compare", objects=[{"uid": "A"}, {"uid": "B"}],
                                properties=["name", "status", "unknown"])
        self.assertEqual([row["changed"] for row in response.data["rows"]], [True, False, None])
        self.post.assert_called_once()

    def test_item_query_and_where_used_contracts(self):
        self.post.return_value = reply({"output": []})
        self.assertEqual(self.request("get_item", item_id="P", revision="A").status_code, 200)
        self.assertEqual(self.post.call_args.kwargs["json"]["body"],
                         {"infos": [{"itemId": "P", "revIds": ["A"]}], "nRev": 1})
        self.assertTrue(self.post.call_args.args[1].endswith("Core-2007-01-DataManagement/getItemFromId"))
        self.assertEqual(self.request("where_used", objects=[{"uid": "B"}], levels=3,
                                      precise=True, rule_uid="R").status_code, 200)
        self.assertEqual(self.post.call_args.kwargs["json"]["body"], {
            "objects": [{"uid": "B", "type": "WorkspaceObject"}], "whereUsedPrecise": True,
            "rule": {"uid": "R", "type": "RevisionRule"}, "numLevels": 3,
        })
        self.assertEqual(self.client.get(reverse("teamcenter_saved_queries")).status_code, 200)
        self.assertTrue(self.post.call_args.args[1].endswith("Query-2006-03-SavedQuery/getSavedQueries"))
        self.assertEqual(self.request("execute_query", query_uid="Q", entries=["Name"],
                                      values=["P*"], maximum=10).status_code, 200)
        self.assertTrue(self.post.call_args.args[1].endswith("Query-2008-06-SavedQuery/executeSavedQueries"))
        self.assertEqual(self.post.call_args.kwargs["json"]["body"]["queryInput"][0]["maxNumToReturn"], 10)

    def test_invalid_inputs_and_anonymous_requests_do_not_contact_teamcenter(self):
        for name, body in (
            ("search", {"text": " "}), ("search", {"text": "x", "start": -1}),
            ("search", {"text": "x", "limit": 101}),
            ("related", {"object": {"uid": "x"}, "relation": "arbitrary"}),
            ("where_used", {"objects": [{"uid": "x"}], "levels": 6}),
            ("compare", {"objects": [{"uid": "x"}] * 2, "properties": ["name"]}),
            ("get_item", {"item_id": "P", "revision": "B", "count": 2}),
        ):
            with self.subTest(name=name, body=body):
                self.assertEqual(self.request(name, **body).status_code, 400)
        self.client.force_authenticate(None)
        for name in ("search", "related", "compare", "get_item", "where_used", "probe"):
            self.assertEqual(self.request(name).status_code, 403)
        self.post.assert_not_called()

    def test_write_requires_receipt_for_each_uid_and_is_not_retried(self):
        updates = {ModelReference(uid): [PropertyUpdate.many("object_name", ["Part"])] for uid in ("A", "B")}
        with TeamcenterClient(build_client_config(SESSION)) as client:
            for response in (reply({}, 503), reply({"updated": ["B"]}), reply({})):
                self.post.return_value = response
                with self.assertRaises(TeamcenterProtocolError):
                    client.set_properties(updates)
            self.post.return_value = reply({"ServiceData": {"updated": ["A", "B"]}})
            client.set_properties(updates)
        self.assertEqual(self.post.call_count, 4)
        self.assertTrue(self.post.call_args.args[1].endswith("Core-2010-09-DataManagement/setProperties"))
        self.assertEqual(len(self.post.call_args.kwargs["json"]["body"]["info"]), 2)
