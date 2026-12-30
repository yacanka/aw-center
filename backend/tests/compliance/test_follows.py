"""Personal follows, private revision evidence and current Action Center alerts."""

from datetime import timedelta
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from requests.exceptions import Timeout
from rest_framework.response import Response
from rest_framework.test import APIClient

from compliance.models import ComplianceDocument, CoverPage, DocumentFollow, RevisionCheck
from integrations.connections.models import PersonalIntegrationConnection
from integrations.connections.service import seal_credential
from integrations.docproof import DocProofIncompleteResults, DocProofPublishedRevisionUnavailable
from integrations.teamcenter.revisions import _published
from orgs.models import Project, ProjectCapability, ProjectRoleAssignment
from tests.fixtures.workflow import CatalogTestMixin
from users.dashboard_role import DASHBOARD_USER_GROUP


@override_settings(
    INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii"),
    DOCPROOF_URL="https://docproof.example.test",
    TEAMCENTER_BASE_URL="https://teamcenter.example.test",
)
class FollowTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.user = get_user_model().objects.create_user("follower")
        self.other = get_user_model().objects.create_user("other")
        for user in (self.user, self.other):
            ProjectRoleAssignment.objects.create(
                project=self.project, user=user, domain="compliance", role="editor" if user == self.user else "viewer",
            )
        self.cover = CoverPage.objects.create(project=self.project, number="C-1", issue="A")
        self.doc = ComplianceDocument.objects.create(
            project=self.project, document_name="Flight controls", document_no="T-1", document_issue="1",
            cover_page=self.cover, responsible="External contact",
        )
        self.client = APIClient()
        self.client.force_login(self.user)
        self.url = f"/api/projects/{self.project.slug}/compliance-documents/{self.doc.pk}/"
        self.enterContext(patch("integrations.connections.service.provider_configured", return_value=True))
        self.lookup = self.enterContext(patch("compliance.revisions.search_document_issue", return_value=(2, None)))
        for provider in ("docproof", "teamcenter"):
            PersonalIntegrationConnection.objects.create(
                owner=self.user, provider=provider, state="connected", version=1,
                ciphertext=seal_credential(self.user, provider, "synthetic"),
            )

    def follow(self):
        self.assertEqual(self.client.put(self.url + "follow/", {}, format="json").json(), {"following": True})
        return self.client.get("/api/compliance/follows/").json()["results"][0]["id"]

    def check(self, follow_id, **changes):
        payload = dict(follow_id=follow_id, target="document", provider="docproof", number="T-1", manual=True)
        return self.client.post("/api/compliance/follows/check/", {**payload, **changes}, format="json")

    def items(self):
        return self.client.get("/api/attention/").json()["items"]

    def test_follow_is_personal_idempotent_and_read_only_for_document(self):
        self.assertFalse(self.client.get(self.url + "follow/").data["following"])
        self.assertFalse(DocumentFollow.objects.exists())
        follow_id = self.follow()
        self.assertEqual(self.follow(), follow_id)
        self.assertEqual(self.check(follow_id).data["issue"], "2")
        self.lookup.assert_called_once_with("T-1", owner=self.user)
        self.client.force_login(self.other)
        self.assertEqual(self.items(), [])
        self.assertEqual(self.check(follow_id).status_code, 404)
        self.assertNotEqual(self.follow(), follow_id)
        self.assertEqual(self.client.delete(self.url + "follow/").status_code, 204)
        self.assertEqual(self.client.delete(self.url + "follow/").status_code, 204)
        self.assertEqual(DocumentFollow.objects.get().user, self.user)
        self.doc.refresh_from_db()
        self.assertEqual((self.doc.version, self.doc.history.count()), (1, 1))
        self.assertEqual(RevisionCheck.objects.count(), 1)

    def test_dashboard_role_and_csrf_are_enforced(self):
        protected = APIClient(enforce_csrf_checks=True)
        protected.force_login(self.user)
        self.assertEqual(protected.put(self.url + "follow/", {}, format="json").status_code, 403)
        self.assertEqual(protected.post("/api/compliance/follows/check/", {}, format="json").status_code, 403)
        self.user.groups.add(Group.objects.get_or_create(name=DASHBOARD_USER_GROUP)[0])
        for url in (self.url + "follow/", "/api/compliance/follows/"):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.put(self.url + "follow/", {}, format="json").status_code, 403)
        self.assertFalse(DocumentFollow.objects.exists())

    def test_new_external_issue_resurfaces_after_dismissal_and_local_edits_do_not_notify(self):
        follow_id = self.follow()
        self.check(follow_id)
        alert, = self.items()
        self.assertEqual(alert["kind"], "compliance_revision")
        self.assertIn("DocProof: 2", alert["detail"])
        self.assertNotIn("email", str(alert).lower())
        self.assertEqual(self.client.post("/api/attention/decisions/", {
            "action": "dismiss", "item_id": alert["id"],
        }, format="json").status_code, 204)
        self.check(follow_id)
        self.assertEqual(self.items(), [])
        self.lookup.return_value = (3, None)
        self.check(follow_id)
        self.assertNotEqual(self.items()[0]["id"], alert["id"])
        for version, issue in enumerate(("3", "1"), start=1):
            result = self.client.patch(self.url, {"document_issue": issue, "version": version}, format="json")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.items(), [])
        self.assertEqual(mail.outbox, [])

    def test_overdue_only_for_followers_and_only_without_delivery(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        self.doc.target_date = yesterday
        self.doc.save()
        self.assertEqual(self.items(), [])
        self.follow()
        alert, = self.items()
        self.assertEqual(alert["kind"], "compliance_overdue")
        self.assertIn("email", alert["guidance"])
        for revised, delivered, expected in (
            (today, None, False), (today + timedelta(days=2), None, False),
            (yesterday, today, False), (yesterday, None, True), (None, None, False),
        ):
            self.doc.target_date = None
            self.doc.revised_target_date = revised
            self.doc.release_date = delivered
            self.doc.save()
            self.assertEqual(bool(self.items()), expected)
        self.assertEqual(mail.outbox, [])
        self.lookup.assert_not_called()

    def test_ambiguous_company_blocks_scoped_and_cached_checks_before_remote_lookup(self):
        follow_id = self.follow()
        self.check(follow_id)
        before = RevisionCheck.objects.get(follow_id=follow_id)
        self.lookup.reset_mock()
        sibling = ComplianceDocument.objects.create(
            project=self.project, document_name="Other", company="Another", document_no="T-1/B",
            document_issue="3", cover_page=self.cover,
        )
        self.assertEqual(self.check(follow_id, manual=False).data["error"], "Ambiguous company")
        self.lookup.assert_not_called()
        self.assertEqual(RevisionCheck.objects.get(pk=before.pk).checked_at, before.checked_at)
        with patch("integrations.docproof_views.search_response") as service:
            response = self.client.get("/api/integrations/docproof/search/", {
                "project_slug": self.project.slug, "document_no": "T-1",
            })
            self.assertEqual(response.data["code"], "AMBIGUOUS_COMPANY")
            service.assert_not_called()
        sibling.document_no = "t-1"
        sibling.save()
        with patch("integrations.teamcenter.views.execute") as service:
            response = self.client.post("/api/integrations/teamcenter/document-issue/", {
                "project_slug": self.project.slug, "document_number": "T-1",
            }, format="json")
            self.assertEqual(response.data["code"], "AMBIGUOUS_COMPANY")
            self.assertEqual(self.check(follow_id, provider="teamcenter").data["error"], "Ambiguous company")
            service.assert_not_called()
        self.assertEqual(self.check(follow_id, target="cover", number="C-1").data["issue"], "2")

    def test_company_change_retires_only_that_documents_technical_evidence(self):
        follow_id = self.follow()
        self.assertEqual(self.check(follow_id).data["issue"], "2")
        sibling = ComplianceDocument.objects.create(
            project=self.project, document_name="Other", company="Another", document_no="T-1",
            document_issue="3", cover_page=self.cover,
        )
        other = DocumentFollow.objects.create(document=sibling, user=self.user)
        # Simulate historical evidence from before the company collision guard.
        RevisionCheck.objects.create(
            follow=other, target="document", provider="docproof", number="T-1",
            registered_issue="3", published_issue="4", checked_at=timezone.now(),
        )
        self.assertEqual(self.check(other.pk).data["error"], "Ambiguous company")
        self.assertEqual(self.check(follow_id, target="cover", number="C-1").status_code, 200)
        response = self.client.patch(self.url, {"company": "New", "version": 1}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertCountEqual(RevisionCheck.objects.filter(follow_id=follow_id).values_list("target", flat=True), ["cover"])
        self.assertCountEqual(RevisionCheck.objects.filter(follow=other).values_list("target", flat=True), ["cover", "document"])
        self.assertEqual(RevisionCheck.objects.get(follow=other, target="document").published_issue, "4")

    def test_panel_change_retires_only_technical_evidence(self):
        follow_id = self.follow()
        self.assertEqual(self.check(follow_id).status_code, 200)
        self.assertEqual(self.check(follow_id, target="cover", number="C-1").status_code, 200)
        response = self.client.patch(self.url, {
            "version": 1, "panel_assignments": [{"name": "Systems"}],
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertCountEqual(RevisionCheck.objects.filter(follow_id=follow_id).values_list("target", flat=True), ["cover"])

    def test_shared_cover_is_checked_once_and_recorded_for_each_follow(self):
        follow_id = self.follow()
        sibling = ComplianceDocument.objects.create(
            project=self.project, document_name="Other", cover_page=self.cover,
        )
        other_id = DocumentFollow.objects.create(document=sibling, user=self.user).pk
        for pk in (follow_id, other_id):
            self.assertEqual(self.check(pk, target="cover", number="C-1", manual=False).data["issue"], "2")
        self.lookup.assert_called_once_with("C-1", owner=self.user)
        self.assertEqual(len(self.items()), 2)
        self.assertTrue(all("C-1" in item["detail"] for item in self.items()))
        self.cover.issue = "2"
        self.cover.save()
        self.assertEqual(self.items(), [])

    def test_new_follow_sharing_a_recently_checked_cover_gets_its_own_result(self):
        follow_id = self.follow()
        options = {"target": "cover", "number": "C-1", "manual": False}
        self.assertEqual(self.check(follow_id, **options).status_code, 200)
        sibling = ComplianceDocument.objects.create(
            project=self.project, document_name="Other", cover_page=self.cover,
        )
        DocumentFollow.objects.create(document=sibling, user=self.user)
        self.lookup.return_value = (3, None)
        self.assertEqual(self.check(follow_id, **options).data["issue"], "3")
        self.assertEqual(self.lookup.call_count, 2)
        self.assertCountEqual(RevisionCheck.objects.values_list("published_issue", flat=True), ["3", "3"])

    def test_incomplete_missing_or_failed_results_do_not_create_alerts(self):
        follow_id = self.follow()
        self.assertEqual(self.check(follow_id, number="invented").status_code, 409)
        self.lookup.assert_not_called()
        self.lookup.side_effect = [(None, "unpublished"), (None, "missing"), Timeout(), (1, None)]
        for expected in ("Not published", "Document not found", "Lookup failed", None):
            self.assertEqual(self.check(follow_id).data["error"], expected)
            self.assertEqual(self.items(), [])

    def test_unverified_edms_revision_and_partial_results_keep_the_last_verified_issue(self):
        follow_id = self.follow()
        self.assertEqual(self.check(follow_id).data["issue"], "2")
        before = RevisionCheck.objects.get(follow_id=follow_id)
        self.lookup.side_effect = [DocProofPublishedRevisionUnavailable(), DocProofIncompleteResults()]
        for expected in ("Published, revision unavailable", "Incomplete results"):
            self.assertEqual(self.check(follow_id).data["error"], expected)
            after = RevisionCheck.objects.get(pk=before.pk)
            self.assertEqual((after.published_issue, after.checked_at), ("2", before.checked_at))

    def test_company_collision_appearing_during_a_lookup_blocks_the_write(self):
        follow_id = self.follow()

        def collide(*args, **kwargs):
            ComplianceDocument.objects.create(
                project=self.project, document_name="Other", company="Other", document_no="T-1 /B",
                cover_page=self.cover,
            )
            return 3, None

        self.lookup.side_effect = collide
        self.assertEqual(self.check(follow_id).data["error"], "Ambiguous company")
        self.assertFalse(RevisionCheck.objects.exists())

    def test_blank_registered_issue_counts_as_difference_and_in_work_is_not_published(self):
        self.doc.document_issue = None
        self.doc.save()
        follow_id = self.follow()
        with patch("compliance.revisions.published_revision", side_effect=[
            (None, ["B"], None, None), (None, [], "Incomplete results", None),
            ("A", ["B"], None, "2026-01-01T22:00:00+00:00"),
        ]):
            for expected in (0, 0, 1):
                response = self.check(follow_id, provider="teamcenter")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["released_at"], "2026-01-01T22:00:00+00:00" if expected else None)
                self.assertEqual(len(self.items()), expected)
        self.assertIn("Teamcenter: A", self.items()[0]["detail"])

    def test_stale_document_and_cancelled_follow_discard_inflight_results(self):
        follow_id = self.follow()

        def change(*args, **kwargs):
            self.doc.version += 1
            self.doc.save()
            return 3, None

        self.lookup.side_effect = change
        self.assertEqual(self.check(follow_id).status_code, 409)

        def unfollow(*args, **kwargs):
            DocumentFollow.objects.filter(pk=follow_id).delete()
            return 3, None

        self.lookup.side_effect = unfollow
        self.assertEqual(self.check(follow_id).status_code, 409)
        self.assertFalse(RevisionCheck.objects.exists())

    def test_disconnected_provider_does_not_write_evidence(self):
        follow_id = self.follow()

        def disconnect(*args, **kwargs):
            PersonalIntegrationConnection.objects.filter(owner=self.user, provider="docproof").update(
                state="disconnected", version=2, ciphertext="",
            )
            return 3, None

        self.lookup.side_effect = disconnect
        self.assertEqual(self.check(follow_id).data["error"], "Connection required")
        self.assertFalse(RevisionCheck.objects.exists())

    def test_deletion_clears_follows_and_alerts(self):
        follow_id = self.follow()
        self.check(follow_id)
        self.doc.delete()
        self.assertEqual(self.items(), [])
        self.assertEqual(self.check(follow_id).status_code, 404)
        self.assertFalse(RevisionCheck.objects.exists())
        self.lookup.assert_called_once()

    def test_manual_issue_lookups_require_the_named_project_permission(self):
        url = "/api/integrations/teamcenter/document-issue/"
        lookup = {"project_slug": self.project.slug, "document_number": "T-1"}
        self.client.force_login(self.other)
        with patch("integrations.teamcenter.views.execute") as service:
            self.assertEqual(self.client.post(url, lookup, format="json").status_code, 403)
            service.assert_not_called()
        self.client.force_login(self.user)
        with patch("integrations.docproof_views.search_response") as service:
            result = self.client.get("/api/integrations/docproof/search/", {"document_no": "T-1", "project_slug": "hrj"})
            self.assertEqual(result.status_code, 403)
            service.assert_not_called()

    @patch("integrations.teamcenter.views.execute", return_value=Response({"results": []}))
    @patch("integrations.docproof_views.search_response", return_value=Response(3))
    def test_scoped_lookup_uses_only_the_project_enabled_provider(self, docproof, teamcenter):
        self.project.module_links.filter(domain__in=("teamcenter", "docproof")).delete()
        scope = {"project_slug": self.project.slug}
        tc_url = "/api/integrations/teamcenter/document-issue/"
        dp_url = "/api/integrations/docproof/search/"
        self.assertEqual(self.client.get(dp_url, {**scope, "document_no": "T-1"}).status_code, 403)
        docproof.assert_not_called()
        ProjectCapability.objects.create(project=self.project, domain="docproof")
        self.assertEqual(self.client.get(dp_url, {**scope, "document_no": "T-1"}).status_code, 200)
        self.assertEqual(self.client.post(tc_url, {**scope, "document_number": "T-1"}, format="json").status_code, 403)
        teamcenter.assert_not_called()
        self.project.module_links.filter(domain="docproof").update(domain="teamcenter")
        self.assertEqual(self.client.post(tc_url, {**scope, "document_number": "T-1"}, format="json").status_code, 200)
        self.assertEqual(self.client.get(dp_url, {**scope, "document_no": "T-1"}).status_code, 403)
        docproof.assert_called_once()
        teamcenter.assert_called_once()

    def test_same_number_only_checked_for_projects_with_integration_access(self):
        follow_id = self.follow()
        other = Project.objects.get(slug="hrj")
        ProjectRoleAssignment.objects.create(user=self.user, project=other, domain="compliance", role="viewer")
        sibling = ComplianceDocument.objects.create(
            project=other, document_name="Other", document_no="T-1",
            cover_page=CoverPage.objects.create(project=other, number="C-1"),
        )
        blocked = DocumentFollow.objects.create(user=self.user, document=sibling)
        results = self.client.get("/api/compliance/follows/").data["results"]
        self.assertEqual({item["project"]: item["can_integrate"] for item in results}, {"hys": True, "hrj": False})
        self.assertEqual(self.check(blocked.pk).status_code, 403)
        self.lookup.assert_not_called()
        self.assertEqual(self.check(follow_id).status_code, 200)
        self.assertFalse(RevisionCheck.objects.filter(follow=blocked).exists())

    def test_same_number_in_two_authorized_projects_requires_separate_checks(self):
        follow_id = self.follow()
        other = Project.objects.get(slug="hrj")
        ProjectRoleAssignment.objects.create(user=self.user, project=other, domain="compliance", role="editor")
        sibling = ComplianceDocument.objects.create(
            project=other, document_name="Other", document_no="T-1",
            cover_page=CoverPage.objects.create(project=other, number="C-1"),
        )
        second = DocumentFollow.objects.create(user=self.user, document=sibling)
        self.assertEqual(self.check(follow_id, manual=False).status_code, 200)
        self.assertFalse(RevisionCheck.objects.filter(follow=second).exists())
        self.assertEqual(self.check(second.pk, manual=False).status_code, 200)
        self.assertEqual(self.lookup.call_count, 2)

    def test_disabled_provider_hides_alerts_and_blocks_both_modes(self):
        follow_id = self.follow()
        self.assertEqual(self.check(follow_id).status_code, 200)
        self.assertTrue(self.items())
        self.project.module_links.filter(domain="docproof").delete()
        self.assertEqual(self.items(), [])
        result = self.client.get("/api/compliance/follows/").data["results"][0]
        self.assertEqual(result["issue_check_providers"], ["teamcenter"])
        for manual in (True, False):
            self.assertEqual(self.check(follow_id, manual=manual).status_code, 403)
        self.lookup.assert_called_once()

    def test_provider_disabled_during_lookup_does_not_write_evidence(self):
        follow_id = self.follow()

        def disable(*args, **kwargs):
            self.project.module_links.filter(domain="docproof").delete()
            return 2, None

        self.lookup.side_effect = disable
        self.assertEqual(self.check(follow_id).status_code, 409)
        self.assertFalse(RevisionCheck.objects.exists())

    def test_permission_loss_hides_results_and_prevents_lookups(self):
        follow_id = self.follow()
        self.check(follow_id)
        ProjectRoleAssignment.objects.filter(user=self.user).delete()
        self.assertEqual(self.items(), [])
        self.assertEqual(self.client.get("/api/compliance/follows/").data["count"], 0)
        self.assertEqual(self.check(follow_id).status_code, 404)
        self.lookup.assert_called_once()

    def test_activity_cursor_preserves_history_and_workflow_boundaries(self):
        self.doc.workflow_events.create(
            sequence=1, status="unknown", effective_date=timezone.localdate(), reason="Initial",
        )
        first = self.client.get(self.url + "activity/?page_size=1").data
        self.doc.notes = "Updated later"
        self.doc.save()
        second = self.client.get(self.url + "activity/", {"cursor": first["next_cursor"], "page_size": 1}).data
        self.assertEqual({page["results"][0]["type"] for page in (first, second)}, {"workflow", "history"})
        self.assertIsNone(second["next_cursor"])


class TeamcenterRevisionsTests(TestCase):
    def test_release_selection_uses_all_pages_exact_match_and_natural_order(self):
        client = Mock()

        def row(number, issue, status="Released", date=None):
            return {
                "cells": {"Item ID": number, "Revision": issue}, "name": "",
                "statuses": [status], "released_at": date,
            }

        client.search.side_effect = [
            {"next_start": 5, "results": [row("T", "2"), row("T", "11", "In Work")]},
            {"next_start": None, "results": [row("T-2", "99"), row("T", "10", date="2026-01-01T15:00:00Z")]},
        ]
        self.assertEqual(_published(client, "T"), ("10", ["11"], None, "2026-01-01T15:00:00Z"))
        client.search.return_value = {"next_start": 0, "results": [row("T", "2")]}
        client.search.side_effect = None
        self.assertEqual(_published(client, "T"), (None, [], "Incomplete results", None))
