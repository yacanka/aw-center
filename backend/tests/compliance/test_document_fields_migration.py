"""Exercise document identities and history on the fresh-install schema."""

from tests.fixtures.workflow import CatalogTestMixin
from io import StringIO

from django.core.management import call_command, CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase

from orgs.models import Panel, Project

from compliance.models import ComplianceDocument, CoverPage


class ComplianceDocumentFieldsMigrationTests(CatalogTestMixin, TestCase):
    def setUp(self):
        self.project = Project.objects.get(slug="hys")
        self.cover = CoverPage.objects.create(project=self.project, number="CP")

    def document(self, name, number=""):
        return ComplianceDocument.objects.create(
            project=self.project, cover_page=self.cover, document_name=name, document_no=number,
        )

    def test_number_and_fallback_name_constraints_apply_from_first_write(self):
        document = self.document("Canlı belge", "TD-9")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.document("Another name", " td-9 ")
        self.document("Draft")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.document(" DRAFT ")
        document.document_no = "TD-10"
        document.save(update_fields=["document_no"])
        document.refresh_from_db()
        self.assertEqual(document.document_no_key, "td-10")
        self.assertEqual(set(document.history.values_list("document_no", flat=True)), {"TD-9", "TD-10"})
        self.assertEqual(document.history.count(), 2)
        call_command("check_compliance_identity", stdout=StringIO())

    def test_company_keys_apply_to_bulk_creation_database_constraints_and_identity_check(self):
        def document(company, number):
            return ComplianceDocument(project=self.project, cover_page=self.cover, document_name="Same",
                                      document_no=number, company=company)

        for number in (None, "01"):
            ComplianceDocument.objects.bulk_create([document("A", number), document("B", number)])
            with self.assertRaises(IntegrityError), transaction.atomic():
                document(" a ", number).save()
        call_command("check_compliance_identity", stdout=StringIO())

    def test_panel_keys_cover_bulk_creation_partial_updates_and_database_constraints(self):
        first, second = [Panel.objects.create(project=self.project, name=name) for name in ("A", "B")]
        for number in ("01", None):
            documents = ComplianceDocument.objects.bulk_create([
                ComplianceDocument(project=self.project, cover_page=self.cover, document_name="Same",
                                   document_no=number, panel=panel) for panel in (first, second, None)
            ])
            documents[0].panel = second
            with self.assertRaises(IntegrityError), transaction.atomic():
                documents[0].save(update_fields=["panel"])
            documents[1].panel_id = None
            with self.assertRaises(IntegrityError), transaction.atomic():
                documents[1].save(update_fields=["panel_id"])
        call_command("check_compliance_identity", stdout=StringIO())

    def test_identity_check_reports_conflicts_even_when_stored_keys_are_stale(self):
        first = self.document("First", "TD-1")
        second = self.document("Other", "TD-2")
        # Simulate an out-of-band write that bypassed the model's normalized keys.
        ComplianceDocument.objects.filter(pk=second.pk).update(document_no=" td-1 ")
        stderr = StringIO()
        with self.assertRaises(CommandError):
            call_command("check_compliance_identity", stderr=stderr)
        for pk in (first.pk, second.pk):
            self.assertIn(str(pk), stderr.getvalue())
