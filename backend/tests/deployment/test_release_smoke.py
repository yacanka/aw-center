"""Acceptance tests for the first-production ingress smoke command."""

from tests.fixtures.workflow import CatalogTestMixin
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from docx import Document

from compliance.models import ComplianceDocument, DocumentStatus, ImportAudit
from integrations.jira.workflow_models import JiraTrackedIssue
from jobs.models import Job, WorkerHeartbeat
from orgs.models import Project
from users.models import PasswordResetDelivery
from users.username_policy import validate_username_format

from awcenter.release_smoke import _grant_smoke_roles, _smoke_username


class ReleaseSmokeTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.operator = get_user_model().objects.create_superuser(
            username="A12345",
            email="operator@example.invalid",
            password="StrongPass!123",
        )

    def test_smoke_username_obeys_login_policy_and_skips_existing_user(self):
        get_user_model().objects.create_user(username="S12345")
        with patch("awcenter.release_smoke.secrets.randbelow", return_value=12345):
            username = _smoke_username("S")
        validate_username_format(username)
        self.assertEqual(username, "S12346")

    def test_smoke_roles_grant_only_the_dcc_application_permission(self):
        user = get_user_model().objects.create_user(username="S12345")
        _grant_smoke_roles(user, Project.objects.get(slug="hys"))

        user = get_user_model().objects.get(pk=user.pk)
        self.assertEqual(user.get_all_permissions(), {"integrations.use_jira_dcc"})

    def test_missing_dcc_permission_stops_core_smoke_and_cleans_up(self):
        with patch.object(Permission.objects, "get_by_natural_key", side_effect=Permission.DoesNotExist):
            with self.assertRaisesRegex(CommandError, "JIRA DCC permission is missing"):
                call_command(
                    "run_release_smoke",
                    stage="core",
                    operator_username=self.operator.username,
                    project="hys",
                    confirm_fresh_install=True,
                )

        self.assertEqual(list(get_user_model().objects.all()), [self.operator])
        self.assertFalse(Job.objects.exists())

    @override_settings(SECURE_SSL_REDIRECT=True)
    def test_core_stage_exercises_contracts_and_removes_ephemeral_state(self):
        initial_statuses = set(DocumentStatus.objects.values_list("pk", flat=True))
        with tempfile.TemporaryDirectory() as directory:
            template = Path(directory) / "hys_dcc_template.docx"
            document = Document()
            document.add_paragraph("{{ Design_Change_Title }}")
            document.save(template)
            output = StringIO()
            with override_settings(CUSTOM_TEMPLATE_DIR=directory), patch(
                "integrations.jira.services.template_resolver.TEMPLATE_DIR", directory,
            ):
                call_command(
                    "run_release_smoke",
                    stage="core",
                    operator_username=self.operator.username,
                    project="hys",
                    confirm_fresh_install=True,
                    stdout=output,
                )

        self.assertIn("Release smoke passed", output.getvalue())
        self.assertFalse(ComplianceDocument.objects.exists())
        self.assertFalse(ImportAudit.objects.exists())
        self.assertEqual(set(DocumentStatus.objects.values_list("pk", flat=True)), initial_statuses)
        self.assertFalse(Job.objects.exists())
        self.assertFalse(WorkerHeartbeat.objects.filter(worker_id__startswith="release-smoke-").exists())
        self.assertEqual(get_user_model().objects.count(), 1)

    @override_settings(
        AWCENTER_MAIL_TRANSPORT="django",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.invalid",
        FRONTEND_RESET_URL="https://awcenter.example.invalid/app/login",
    )
    def test_notification_stage_delivers_from_worker_boundary_and_cleans_up(self):
        output = StringIO()

        call_command(
            "run_release_smoke",
            stage="notification",
            operator_username=self.operator.username,
            notification_recipient="release-canary@example.invalid",
            confirm_fresh_install=True,
            stdout=output,
        )

        self.assertIn("notification=passed", output.getvalue())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Message-ID", mail.outbox[0].extra_headers)
        self.assertFalse(PasswordResetDelivery.objects.exists())
        self.assertFalse(
            get_user_model().objects.exclude(pk=self.operator.pk).exists()
        )

    def test_requires_explicit_fresh_install_confirmation(self):
        with self.assertRaises(CommandError):
            call_command(
                "run_release_smoke",
                stage="core",
                operator_username=self.operator.username,
            )

    def test_refuses_to_run_against_existing_business_state(self):
        project = Project.objects.get(slug="hys")
        JiraTrackedIssue.objects.create(
            issue="AW-EXISTING",
            title="Existing production state",
            owner=self.operator,
        ).projects.add(project)

        with self.assertRaisesRegex(CommandError, "unused database"):
            call_command(
                "run_release_smoke",
                stage="core",
                operator_username=self.operator.username,
                project="hys",
                confirm_fresh_install=True,
            )
