"""Regression tests for the DocProof integration helpers."""

from unittest.mock import Mock, patch

import requests
from django.test import SimpleTestCase, override_settings
from requests.exceptions import RequestException, Timeout

from integrations import docproof_views as views
from integrations.docproof import (
    DocProofPublishedRevisionUnavailable, PublishedRevision, get_revision_history, get_workflow_status,
    base_url, configure_client, DocProofSessionRejected, search_document_issue,
    validate_connection,
)


class DocProofHelperTests(SimpleTestCase):
    """Verify DocProof parsing helpers preserve the public response behavior."""

    def test_find_latest_edms_object_id_uses_highest_pr_number(self):
        entries = [
            {"content": {"properties": {"pr_status": "DRAFT", "pr_no": 9, "id": "draft"}}},
            {"content": {"properties": {"pr_status": "EDMS", "pr_no": 1, "id": "old"}}},
            {"content": {"properties": {"pr_status": "EDMS", "pr_no": 3, "id": "new"}}},
        ]

        self.assertEqual(views.find_latest_edms_object_id(entries), "new")

    def test_find_document_issue_supports_existing_docproof_types(self):
        entries = [
            {"content": {"type": "ignored", "properties": {"issue": 1}}},
            {"content": {"type": "dprf_cdcp_document", "properties": {"issue": 7}}},
        ]

        self.assertEqual(views.find_document_issue(entries), 7)

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    def test_session_cookie_uses_only_the_configured_host_and_path(self):
        client = Mock()
        configure_client(client, "opaque.session")
        client.cookies.set.assert_called_once_with(
            "JSESSIONID", "opaque.session", domain="docproof.example.test", path="/proof", secure=True,
        )
        with self.assertRaises(DocProofSessionRejected):
            configure_client(client, "invalid; cookie=value")


class DocProofSearchTests(SimpleTestCase):
    """Verify the search flow without calling the external DocProof service."""

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    def test_incomplete_search_or_folder_is_never_a_publication_verdict(self):
        for pages in (
            [{"total": 2, "entries": [{"content": {"properties": {"pr_status": "DRAFT"}}}]}],
            [{"total": 2, "entries": self.search_entries()}],
            [{"total": 1, "entries": self.search_entries()}, {"total": 2, "entries": self.document_entries(1)}],
            [{"total": 1, "entries": self.search_entries()},
             {"entries": self.document_entries(1) + self.document_entries(2)}],
            [{"total": 1, "entries": self.search_entries(),
              "links": [{"rel": "next", "href": "https://other.example.test/path?page=2"}]}],
        ):
            with self.subTest(pages=pages), patch("integrations.connections.service.require_credential",
                                                   return_value=("demo", 1)):
                with patch("requests.Session.get", self.build_client(pages).get) as get:
                    response = views.search_response("ABC-123", owner=Mock())
                status = pages[0]["entries"][0]["content"]["properties"]["pr_status"]
                expected = ("DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE" if status == "EDMS"
                            else "DOCPROOF_INCOMPLETE_RESULTS")
                self.assertEqual(response.data["code"], expected)
                self.assertEqual(get.call_count, len(pages))

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    def test_only_a_complete_search_can_rule_out_an_edms_record_on_a_later_page(self):
        draft = {"content": {"properties": {"pr_status": "DRAFT", "pr_no": 8, "id": "8"}}}
        client = self.build_client([
            {"total": 2, "entries": [draft], "links": [{"rel": "next", "href": "?items-per-page=1&page=2"}]},
            {"total": 2, "entries": self.search_entries()},
            {"entries": self.document_entries("05")},
        ])
        self.assertEqual(views.search_issue_number("TD-42/A", client), (5, None))
        self.assertEqual(client.get.call_args_list[1].kwargs["params"], {
            "inline": "true", "input_document_number": "TD-42", "items-per-page": "1", "page": "2",
        })
        self.assertEqual(views.search_issue_number("TD-42", self.build_client([{"total": 0, "entries": []}])),
                         (None, "missing"))

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    def test_never_follow_a_page_that_changes_search_identity_or_skips_records(self):
        for href in ("?page=1", "?page=3", "?page=2&input_document_number=other", "?page=2&items-per-page=20",
                     "?page=2&page=2", "?page=2&token=example", "/other?page=2"):
            with self.subTest(href=href):
                client = self.build_client([{
                    "total": 2, "entries": self.search_entries(), "links": [{"rel": "next", "href": href}],
                }])
                with self.assertRaises(DocProofPublishedRevisionUnavailable):
                    views.search_issue_number("T", client)
                self.assertEqual(client.get.call_count, 1)

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    def test_search_reads_the_next_page_before_selecting_the_latest_folder(self):
        client = self.build_client([
            {"total": 2, "entries": self.search_entries(), "links": [{"rel": "next", "href": "?page=2"}]},
            {"total": 2, "entries": [{"content": {"properties": {"pr_status": "EDMS", "pr_no": 3, "id": "77"}}}]},
            {"entries": self.document_entries(8)},
        ])
        self.assertEqual(views.search_issue_number("ABC-123", client), (8, None))
        self.assertEqual(client.get.call_args_list[1].kwargs["params"], {
            "input_document_number": "ABC-123", "inline": "true", "page": "2",
        })
        self.assertTrue(client.get.call_args.args[0].endswith("/77/objects"))

    @override_settings(DOCPROOF_URL="https://docproof.example.test")
    def test_edms_proves_publication_even_when_the_revision_cannot_be_read(self):
        for entries in ([], [None], self.document_entries(None), self.document_entries("invalid")):
            with self.subTest(entries=entries):
                client = self.build_client([
                    {"total": 1, "entries": self.search_entries()}, {"entries": entries},
                ])
                with self.assertRaises(DocProofPublishedRevisionUnavailable):
                    views.search_issue_number("ABC-123", client)
        self.assertEqual(views.find_document_issue(self.document_entries(0)), 0)

    @override_settings(DOCPROOF_URL="https://docproof.example.test")
    def test_newer_draft_does_not_hide_edms_history_or_trigger_extra_folder_reads(self):
        draft = {"content": {"properties": {"pr_status": "DRAFT", "pr_no": 3, "id": "draft"}}}
        latest = {"content": {"properties": {"pr_status": "EDMS", "pr_no": 2, "id": "latest"}}}
        search = {"total": 3, "entries": [draft, *self.search_entries(), latest]}
        self.assertEqual(get_workflow_status("T", self.build_client([search])), "DRAFT")
        self.assertEqual(views.search_issue_number("T", self.build_client([{"total": 1, "entries": [draft]}])),
                         (None, "unpublished"))
        client = self.build_client([search, {"entries": self.document_entries(3)}])
        self.assertEqual(views.search_issue_number("T", client), (3, None))
        self.assertEqual(client.get.call_count, 2)
        self.assertTrue(client.get.call_args.args[0].endswith("/latest/objects"))
        client = self.build_client([search, {"entries": self.document_entries(3)}, {"entries": self.document_entries(1)}])
        self.assertEqual(get_revision_history("T", client), [
            PublishedRevision("latest", 2, 3), PublishedRevision("42", 1, 1),
        ])

    @override_settings(DOCPROOF_URL="https://docproof.example.test")
    def test_malformed_or_repeated_proofs_never_trigger_a_folder_request(self):
        for entries in (self.search_entries() * 2, [
            {"content": {"properties": {"pr_status": "EDMS", "pr_no": 1, "id": "../untrusted"}}},
        ]):
            client = self.build_client([{"total": len(entries), "entries": entries}])
            with self.assertRaises(DocProofPublishedRevisionUnavailable):
                views.search_issue_number("T", client)
            self.assertEqual(client.get.call_count, 1)

    @override_settings(DOCPROOF_URL="https://docproof.example.test")
    def test_search_issue_number_uses_params_and_timeout(self):
        client = self.build_client([
            {"total": 1, "entries": self.search_entries()},
            {"entries": self.document_entries(5)},
        ])

        self.assertEqual(views.search_issue_number("ABC-123", client), (5, None))
        client.get.assert_any_call(
            f"{views.base_url()}/realtime-queries/dprf_search_proof_readin",
            params={"inline": "true", "input_document_number": "ABC-123"},
            timeout=views.REQUEST_TIMEOUT_SECONDS,
            stream=True,
            verify=client.verify,
            allow_redirects=False,
        )

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("requests.Session.send")
    def test_connection_reads_current_user_without_a_document_search(self, send):
        send.side_effect = (
            self.response(b'{"properties":{"login_name":"demo","name":"Demo User",'
                          b'"member_email":"demo@example.test","is_superuser":true}}'),
            self.response(b"", 403),
        )
        with patch("requests.sessions.get_netrc_auth", return_value=("ambient", "password")) as netrc:
            user = validate_connection("owner.session")
        netrc.assert_not_called()
        self.assertEqual(vars(user), {
            "login_name": "demo", "name": "Demo User", "member_email": "demo@example.test",
        })
        request, anonymous_request = (call.args[0] for call in send.call_args_list)
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.headers["Accept"], "application/json")
        self.assertEqual(request.headers["Cookie"], "JSESSIONID=owner.session")
        self.assertEqual(request.url, "https://docproof.example.test/proof/currentuser")
        self.assertNotIn("Authorization", request.headers)
        self.assertNotIn("owner.session", request.url)
        self.assertEqual(anonymous_request.url, request.url)
        self.assertNotIn("Cookie", anonymous_request.headers)
        self.assertNotIn("Authorization", anonymous_request.headers)

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("requests.Session.send")
    def test_connect_rejects_current_user_that_also_accepts_anonymous_requests(self, send):
        from integrations.connections.service import ConnectionsError

        send.return_value = self.response(b'{"login_name":"demo","name":"Demo User"}')
        with self.assertRaises(ConnectionsError) as error:
            validate_connection("owner.session")
        self.assertEqual(error.exception.code, "DOCPROOF_UNAVAILABLE")
        self.assertEqual(send.call_count, 2)

    @staticmethod
    def response(body, status=200, content_type="application/json"):
        response = requests.Response()
        response.status_code = status
        response.headers["Content-Type"] = content_type
        response._content = body
        response._content_consumed = True
        return response

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("requests.Session.send")
    def test_current_user_accepts_namespaced_xml_member_values(self, send):
        send.side_effect = (
            self.response(b'<member xmlns="http://identifiers.emc.com/vocab/xcp"><properties>'
                          b'<property name="login_name" value="demo"/>'
                          b'<property name="name">Demo User</property>'
                          b'<member_email>demo@example.test</member_email>'
                          b'</properties></member>', content_type="application/xml"),
            self.response(b"", 401),
        )
        user = validate_connection("owner.session")
        self.assertEqual((user.login_name, user.name, user.member_email),
                         ("demo", "Demo User", "demo@example.test"))

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    def test_current_user_rejects_invalid_or_missing_identity(self):
        from integrations.connections.service import ConnectionsError

        for body in (
            b'{"total":0,"entries":[]}', b'{"name":"Demo"}', b'{"name":" ","login_name":"demo"}',
            b'{"name":"Demo","login_name":true}', b'{"login_name":"demo","name":"owner.session"}',
            b'{"name":"Demo","login_name":"demo","member_email":[]}',
            b'<member-type><properties><property name="name" label="Name"/></properties></member-type>',
            b'<!DOCTYPE member [<!ENTITY n "Demo">]><member><name>&n;</name><login_name>d</login_name></member>',
            b'{"login_name":"demo","name":"' + b'a' * 256 + b'"}',
        ):
            with self.subTest(body=body), patch("requests.Session.send", return_value=self.response(body)) as send:
                with self.assertRaises(ConnectionsError) as error:
                    validate_connection("owner.session")
                self.assertEqual(error.exception.code, "DOCPROOF_UNAVAILABLE")
                send.assert_called_once()

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("requests.Session.send")
    def test_connect_rejects_redirect_to_sign_in(self, send):
        from integrations.connections.service import ConnectionsError

        response = requests.Response()
        response.status_code = 302
        response.headers["Location"] = "https://docproof.example.test/proof/login"
        response._content = b""
        response._content_consumed = True
        send.return_value = response
        with self.assertRaises(ConnectionsError) as error:
            validate_connection("owner.session")
        self.assertEqual(error.exception.code, "INTEGRATION_CREDENTIAL_INVALID")
        send.assert_called_once()

    @override_settings(DOCPROOF_URL="https://docproof.example.test/proof")
    @patch("integrations.connections.service.invalidate_credential")
    @patch("integrations.connections.service.require_credential", return_value=("owner.session", 1))
    @patch("requests.Session.send")
    def test_search_invalidates_only_an_owner_session_rejected_upstream(self, send, require, invalidate):
        from integrations.connections.service import ConnectionsError

        response = requests.Response()
        response.status_code = 401
        response._content = b""
        response._content_consumed = True
        send.return_value = response
        owner = object()
        with self.assertRaises(ConnectionsError) as error:
            search_document_issue("SYNTHETIC-1", owner=owner)
        self.assertEqual(error.exception.code, "INTEGRATION_CONNECTION_REQUIRED")
        require.assert_called_once_with(owner, "docproof", with_version=True)
        invalidate.assert_called_once_with(owner, "docproof", "owner.session", version=1)

    @override_settings(DEBUG=False, DOCPROOF_URL="https://user:secret@docproof.example.test")
    def test_base_url_rejects_embedded_credentials(self):
        with self.assertRaises(RequestException):
            base_url()

    @override_settings(DOCPROOF_MAX_RESPONSE_BYTES=4)
    def test_response_size_is_bounded_even_without_content_length(self):
        response = Mock()
        response.status_code = 200
        response.headers = {}
        response.iter_content.return_value = [b"12345"]

        with self.assertRaises(RequestException):
            views.search_issue_number("ABC-123", self.build_http_client(response))

    def test_search_response_uses_one_owner_scoped_lookup(self):
        owner = object()
        with patch("integrations.docproof_views.search_document_issue", return_value=(4, None)) as lookup:
            response = views.search_response("ABC-123", owner=owner)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, 4)
        lookup.assert_called_once_with("ABC-123", owner=owner)

    def test_search_response_sanitizes_upstream_failures(self):
        with patch(
            "integrations.docproof_views.search_document_issue",
            side_effect=Timeout("https://secret.internal/path"),
        ):
            response = views.search_response("ABC-123", owner=Mock())

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["code"], "DOCPROOF_TIMEOUT")
        self.assertIn("time", response.data["detail"])
        self.assertIn("DocProof", response.data["recovery_hint"])
        self.assertNotIn("secret.internal", response.data["detail"])

    def test_search_response_keeps_missing_document_status(self):
        with patch("integrations.docproof_views.search_document_issue", return_value=(None, "missing")):
            response = views.search_response("UNKNOWN", owner=Mock())

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOCPROOF_NOT_FOUND")
        self.assertIn("UNKNOWN", response.data["detail"])

    def test_search_response_keeps_unpublished_document_message(self):
        with patch("integrations.docproof_views.search_document_issue", return_value=(None, "unpublished")):
            response = views.search_response("DRAFT", owner=Mock())

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOCPROOF_UNPUBLISHED")
        self.assertEqual(response.data["detail"], "Can not find published document in EDMS: DRAFT")

    def build_client(self, payloads):
        client = Mock()
        responses = []
        for payload in payloads:
            response = Mock()
            response.status_code = 200
            response.headers = {}
            response.iter_content.return_value = [
                __import__("json").dumps(payload).encode("utf-8")
            ]
            responses.append(response)
        client.get.side_effect = responses
        return client

    @staticmethod
    def build_http_client(response):
        client = Mock()
        client.get.return_value = response
        return client

    def search_entries(self):
        return [{"content": {"properties": {"pr_status": "EDMS", "pr_no": 1, "id": "42"}}}]

    def document_entries(self, issue):
        return [{"content": {"type": "dprf_technical_document", "properties": {"issue": issue}}}]
