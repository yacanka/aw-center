from io import BytesIO
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from docx import Document
from openpyxl import Workbook

from awcenter.job_executors import resolve_job_executor
from excel.cover_pages import REQUIRED_COLUMNS
from jobs.models import Job, JobStatus
from jobs.services import create_job
from jobs.worker import claim_next_job, execute_claimed_job
from orgs.models import CatalogSettings
from tests.jobs.base import JobTestCase


class DocumentJobApiTests(JobTestCase):
    """Verify durable Excel enqueue contracts."""

    def test_cover_page_job_rejects_missing_columns(self):
        """Invalid workbook contracts fail before consuming worker capacity."""

        response = self.client.post(
            "/api/tools/excel/jobs/cover-pages/",
            {"file": excel_upload(["Wrong Column"])},
            format="multipart",
            HTTP_IDEMPOTENCY_KEY="cover-pages-invalid-columns",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Job.objects.count(), 0)

    def test_cover_page_job_never_persists_unrelated_session_parameters(self):
        """The cover-page contract stores no JIRA session or unused browser state."""

        response = self.client.post(
            "/api/tools/excel/jobs/cover-pages/",
            {"file": excel_upload(REQUIRED_COLUMNS), "JSESSIONID": "secret-session"},
            format="multipart",
            HTTP_IDEMPOTENCY_KEY="cover-pages-session-safety",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Job.objects.get(pk=response.data["id"]).parameters, {})


class DocumentJobWorkerTests(JobTestCase):
    """Verify Excel executors produce durable artifacts."""

    @override_settings(COVER_PAGE_TEMPLATE_PATH="/missing/template.docx")
    def test_partial_cover_pages_report_bounded_source_rows_without_cell_contents(self):
        CatalogSettings.objects.create(
            pk=1, version=1, match_text="Example", match_label="Matched", default_label="Default",
        )
        incomplete = [[None, "A"], ["private-cell", "  "], [None, None, "x"]] * 20
        job, _ = create_job(
            self.user, "excel.cover_pages", "Cover pages", {}, excel_upload(REQUIRED_COLUMNS, incomplete)
        )
        execute_claimed_job(claim_next_job("excel-worker"), resolve_job_executor)
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.SUCCEEDED)
        summary = job.result_summary
        self.assertEqual(summary["created_count"], 1)
        self.assertEqual(summary["skipped_count"], 60)
        self.assertEqual(summary["warning_count"], 60)
        self.assertEqual(len(summary["skipped_rows"]), 50)
        self.assertEqual(summary["skipped_rows"][:3], [
            {"row": 3, "missing": ["Cover Page Number"]},
            {"row": 4, "missing": ["Cover Page Issue"]},
            {"row": 5, "missing": ["Cover Page Number", "Cover Page Issue"]},
        ])
        self.assertNotIn("private-cell", str(summary))
        with job.output_file.open("rb") as output, ZipFile(output) as archive:
            self.assertEqual(len(archive.namelist()), 1)

    @override_settings(COVER_PAGE_TEMPLATE_PATH="/missing/template.docx")
    def test_excel_executor_uses_safe_builtin_fallback(self):
        """Cover pages remain functional when no custom template is deployed."""

        CatalogSettings.objects.create(
            pk=1, version=1, match_text="Example", match_label="Matched", default_label="Default",
        )
        job, _ = create_job(
            self.user, "excel.cover_pages", "Cover pages", {}, excel_upload(REQUIRED_COLUMNS)
        )

        execute_claimed_job(claim_next_job("excel-worker"), resolve_job_executor)

        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.SUCCEEDED)
        with job.output_file.open("rb") as output, ZipFile(output) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), 1)
            self.assertNotIn("..", names[0])
            self.assertTrue(names[0].endswith(".docx"))


def word_upload():
    """Return a decoder-valid Word upload."""

    buffer = BytesIO()
    document = Document()
    document.add_paragraph("Merhaba dünya")
    document.save(buffer)
    return SimpleUploadedFile(
        "document.docx", buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def excel_upload(columns, extra_rows=()):
    """Return a decoder-valid workbook with one representative row."""

    buffer = BytesIO()
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(columns)
    worksheet.append(["B30/001" if column == "Cover Page Number" else "value" for column in columns])
    for row in extra_rows:
        worksheet.append(row)
    workbook.save(buffer)
    return SimpleUploadedFile(
        "cover-pages.xlsx", buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def outlook_upload(name="message.msg"):
    """Return a minimally signature-valid Outlook upload for API tests."""

    return SimpleUploadedFile(
        name, OLE_SIGNATURE + b"outlook-message", content_type="application/vnd.ms-outlook"
    )
