"""Project-scoped certification target permissions, history and conflicts."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from compliance.dashboard import build_dashboard
from compliance.models import CertificationTargetRevision
from orgs.models import Project, ProjectRoleAssignment
from tests.fixtures.workflow import CatalogTestMixin


class CertificationTargetTests(CatalogTestMixin, TestCase):
    url = "/api/projects/hys/compliance-documents/certification-targets/"
    dates = {"tc_date": "2028-02-29", "stc_date": "2029-01-31", "version": 0}

    def setUp(self):
        self.client = APIClient()
        self.project = Project.objects.get(slug="hys")
        self.user = get_user_model().objects.create_user("target-editor")
        self.client.force_authenticate(self.user)

    def assign(self, role):
        ProjectRoleAssignment.objects.create(project=self.project, user=self.user, domain="compliance", role=role)

    def test_anonymous_viewer_and_other_projects_cannot_write(self):
        self.assertEqual(APIClient().put(self.url, self.dates, format="json").status_code, 403)
        self.assertEqual(self.client.put(self.url, self.dates, format="json").status_code, 403)
        self.assign("viewer")
        self.assertEqual(self.client.put(self.url, self.dates, format="json").status_code, 403)
        self.assertEqual(self.client.get(self.url.replace("certification-targets/", "dashboard/")).status_code, 200)
        self.assertFalse(CertificationTargetRevision.objects.exists())

    def test_editor_cannot_administer_dates(self):
        self.assign("editor")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.put(self.url, self.dates, format="json").status_code, 403)
        self.assertFalse(CertificationTargetRevision.objects.exists())

    def test_admin_changes_are_scoped_audited_and_versioned(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        self.assertEqual(self.client.get(self.url).json(), {"tc_date": None, "stc_date": None, "version": 0})
        other_url = self.url.replace("/hys/", "/aesa/")
        self.assertEqual(self.client.get(other_url).data["version"], 0)
        saved = {**self.dates, "version": 1}
        self.assertEqual(self.client.put(self.url, self.dates, format="json").json(), saved)
        self.assertEqual(self.client.put(self.url, self.dates, format="json").status_code, 409)
        self.assertEqual(self.client.put(self.url, saved, format="json").json(), saved)
        self.assertEqual(build_dashboard(self.project)["certification_targets"], saved)
        self.assertEqual(build_dashboard(Project.objects.get(slug="aesa"))["certification_targets"]["version"], 0)
        cleared = {**saved, "tc_date": None}
        self.assertEqual(self.client.put(self.url, cleared, format="json").json(), {**cleared, "version": 2})
        first, second = CertificationTargetRevision.objects.order_by("version")
        self.assertEqual(first.actor, self.user)
        self.assertEqual(first.actor_username, self.user.get_username())
        self.assertEqual(first.tc_date.isoformat(), self.dates["tc_date"])
        self.assertIsNone(second.tc_date)
        self.assertEqual(second.stc_date, first.stc_date)
        self.assertEqual(self.client.put(self.url, saved, format="json").status_code, 409)

    def test_admin_update_requires_csrf(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        session = APIClient(enforce_csrf_checks=True)
        session.force_login(self.user)
        session.get("/api/session/")
        self.assertEqual(session.put(self.url, self.dates, format="json").status_code, 403)
        headers = {"HTTP_X_CSRFTOKEN": session.cookies["csrftoken"].value}
        self.assertEqual(session.put(self.url, self.dates, format="json", **headers).status_code, 200)

    def test_superuser_and_validation(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        for invalid in ({"version": -1}, {"version": None}, {"tc_date": "2026-02-29"}, {"stc_date": "31.12.2026"}):
            self.assertEqual(self.client.put(self.url, {**self.dates, **invalid}, format="json").status_code, 400)
        self.assertFalse(CertificationTargetRevision.objects.exists())
        self.assertEqual(self.client.put(self.url, self.dates, format="json").status_code, 200)
