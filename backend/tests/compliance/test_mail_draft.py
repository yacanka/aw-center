"""Document mail suggestions are a private, read-only view of current project data."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from compliance.models import ComplianceDocument, CoverPage, DocumentFollow
from compliance.panel_assignments import store_panel_data
from orgs.mail_templates import default_mail_config, validate_mail_config
from orgs.models import (
    Panel, Person, Project, ProjectMailSettings, ProjectRoleAssignment, ResponsibleAssignment,
)


class MailDraftTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(slug="sample", name="Örnek")
        self.project.module_links.create(domain="compliance")
        self.other = Project.objects.create(slug="other", name="Other")
        self.other.module_links.create(domain="compliance")
        self.user = get_user_model().objects.create_user("viewer")
        self.grant = ProjectRoleAssignment.objects.create(
            project=self.project, user=self.user, domain="compliance", role="viewer",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.doc = ComplianceDocument.objects.create(
            project=self.project, cover_page=CoverPage.objects.create(project=self.project),
            document_name="Uçuş", company="Yayıncı",
        )
        self.url = f"/api/projects/sample/compliance-documents/{self.doc.pk}/mail-draft/"

    def assign(self, role, email, *, project=None, panel=None, chapter=None):
        code = f"Contact-{Person.objects.count()}"
        return ResponsibleAssignment.objects.create(
            project=project or self.project, panel=panel, ata_chapter=chapter,
            person=Person.objects.create(name=code, person_id=code, email=email), responsibility_role=role,
        )

    def test_each_role_and_panel_uses_its_most_specific_assignments(self):
        avionics = Panel.objects.create(project=self.project, name="Avionics", ata="23")
        electrical = Panel.objects.create(project=self.project, name="Electrical", ata="24")
        chapter = avionics.ata_chapters.get()
        store_panel_data(self.doc, {"panel_assignments": [
            {"panel": avionics.pk, "ata_chapters": [chapter.ata]},
            {"panel": electrical.pk, "ata_chapters": []},
        ], "unassigned_ata_chapters": []})
        self.assign("CVE", "a@example.test", panel=avionics, chapter=chapter)
        self.assign("CVE", "second@example.test", panel=avionics, chapter=chapter)
        self.assign("CVE", "ignored@example.test", panel=avionics)
        self.assign("CVE", "b@example.test", panel=electrical)
        self.assign("CVE", "unused@example.test", panel=electrical, chapter=electrical.ata_chapters.get())
        self.assign("CVE", "unused@example.test")
        self.assign("IPT", "A@example.test")
        self.assign("AS", "shared@example.test")
        self.assign("PSK", "out-of-scope@example.test", project=self.other)
        ProjectMailSettings.objects.create(project=self.project, config={
            **default_mail_config(), "cc_roles": ["IPT", "AS", "PSK"],
        })
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["to"], ["a@example.test", "second@example.test", "b@example.test"])
        self.assertEqual(response.data["cc"], ["shared@example.test"])
        self.assertEqual(len(response.data["warnings"]), 2)
        self.assertTrue(all("PSK" in warning for warning in response.data["warnings"]))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(mail.outbox)

    def test_project_only_and_invalid_addresses(self):
        self.assign("CVE", "example@example.test")
        self.assign("CVE", "other@example.test\nBcc: invalid@example.test")
        self.assign("CVE", "unrelated@example.test", project=self.other)
        response = self.client.get(self.url)
        self.assertEqual(response.data["to"], ["example@example.test"])
        self.assertEqual(len(response.data["warnings"]), 1)
        self.assertNotIn("invalid@example.test", str(response.data))
        self.assertFalse(ProjectMailSettings.objects.exists())

    def test_template_uses_current_target_and_matches_action_center(self):
        today = timezone.localdate()
        self.doc.target_date = today - timedelta(days=3)
        self.doc.revised_target_date = today
        self.doc.save()
        DocumentFollow.objects.create(document=self.doc, user=self.user)
        ProjectMailSettings.objects.create(project=self.project, config={
            **default_mail_config(),
            "normal": {"subject": "{project} {document_name}", "body": "{document_no} {document_issue} {company}"},
            "overdue": {"subject": "Gecikme", "body": "{target_date}"},
        })
        draft = self.client.get(self.url).data
        self.assertEqual((draft["overdue"], draft["subject"], draft["body"]), (False, "Örnek Uçuş", "— — Yayıncı"))
        self.assertEqual(draft["to"], [])
        self.assertTrue(draft["warnings"])
        self.assertEqual(self.client.get("/api/attention/").data["items"], [])
        self.doc.revised_target_date = None
        self.doc.save()
        item, = self.client.get("/api/attention/").data["items"]
        self.assertEqual(item["mail_target"], {"project": "sample", "document_id": str(self.doc.pk)})
        draft = self.client.get(self.url).data
        self.assertEqual((draft["overdue"], draft["subject"]), (True, "Gecikme"))
        self.assertEqual(draft["body"], self.doc.target_date.strftime("%d.%m.%Y"))
        self.doc.release_date = today
        self.doc.save()
        self.assertFalse(self.client.get(self.url).data["overdue"])
        self.assertFalse(mail.outbox)

    def test_current_access_and_project_scope_required_no_write_method(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertEqual(self.client.get(self.url.replace("/sample/", "/other/")).status_code, 403)
        ProjectRoleAssignment.objects.create(project=self.other, user=self.user, domain="compliance", role="viewer")
        self.assertEqual(self.client.get(self.url.replace("/sample/", "/other/")).status_code, 404)
        self.grant.delete()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_admin_settings_apply_to_future_drafts_in_one_project_only(self):
        self.project.module_links.create(domain="organization")
        self.other.module_links.create(domain="organization")
        self.assign("AS", "contact@example.test")
        settings_url = "/api/projects/sample/organization/mail-settings/"
        self.assertEqual(self.client.get(settings_url).status_code, 403)
        self.client.force_authenticate(get_user_model().objects.create_superuser("admin", "admin@example.test", "test"))
        defaults = {"config": default_mail_config(), "version": 0}
        self.assertEqual(self.client.get(settings_url).data, defaults)
        config = {**default_mail_config(), "to_roles": ["AS"], "normal": {"subject": "{project}", "body": "Yeni"}}
        payload = {"config": config, "version": 0}
        self.assertEqual(self.client.put(settings_url, payload, format="json").status_code, 200)
        self.assertEqual(self.client.put(settings_url, payload, format="json").status_code, 409)
        self.assertEqual(self.client.get(settings_url.replace("/sample/", "/other/")).data, defaults)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.put(settings_url, payload, format="json").status_code, 403)
        draft = self.client.get(self.url).data
        self.assertEqual((draft["to"], draft["subject"], draft["body"]), (["contact@example.test"], "Örnek", "Yeni"))

    def test_templates_cannot_run_expressions_or_inject_subject_headers(self):
        for replacement in (
            {"normal": {"subject": "{project.__class__}", "body": "A"}},
            {"normal": {"subject": "OK\r\nCC: example@example.test", "body": "A"}},
            {"overdue": {"subject": "OK", "body": "{"}},
            {"overdue": {"subject": "OK", "body": "{unknown}"}},
            {"overdue": {"subject": "OK", "body": "a" * 5001}},
            {"to_roles": ["invalid"]}, {"cc_roles": "AS"}, {"unexpected": "x"},
        ):
            with self.subTest(keys=list(replacement)), self.assertRaises(ValidationError):
                validate_mail_config({**default_mail_config(), **replacement})
        self.doc.document_name = "Name\r\n{company}"
        self.doc.save()
        subject = self.client.get(self.url).data["subject"]
        self.assertIn("Name {company}", subject)
        self.assertNotIn("\n", subject)
