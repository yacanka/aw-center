"""Acceptance tests for verified DOORS module compliance imports."""

from tests.fixtures.workflow import CatalogTestMixin
import hashlib
import json
import shutil
import tempfile
from io import BytesIO

from openpyxl import Workbook, load_workbook
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from awcenter.private_files import open_verified_private_file
from jobs.contracts import JobExecutionFailure
from jobs.models import Job, JobStatus
from integrations.doors.job_executor import execute_doors_job
from orgs.models import Panel, PanelAtaChapter, Project, ProjectConfiguration, ProjectRoleAssignment

from compliance.doors_imports import DOORS_CONFIRMATION_SALT
from compliance.models import ComplianceDocument, CoverPage, DoorsImportMapping, ImportAudit, WorkflowEvent


class ComplianceDoorsImportTests(CatalogTestMixin, TestCase):
    @patch("integrations.doors.api_views.worker_unavailable_response", return_value=None)
    @patch("integrations.doors.job_executor.has_doors_target", return_value=True)
    def test_locked_default_restricts_queue_and_previously_exported_imports(self, _configured, _available):
        job = self.export_job([{"Document Name": "Existing", "Document No": "TD-1"}])
        values = {"job_id": job.pk, "mapping": {"Document Name": "document_name", "Document No": "document_no"}}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        url = "/api/integrations/doors/module-export-jobs/"
        data = {"project_slug": self.project.slug, "module_path": "/Project/Compliance"}
        queued = self.client.post(url, data, format="json", HTTP_IDEMPOTENCY_KEY="before-lock")
        self.assertEqual(queued.status_code, 201)
        ProjectConfiguration.objects.update_or_create(
            project=self.project, defaults={"doors_module_path": "/Project/Locked", "doors_module_path_editable": False},
        )
        with patch("integrations.doors.worker_tasks.execute_with_client") as run:
            with self.assertRaises(JobExecutionFailure):
                execute_doors_job(Job.objects.get(pk=queued.data["id"]))
            run.assert_not_called()
        self.assertEqual(self.client.post(url, data, format="json", HTTP_IDEMPOTENCY_KEY="other-path").status_code, 403)
        self.assertEqual(self.client.get(self.source_url(job)).status_code, 403)
        self.assertEqual(self.client.post(self.preview_url(), values, format="json").status_code, 403)
        values["confirmation_token"] = preview.data["confirmation_token"]
        self.assertEqual(self.client.post(self.confirm_url(), values, format="json").status_code, 403)
        self.assertFalse(ComplianceDocument.objects.exists())
        data["module_path"] = "/Project/Locked"
        self.assertEqual(self.client.post(url, data, format="json", HTTP_IDEMPOTENCY_KEY="locked-path").status_code, 201)
        settings = self.client.get("/api/projects/hys/compliance-documents/imports/doors/settings/").data
        self.assertEqual(settings, {"module_path": "", "default_module_path": data["module_path"],
                                    "module_path_editable": False})

    def setUp(self):
        self.media_directory = Path(tempfile.mkdtemp())
        self.settings_override = override_settings(
            MEDIA_ROOT=self.media_directory / "public",
            PRIVATE_MEDIA_ROOT=self.media_directory / "private",
        )
        self.settings_override.enable()
        self.project = Project.objects.get(slug="hys")
        self.user = get_user_model().objects.create_user("doors-import-editor")
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR,
            user=self.user,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def tearDown(self):
        self.settings_override.disable()
        shutil.rmtree(self.media_directory, ignore_errors=True)

    @patch("integrations.doors.api_views.worker_unavailable_response", return_value=None)
    @patch("integrations.doors.job_executor.has_doors_target", return_value=True)
    def test_scoped_export_rechecks_access_before_and_after_vendor_call(self, _configured, _available):
        url = "/api/integrations/doors/module-export-jobs/"
        payload = {"module_path": "/Synthetic/Compliance", "project_slug": self.project.slug}
        headers = {"HTTP_IDEMPOTENCY_KEY": "project-import"}
        grants = ProjectRoleAssignment.objects.filter(user=self.user)
        grants.update(can_integrate=False)
        self.assertEqual(self.client.post(url, payload, format="json", **headers).status_code, 403)
        grants.update(can_integrate=True, can_add=False)
        response = self.client.post(url, payload, format="json", **headers)
        self.assertEqual(response.status_code, 201, response.data)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.parameters["project_slug"], self.project.slug)
        calls = []

        def export(input_path, output_path):
            calls.append(True)
            grants.update(can_edit=False)
            return {"sha256_required": True}

        with patch.dict("integrations.doors.job_executor.DOORS_TASKS", {"doors.run_dxl": export}):
            for _ in range(2):
                with self.assertRaises(JobExecutionFailure) as denied:
                    execute_doors_job(job)
                self.assertEqual(denied.exception.code, "PROJECT_ROLE_REQUIRED")
        self.assertEqual(len(calls), 1)

    def test_import_requires_integration_and_filters_rows_by_each_write_permission(self):
        job = self.export_job([
            {"Document Name": "Existing", "Document No": "TD-1", "Notes": "Edited"},
            {"Document Name": "New", "Document No": "TD-2", "Notes": "Added"},
        ])
        mapping = {"Document Name": "document_name", "Document No": "document_no", "Notes": "notes"}
        values = {"job_id": job.pk, "mapping": mapping}
        existing = ComplianceDocument.objects.create(
            project=self.project, document_name="Existing", document_no="TD-1",
            cover_page=CoverPage.objects.create(project=self.project, number=""),
        )
        grants = ProjectRoleAssignment.objects.filter(project=self.project, user=self.user)
        grants.update(can_integrate=False)
        self.assertEqual(self.client.post(self.preview_url(), values, format="json").status_code, 403)
        grants.update(can_integrate=True, can_add=False)
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual((preview.data["updated_count"], preview.data["skipped_count"]), (1, 1))
        self.assertEqual(preview.data["skipped_summary"][0]["fields"]["permission"], "add")
        grants.update(can_add=True, can_edit=False)
        stale = {**values, "confirmation_token": preview.data["confirmation_token"]}
        self.assertEqual(self.client.post(self.confirm_url(), stale, format="json").status_code, 409)
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual((preview.data["created_count"], preview.data["skipped_count"]), (1, 1))
        self.assertEqual(preview.data["skipped_summary"][0]["fields"]["permission"], "edit")
        confirm = {**values, "confirmation_token": preview.data["confirmation_token"]}
        result = self.client.post(self.confirm_url(), confirm, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        existing.refresh_from_db()
        self.assertEqual(existing.version, 1)
        self.assertTrue(ComplianceDocument.objects.filter(document_no="TD-2", notes="Added").exists())

    def test_preview_confirm_uses_shared_validation_and_saves_successful_mapping(self):
        job = self.export_job(
            [
                {
                    "Document Title": "DOORS Document",
                    "Cover Code": "CP-D",
                    "Technical Number": "TD-D",
                }
            ]
        )
        mapping = {
            "Document Title": "document_name",
            "Cover Code": "cover_page_no",
            "Technical Number": "document_no",
        }

        preview = self.client.post(self.preview_url(), {"job_id": job.pk, "mapping": mapping}, format="json")
        confirmed = self.client.post(
            self.confirm_url(),
            {
                "job_id": job.pk,
                "mapping": mapping,
                "confirmation_token": preview.data["confirmation_token"],
            },
            format="json",
        )

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["created_count"], 1)
        self.assertEqual(confirmed.status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.document_name, "DOORS Document")
        self.assertEqual(document.cover_page.number, "CP-D")
        self.assertEqual(document.document_no, "TD-D")
        self.assertEqual(ImportAudit.objects.get().status, ImportAudit.Status.SUCCESS)
        saved = DoorsImportMapping.objects.get(project=self.project)
        self.assertEqual(saved.module_path, "/Project/Compliance")
        self.assertEqual(saved.mapping, mapping)

        source = self.client.get(self.source_url(job))
        self.assertEqual(source.status_code, 200)
        self.assertEqual(source.data["default_mapping"], mapping)
        remembered = self.client.get("/api/projects/hys/compliance-documents/imports/doors/settings/")
        self.assertEqual(remembered.status_code, 200)
        self.assertEqual(remembered.data["module_path"], "/Project/Compliance")

    def test_company_groups_documents_by_publisher_and_preserves_mixed_tbd_positions(self):
        job = self.export_job([
            {"Document Name": "Alpha\nBravo\nCharlie", "Document No": "D1\r\n tBd \r\nD3",
             "Issue": "1\n2\n3", "Company": "North"},
            {"Document Name": "Alpha", "Document No": "D1", "Issue": "4", "Company": "South"},
            {"Document Name": "Delta\nEcho", "Document No": "TBD\nTBD", "Issue": "", "Company": ""},
        ])
        source = self.client.get(self.source_url(job))
        self.assertEqual(source.status_code, 200, source.data)
        mapping = source.data["default_mapping"]
        self.assertEqual(mapping.get("Company"), "company")
        values = {"job_id": job.pk, "mapping": mapping}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["created_count"], 6, preview.data["invalid_documents"])
        confirmed = self.client.post(self.confirm_url(), {
            **values, "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertCountEqual(ComplianceDocument.objects.values_list(
            "document_name", "document_no", "document_issue", "company",
        ), [
            ("Alpha", "D1", "1", "North"), ("Bravo", None, "2", "North"), ("Charlie", "D3", "3", "North"),
            ("Alpha", "D1", "4", "South"), ("Delta", None, None, ""), ("Echo", None, None, ""),
        ])
        replay = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(replay.data["unchanged_count"], 6, replay.data["invalid_documents"])

    def test_different_panel_sets_keep_the_same_number_separate_on_import_and_replay(self):
        job = self.export_job([
            {"Title": "Report", "No": "D1", "Panel": panels, "Issue": issue}
            for panels, issue in (("A", "1"), ("B", "2"), ("A\nB", "3"), ("b\na", "3"), ("", "4"))
        ])
        values = {"job_id": job.pk, "mapping": {
            "Title": "document_name", "No": "document_no", "Panel": "panel", "Issue": "document_issue",
        }}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.data["created_count"], 4, preview.data)
        confirmed = self.client.post(self.confirm_url(), {
            **values, "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        documents = ComplianceDocument.objects.filter(project=self.project, document_no="D1")
        self.assertEqual({
            doc.document_issue: set(doc.panel_links.values_list("panel__name_key", flat=True)) for doc in documents
        }, {"1": {"a"}, "2": {"b"}, "3": {"a", "b"}, "4": set()})
        replay = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(replay.data["unchanged_count"], 4, replay.data)

    def test_company_mapping_requires_exact_header_and_one_publisher_per_source_row(self):
        job = self.export_job([{"Title": "Alpha", "Company 2": "North"}])
        self.assertEqual(self.client.get(self.source_url(job)).data["default_mapping"], {"Title": "document_name"})
        job = self.export_job([
            {"Title": "Alpha", "Şirket": "TBD"},
            {"Title": "Bravo", "Şirket": "East\nWest"},
        ])
        mapping = self.client.get(self.source_url(job)).data["default_mapping"]
        self.assertEqual(mapping, {"Title": "document_name", "Şirket": "company"})
        values = {"job_id": job.pk, "mapping": mapping}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.data["rejected_count"], 1)
        error, = preview.data["invalid_documents"]
        self.assertEqual(error["doors_object"]["absolute_number"], 2)
        self.assertIn("company", error["fields"])
        confirmed = self.client.post(self.confirm_url(), {
            **values, "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(ComplianceDocument.objects.get().company, "TBD")

    def test_saved_mapping_suggests_new_company_column_without_overriding_prior_choices(self):
        job = self.export_job([{"Title": "Alpha", "Company": "North", "Vendor": "South"}])
        saved = DoorsImportMapping.objects.create(
            project=self.project, module_path="/Project/Compliance", successful_at=timezone.now(),
            source_columns=["Title", "Vendor"], mapping={"Title": "document_name"},
        )
        source = self.client.get(self.source_url(job))
        self.assertEqual(source.data["default_mapping"], {"Title": "document_name", "Company": "company"})
        saved.source_columns.append("Company")
        saved.save(update_fields=["source_columns"])
        self.assertEqual(self.client.get(self.source_url(job)).data["default_mapping"], saved.mapping)
        saved.mapping["Vendor"] = "company"
        saved.save(update_fields=["mapping"])
        self.assertEqual(self.client.get(self.source_url(job)).data["default_mapping"], saved.mapping)

    def test_export_is_verified_once_per_request_and_again_at_confirmation(self):
        job = self.export_job([{"Title": "A"}])
        values = {"job_id": job.pk, "mapping": {"Title": "document_name"}}
        with patch("compliance.doors_imports.open_verified_private_file", wraps=open_verified_private_file) as opened:
            preview = self.client.post(self.preview_url(), values, format="json")
            self.assertEqual(preview.status_code, 200, preview.data)
            preview_reads = opened.call_count
            opened.reset_mock()
            values["confirmation_token"] = preview.data["confirmation_token"]
            confirmed = self.client.post(self.confirm_url(), values, format="json")
            self.assertEqual(confirmed.status_code, 201, confirmed.data)
            self.assertEqual((preview_reads, opened.call_count), (1, 1))
        self.assertEqual(ImportAudit.objects.get().source_sha256, job.output_sha256)

    def test_confirmation_rejects_changed_export_before_creating_an_audit(self):
        job = self.export_job([{"Title": "A"}])
        values = {"job_id": job.pk, "mapping": {"Title": "document_name"}}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        values["confirmation_token"] = preview.data["confirmation_token"]
        with job.output_file.open("ab") as export:
            export.write(b" ")
        confirmed = self.client.post(self.confirm_url(), values, format="json")
        self.assertEqual(confirmed.status_code, 400, confirmed.data)
        self.assertIn("integrity", str(confirmed.data))
        self.assertFalse(ComplianceDocument.objects.exists())
        self.assertFalse(ImportAudit.objects.exists())

    def test_doors_import_uses_the_same_project_progress_endpoint(self):
        job = self.export_job([{"Title": "A"}, {"Title": "B"}])
        preview_id, confirm_id = str(uuid4()), str(uuid4())
        values = {"job_id": job.pk, "mapping": {"Title": "document_name"}, "progress_id": preview_id}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)

        values.update(confirmation_token=preview.data["confirmation_token"], progress_id=confirm_id)
        confirmed = self.client.post(self.confirm_url(), values, format="json")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        base = "/api/projects/hys/compliance-documents/imports/progress/"
        for progress_id in (preview_id, confirm_id):
            progress = self.client.get(base + progress_id + "/")
            self.assertEqual(progress.status_code, 200)
            self.assertEqual(progress.data["progress"]["phase"], "complete")
            self.assertEqual(progress.data["progress"]["percentage"], 100)

    def test_invalid_identity_text_only_rejects_its_own_document(self):
        job = self.export_job([
            {"Name": "First", "No": "D\x001"},
            {"Name": "Second", "No": "D2"},
        ])
        values = {"job_id": job.pk, "mapping": {"Name": "document_name", "No": "document_no"}}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["invalid_documents"][0]["source_rows"], [1])
        self.assertIn("document_no", preview.data["invalid_documents"][0]["fields"])
        values["confirmation_token"] = preview.data["confirmation_token"]
        confirmed = self.client.post(self.confirm_url(), values, format="json")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(list(ComplianceDocument.objects.values_list("document_no", flat=True)), ["D2"])

    def test_excel_and_doors_expand_and_merge_the_same_documents(self):
        Panel.objects.create(project=self.project, name="Hydraulics", ata="27-00")
        Panel.objects.create(project=self.project, name="Electrical", ata="29-00")
        columns = ["Document Name", "Document No", "Issue", "Panel", "ATA", "MoC", "Cover Page No", "Responsible"]
        records = [
            ["Report", "001\n002", "", "06-Hydraulics\nElectrical", "27", "1", "CP-1", "Team A\nTeam B\nTeam C"],
            ["", "001", "Issue 2", "10- Electrical\nHydraulics", "29", "2", "CP-1", "Team A; Team B; Team C"],
            ["A\nB", "", "3\n4", "Systems", "Hardware\nSoftware", "", "", ""],
        ]
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(columns)
        for record in records:
            sheet.append(record)
        content = BytesIO()
        workbook.save(content)
        def upload():
            return SimpleUploadedFile("records.xlsx", content.getvalue(),
                                      content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        root = "/api/projects/hys/compliance-documents/imports/"
        excel = self.client.post(root + "preview/", {"file": upload()})
        job = self.export_job([dict(zip(columns, record)) for record in reversed(records)])
        values = {"job_id": job.pk, "mapping": dict(zip(columns, [
            "document_name", "document_no", "document_issue", "panel", "ata", "moc", "cover_page_no", "responsible",
        ]))}
        doors = self.client.post(self.preview_url(), values, format="json")
        for preview in (excel, doors):
            self.assertEqual(preview.data["created_count"], 4, preview.data)
            self.assertEqual(preview.data["total_rows"], 3)
            self.assertEqual(preview.data["invalid_documents"], [])
            self.assertEqual([w["code"] for w in preview.data["warnings"]], ["IMPORT_SHARED_COVER_NUMBER"])
        response = self.client.post(root + "confirm/", {"file": upload(), "confirmation_token": excel.data["confirmation_token"]})
        self.assertEqual(response.status_code, 201, response.data)
        first = ComplianceDocument.objects.get(document_no="001")
        for number in ("001", "002"):
            self.assertEqual(ComplianceDocument.objects.get(document_no=number).responsible, "Team A\nTeam B\nTeam C")
        self.assertEqual((first.document_issue, first.moc), ("2", "M"))
        self.assertCountEqual(first.ata_links.values_list("panel_chapter__panel__name", "ata"), [
            ("Hydraulics", "27-00"), ("Electrical", "29-00"),
        ])
        self.assertEqual(ComplianceDocument.objects.get(document_name="A").document_issue, "3")
        self.assertCountEqual(ComplianceDocument.objects.get(document_name="A").ata_links.values_list(
            "panel_chapter__panel__name", "ata",
        ), [("Systems", "Hardware"), ("Systems", "Software")])
        rerun = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(rerun.data["unchanged_count"], 4, rerun.data)
        result = self.client.post(self.confirm_url(), {**values, "confirmation_token": rerun.data["confirmation_token"]}, format="json")
        self.assertEqual(result.status_code, 201)
        first.refresh_from_db()
        self.assertEqual(first.version, 1)

    @staticmethod
    def mixed_assignments(owner, chapters):
        # Each fragment carries the full document identity, plus its own ATA evidence.
        names = ["Avionics", "Flight Controls", "Electronics"]
        if owner not in names:
            return None
        return json.dumps({
            "panel_assignments": [
                {"name": name, "ata_chapters": chapters.splitlines() if name == owner else []}
                for name in names
            ],
            "unassigned_ata_chapters": [],
        })

    def test_excel_mixed_ata_assignments_and_ambiguity_on_one_document(self):
        def submit(rows):
            book = Workbook()
            book.active.append(["Document Name", "Document No", "Panel", "ATA", "Panel ATA Assignments"])
            for panels, chapters in rows:
                book.active.append(["System report", "MIX-1", "Avionics\nFlight Controls\nElectronics", chapters,
                                    self.mixed_assignments(panels, chapters)])
            content = BytesIO()
            book.save(content)
            book.close()

            def post(stage, **extra):
                upload = SimpleUploadedFile("mixed.xlsx", content.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                url = f"/api/projects/hys/compliance-documents/imports/{stage}/"
                return self.client.post(url, {"file": upload, **extra})

            return post

        self.check_mixed_ata_assignments(submit)

    def test_doors_mixed_ata_assignments_and_ambiguity_on_one_document(self):
        def submit(rows):
            job = self.export_job([
                {"Title": "System report", "No": "MIX-1", "Panel": "Avionics\nFlight Controls\nElectronics",
                 "ATA": ata, "Assignments": self.mixed_assignments(panel, ata)}
                for panel, ata in reversed(rows)
            ])
            mapping = {"Title": "document_name", "No": "document_no", "Panel": "panel", "ATA": "ata",
                       "Assignments": "panel_assignments"}

            def post(stage, **extra):
                url = f"/api/projects/hys/compliance-documents/imports/doors/{stage}/"
                return self.client.post(url, {"job_id": job.pk, "mapping": mapping, **extra}, format="json")

            return post

        self.check_mixed_ata_assignments(submit)

    def check_mixed_ata_assignments(self, submit):
        Panel.objects.create(project=self.project, name="Flight Controls", ata="27-00")
        mixed = ("Avionics\nFlight Controls\nElectronics", "Software\n24\n27\nHardware")
        ambiguous = [mixed, ("Electronics", "Hardware"), ("Avionics", "Hardware")]
        resolved = [mixed, ("Electronics", "Hardware\n24"), ("Avionics", "Software")]
        partial = {"27-00": "Flight Controls", "24-00": None, "Hardware": None, "Software": None}
        complete = {**partial, "24-00": "Electronics", "Hardware": "Electronics", "Software": "Avionics"}

        # Once catalogued, a chapter with contradictory source rows stays
        # unassigned on this document while its catalog owner stays intact.
        catalog_conflict = {**complete, "Hardware": None}
        for outcome, rows, links, catalog_links in [
            ("created_count", ambiguous, partial, partial),
            ("updated_count", resolved, complete, complete),
            ("unchanged_count", resolved, complete, complete),
            ("updated_count", ambiguous, catalog_conflict, complete),
        ]:
            with self.subTest(outcome=outcome, expected_links=links):
                post = submit(rows)
                preview = post("preview")
                self.assertEqual(preview.status_code, 200, preview.data)
                self.assertEqual(preview.data[outcome], 1, preview.data)
                self.assertEqual(preview.data["invalid_documents"], [])
                warnings = [(w["code"], w["fields"]["ata"]) for w in preview.data["warnings"]]
                unassigned = sorted(ata for ata, panel in links.items() if panel is None)
                self.assertEqual(warnings, [("IMPORT_ATA_UNASSIGNED", unassigned)] if unassigned else [])

                confirmed = post("confirm", confirmation_token=preview.data["confirmation_token"])
                self.assertEqual(confirmed.status_code, 201, confirmed.data)
                self.assertEqual(confirmed.data["warnings"], preview.data["warnings"])
                doc = ComplianceDocument.objects.get(project=self.project, document_no="MIX-1")
                self.assertCountEqual(doc.ata_links.values_list("ata", "panel_chapter__panel__name"), links.items())
                catalog = PanelAtaChapter.objects.filter(project=self.project)
                self.assertCountEqual(catalog.values_list("ata", "panel__name"),
                                      [(ata, name) for ata, name in catalog_links.items() if name is not None])

    def test_doors_to_excel_round_trip_preserves_mixed_and_unassigned_ata(self):
        project_docs = ComplianceDocument.objects.filter(project=self.project)
        # Both source panels claim 24. A flat Excel import could wrongly
        # reattach it to Electronics because the catalog already has that pair.
        electronics = Panel.objects.create(project=self.project, name="Electronics", ata="24-00")
        job = self.export_job([
            {"Title": "System report", "No": "MIX-1", "Assignments": self.mixed_assignments(panel, ata)}
            for panel, ata in [
                ("Flight Controls", "27"), ("Electronics", "Hardware\n24"), ("Avionics", "Software\n24"),
            ]
        ])
        source = {"job_id": job.pk, "mapping": {
            "Title": "document_name", "No": "document_no", "Assignments": "panel_assignments",
        }}
        preview = self.client.post(self.preview_url(), source, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual([(w["code"], w["fields"]["ata"]) for w in preview.data["warnings"]],
                         [("IMPORT_ATA_UNASSIGNED", ["24-00"])])
        confirmed = self.client.post(self.confirm_url(), {
            **source, "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        doc = project_docs.get()
        version = doc.version
        assigned = {"Flight Controls": ["27-00"], "Electronics": ["Hardware"], "Avionics": ["Software"]}
        expected_links = [(code, panel) for panel, codes in assigned.items() for code in codes] + [("24-00", None)]
        self.assertCountEqual(doc.ata_links.values_list("ata", "panel_chapter__panel__name"), expected_links)

        root = "/api/projects/hys/compliance-documents/"
        exported = self.client.get(root + "export/")
        self.assertEqual(exported.status_code, 200)
        book = load_workbook(BytesIO(exported.content), read_only=True)
        try:
            header, values = book.active.values
            record = dict(zip(header, values))
            self.assertEqual(record["AW Center Kimliği"], str(doc.pk))
            relation_rows = tuple(book["Panel Atamaları"].values)[1:]
            self.assertCountEqual(
                relation_rows, [(record["Belge Referansı"], panel, ata) for ata, panel in expected_links]
            )
        finally:
            book.close()

        def upload():
            return SimpleUploadedFile("export.xlsx", exported.content,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        preview = self.client.post(root + "imports/preview/", {"file": upload()})
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["unchanged_count"], 1, preview.data)
        self.assertEqual(preview.data["panel_changes"], [])
        confirmed = self.client.post(root + "imports/confirm/", {
            "file": upload(), "confirmation_token": preview.data["confirmation_token"],
        })
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(confirmed.data["unchanged_count"], 1)
        after = project_docs.get()
        self.assertEqual((after.pk, after.version), (doc.pk, version))
        self.assertCountEqual(after.ata_links.values_list("ata", "panel_chapter__panel__name"), expected_links)
        self.assertEqual(PanelAtaChapter.objects.get(project=self.project, ata="24-00").panel_id, electronics.pk)

    def test_source_suggests_bilingual_document_fields_and_omits_removed_path(self):
        job = self.export_job([{
            "Uyum Dokümanı": "Document", "Document No": "TD-1", "Doküman Revizyonu": "B",
            "Kapak No": "CP-1", "Cover Page Revision": "C", "Dosya Yolu": "private/path",
        }])
        source = self.client.get(self.source_url(job))
        self.assertEqual(source.status_code, 200, source.data)
        self.assertEqual(source.data["default_mapping"], {
            "Uyum Dokümanı": "document_name", "Document No": "document_no", "Doküman Revizyonu": "document_issue",
            "Kapak No": "cover_page_no", "Cover Page Revision": "cover_page_issue",
        })
        self.assertNotIn("path", {field["key"] for field in source.data["target_fields"]})

    def test_dashboard_does_not_offer_unmapped_doors_defaults(self):
        from django.contrib.auth.models import Group
        from users.dashboard_role import DASHBOARD_USER_GROUP

        url = "/api/projects/hys/compliance-documents/imports/doors/settings/"
        path = "/Example/Register"
        ProjectConfiguration.objects.update_or_create(project=self.project, defaults={"doors_module_path": path})
        self.assertEqual(self.client.get(url).data["default_module_path"], path)
        self.user.groups.add(Group.objects.get_or_create(name=DASHBOARD_USER_GROUP)[0])
        self.assertEqual(self.client.get(url).data, {"module_path": ""})
        DoorsImportMapping.objects.create(
            project=self.project, module_path=path, successful_at=timezone.now(), mapping={}, source_columns=[],
        )
        self.assertEqual(self.client.get(url).data, {"module_path": path, "default_module_path": path})

    def test_remembered_source_is_project_scoped_and_editor_only(self):
        url = "/api/projects/hys/compliance-documents/imports/doors/settings/"
        self.assertEqual(self.client.get(url).data, {"module_path": ""})
        DoorsImportMapping.objects.create(
            project=Project.objects.get(slug="aesa"), module_path="/Other/Module",
            successful_at=timezone.now(), mapping={}, source_columns=[],
        )
        self.assertEqual(self.client.get(url).data, {"module_path": ""})
        ProjectRoleAssignment.objects.filter(user=self.user).update(role="viewer")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_doors_multiple_mocs_are_normalized_and_invalid_mocs_rejected(self):
        job = self.export_job([
            {"Title": "Multiple MOCs", "Cover": "CP-M", "MOC": "1\n2 / 3"},
            {"Title": "Invalid MOC", "Cover": "CP-M", "MOC": "1,A"},
        ])
        values = {
            "job_id": job.pk,
            "mapping": {"Title": "document_name", "Cover": "cover_page_no", "MOC": "moc"},
        }
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["created_count"], 1, preview.data)
        self.assertEqual(preview.data["rejected_count"], 1)
        self.assertIn("moc", preview.data["invalid_documents"][0]["fields"])
        confirmed = self.client.post(self.confirm_url(), {
            **values, "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(confirmed.status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.document_name, "Multiple MOCs")
        self.assertEqual(document.moc, "M")
        self.assertEqual(document.moc_values, ["1", "2", "3"])

    def test_iso_export_dates_survive_preview_confirmation_independently(self):
        job = self.export_job([
            {"Title": "Dated", "Cover": "CP-D", "Target": "2028-02-29", "Revised": "2028-03-15", "Delivery": "2028-02-01", "Effective": "", "Status": ""},
            {"Title": "Undated", "Cover": "CP-D", "Target": "", "Delivery": None, "Effective": "", "Status": ""},
            {"Title": "01 October 2026 Thursday", "Cover": "CP-D", "Target": "", "Delivery": "", "Effective": "2026-10-01", "Status": "To Be Issued"},
        ])
        mapping = {
            "Title": "document_name", "Cover": "cover_page_no", "Target": "target_date",
            "Revised": "revised_target_date", "Delivery": "release_date", "Effective": "effective_date", "Status": "status",
        }
        values = {"job_id": job.pk, "mapping": mapping}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["created_count"], 3)
        self.assertEqual(preview.data["rejected_count"], 0)
        confirmed = self.client.post(self.confirm_url(), {
            **values, "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(confirmed.status_code, 201)
        document = ComplianceDocument.objects.get(document_name="Dated")
        self.assertEqual(document.target_date, date(2028, 2, 29))
        self.assertEqual(document.revised_target_date, date(2028, 3, 15))
        self.assertEqual(document.release_date, date(2028, 2, 1))
        self.assertEqual(
            list(document.workflow_events.order_by("sequence").values_list("effective_date", flat=True)),
            [],
        )
        undated = ComplianceDocument.objects.get(document_name="Undated")
        self.assertIsNone(undated.target_date)
        self.assertIsNone(undated.release_date)
        effective = ComplianceDocument.objects.get(document_name="01 October 2026 Thursday")
        self.assertEqual(effective.workflow_events.get().effective_date, date(2026, 10, 1))

    def test_invalid_export_date_is_rejected_with_doors_object_context(self):
        job = self.export_job([{"Title": "Invalid date", "Cover": "CP-D", "Target": "2026-02-29"}])
        preview = self.client.post(self.preview_url(), {
            "job_id": job.pk,
            "mapping": {"Title": "document_name", "Cover": "cover_page_no", "Target": "target_date"},
        }, format="json")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["rejected_count"], 1)
        error = preview.data["invalid_documents"][0]
        self.assertIn("target_date", error["fields"])
        self.assertEqual(error["doors_object"], {"absolute_number": 1, "identifier": "REQ-1"})
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_explicit_out_of_order_transition_is_rejected_in_doors_preview(self):
        cover = CoverPage.objects.create(project=self.project, number="CP-D")
        document = ComplianceDocument.objects.create(
            project=self.project, cover_page=cover, document_name="Existing", status="to_be_issued",
        )
        WorkflowEvent.objects.create(
            document=document, sequence=1, status="to_be_issued",
            effective_date=date(2028, 9, 20), source=WorkflowEvent.Source.IMPORT,
        )
        job = self.export_job([{
            "Title": "Existing", "Cover": "CP-D", "Status": "Authority Review",
            "Effective": "2028-09-10", "Delivery": "2028-09-01",
        }])
        preview = self.client.post(self.preview_url(), {
            "job_id": job.pk,
            "mapping": {
                "Title": "document_name", "Cover": "cover_page_no", "Status": "status",
                "Effective": "effective_date", "Delivery": "release_date",
            },
        }, format="json")

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["rejected_count"], 1)
        self.assertIn("effective_date", preview.data["invalid_documents"][0]["fields"])

    def test_doors_proposed_corrections_keep_source_object_and_require_confirmation(self):
        job = self.export_job([{
            "Title": "First\n\nSecond", "No": "D1\n\nD2", "Issue": "A\n\nB", "Panel": "Structures", "ATA": "190",
        }])
        values = {"job_id": job.pk, "mapping": {
            "Title": "document_name", "No": "document_no", "Issue": "document_issue", "Panel": "panel", "ATA": "ata",
        }}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.data["created_count"], 2, preview.data)
        self.assertEqual(preview.data["warning_count"], 2)
        self.assertEqual({w["code"] for w in preview.data["warnings"]},
                         {"IMPORT_ATA_LEADING_ZERO", "IMPORT_EMPTY_LINES_REMOVED"})
        for warning in preview.data["warnings"]:
            self.assertEqual(warning["doors_object"]["identifier"], "REQ-1")
        self.assertFalse(ComplianceDocument.objects.exists())
        values["confirmation_token"] = preview.data["confirmation_token"]
        result = self.client.post(self.confirm_url(), values, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["warnings"], preview.data["warnings"])
        self.assertEqual(ComplianceDocument.objects.filter(ata_links__ata="01-90").count(), 2)

    def test_doors_import_accepts_a_conflicting_chapter_without_renaming_its_catalog_panel(self):
        existing = Panel.objects.create(project=self.project, ata="27-00", name="Old")
        job = self.export_job([
            {"Title": "First", "Cover": "CP-P", "Panel": "New", "ATA": "29"},
            {"Title": "Second", "Cover": "CP-P", "Panel": "Renamed", "ATA": "27"},
        ])
        values = {"job_id": job.pk, "mapping": {"Title": "document_name", "Cover": "cover_page_no", "Panel": "panel", "ATA": "ata"}}
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["created_count"], 2)
        self.assertEqual(preview.data["rejected_count"], 0)
        self.assertEqual(preview.data["warning_count"], 2)
        ata_warning, repeat_warning = preview.data["warnings"]
        self.assertEqual(ata_warning["fields"], {"ata": ["27-00"]})
        self.assertEqual(ata_warning["source_rows"], [2])
        self.assertEqual(repeat_warning["code"], "IMPORT_SHARED_COVER_NUMBER")
        self.assertEqual(len(repeat_warning["doors_objects"]), 2)
        self.assertEqual(len(preview.data["panel_changes"]), 2)
        self.assertFalse(Panel.objects.filter(project=self.project, ata="29-00").exists())
        response = self.client.post(self.confirm_url(), {
            **values, "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(response.status_code, 201)
        existing.refresh_from_db()
        self.assertEqual(existing.name, "Old")
        self.assertEqual(list(existing.ata_chapters.values_list("ata", flat=True)), ["27-00"])
        second = ComplianceDocument.objects.get(document_name="Second")
        self.assertEqual(second.panel.name, "Renamed")
        self.assertIsNone(second.ata_links.get(ata="27-00").panel_chapter_id)
        self.assertEqual(response.data["warnings"], preview.data["warnings"])
        self.assertEqual(ImportAudit.objects.get().warning_summary, preview.data["warnings"])
        self.assertEqual(ComplianceDocument.objects.get(document_name="First").panel.ata, "29-00")

    def test_confirmation_is_bound_to_reviewed_mapping(self):
        job = self.export_job(
            [{"Document Title": "DOORS Document", "Cover Code": "CP-D"}]
        )
        mapping = {"Document Title": "document_name", "Cover Code": "cover_page_no"}
        preview = self.client.post(self.preview_url(), {"job_id": job.pk, "mapping": mapping}, format="json")

        response = self.client.post(
            self.confirm_url(),
            {
                "job_id": job.pk,
                "mapping": {"Document Title": "cover_page_no", "Cover Code": "document_name"},
                "confirmation_token": preview.data["confirmation_token"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "COMPDOC_IMPORT_PREVIEW_MISMATCH")
        self.assertIn("confirmation_token", response.data["errors"])
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_only_expired_signed_doors_previews_can_be_refreshed(self):
        job = self.export_job([{"Document Title": "DOORS Document"}])
        values = {"job_id": job.pk, "mapping": {"Document Title": "document_name"}}
        with patch.object(signing.TimestampSigner, "timestamp", return_value="1"):
            token = self.client.post(self.preview_url(), values, format="json").data["confirmation_token"]
        for value, code in ((token, "COMPDOC_IMPORT_PREVIEW_EXPIRED"), ("", "COMPDOC_IMPORT_CONFIRMATION_REQUIRED")):
            with self.subTest(code=code):
                response = self.client.post(self.confirm_url(), {**values, "confirmation_token": value}, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], code)
                self.assertIn("confirmation_token", response.data["errors"])
        self.assertFalse(ComplianceDocument.objects.exists())
        self.assertFalse(ImportAudit.objects.exists())
        self.assertFalse(DoorsImportMapping.objects.exists())

    def test_confirmation_requires_a_new_preview_after_document_fields_change(self):
        job = self.export_job([{"Document Title": "DOORS Document", "Cover Code": "CP-D"}])
        values = {
            "job_id": job.pk,
            "mapping": {"Document Title": "document_name", "Cover Code": "cover_page_no"},
        }
        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        payload = signing.loads(preview.data["confirmation_token"], salt=DOORS_CONFIRMATION_SALT)
        legacy_token = signing.dumps(payload, salt="awcenter.compliance-doors-import.v2")

        response = self.client.post(self.confirm_url(), {**values, "confirmation_token": legacy_token}, format="json")

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["code"], "COMPDOC_IMPORT_PREVIEW_INVALID")
        self.assertIn("confirmation_token", response.data["errors"])
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_source_reports_real_values_and_canonical_required_fields(self):
        job = self.export_job([
            {" Başlık ": "Document", "Count": 0, "Empty": " \t"},
            {" Başlık ": "", "Count": False, "Empty": None},
        ])

        response = self.client.get(self.source_url(job))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["columns"], [" Başlık ", "Count", "Empty"])
        self.assertEqual(response.data["column_summaries"], {
            " Başlık ": {"populated_count": 1, "examples": ["Document"]},
            "Count": {"populated_count": 2, "examples": ["0", "False"]},
            "Empty": {"populated_count": 0, "examples": []},
        })
        self.assertEqual(
            [field["key"] for field in response.data["target_fields"] if field["required"]],
            ["document_name"],
        )

    def test_exact_attribute_mapping_reports_the_empty_object_only(self):
        job = self.export_job([
            {" Başlık ": "Document", "Başlık": "", "Cover": "CP-D"},
            {" Başlık ": " \t", "Başlık": "Other attribute is populated", "Cover": "CP-D"},
        ])

        response = self.client.post(self.preview_url(), {
            "job_id": job.pk, "mapping": {" Başlık ": "document_name", "Cover": "cover_page_no"},
        }, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["created_count"], 1)
        self.assertEqual(response.data["rejected_count"], 1)
        error = response.data["invalid_documents"][0]
        self.assertEqual(error["row"], 2)
        self.assertEqual(error["doors_object"], {"absolute_number": 2, "identifier": "REQ-2"})
        self.assertIn("document_name", error["fields"])

    def test_zero_attribute_is_preserved_through_preview_and_confirmation(self):
        job = self.export_job([{"Title": 0, "Cover": 0}])
        mapping = {"Title": "document_name", "Cover": "cover_page_no"}
        preview = self.client.post(self.preview_url(), {
            "job_id": job.pk, "mapping": mapping,
        }, format="json")

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["created_count"], 1)
        self.assertEqual(preview.data["rejected_count"], 0)
        response = self.client.post(self.confirm_url(), {
            "job_id": job.pk, "mapping": mapping,
            "confirmation_token": preview.data["confirmation_token"],
        }, format="json")
        self.assertEqual(response.status_code, 201)
        document = ComplianceDocument.objects.get()
        self.assertEqual(document.document_name, "0")
        self.assertEqual(document.cover_page.number, "0")

    def test_doors_import_treats_tbd_attributes_as_blank(self):
        job = self.export_job([{"Title": "Report", "Cover": "TBD", "ATA": " tbd ", "Status": "TBD"}])
        mapping = {"Title": "document_name", "Cover": "cover_page_no", "ATA": "ata", "Status": "status"}
        values = {"job_id": job.pk, "mapping": mapping}

        preview = self.client.post(self.preview_url(), values, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual((preview.data["created_count"], preview.data["rejected_count"]), (1, 0), preview.data)
        values["confirmation_token"] = preview.data["confirmation_token"]
        confirmed = self.client.post(self.confirm_url(), values, format="json")
        self.assertEqual(confirmed.status_code, 201, confirmed.data)

        document = ComplianceDocument.objects.get()
        self.assertEqual(document.cover_page.number, "")
        self.assertEqual(document.status, "unknown")
        self.assertFalse(document.ata_links.exists())

    def test_partial_import_does_not_replace_last_successful_mapping(self):
        previous = DoorsImportMapping.objects.create(
            project=self.project,
            module_path="/Project/Compliance",
            mapping={"Old Name": "document_name", "Old Cover": "cover_page_no"},
            source_columns=["Old Name", "Old Cover"],
            updated_by=self.user,
            successful_at="2026-01-01T00:00:00Z",
        )
        job = self.export_job(
            [
                {"Document Title": "Valid", "Cover Code": "CP-1"},
                {"Document Title": "", "Cover Code": "CP-INVALID"},
            ]
        )
        mapping = {"Document Title": "document_name", "Cover Code": "cover_page_no"}
        preview = self.client.post(self.preview_url(), {"job_id": job.pk, "mapping": mapping}, format="json")
        response = self.client.post(
            self.confirm_url(),
            {
                "job_id": job.pk,
                "mapping": mapping,
                "confirmation_token": preview.data["confirmation_token"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], ImportAudit.Status.PARTIAL)
        previous.refresh_from_db()
        self.assertEqual(previous.mapping, {"Old Name": "document_name", "Old Cover": "cover_page_no"})

    def test_source_is_owner_scoped(self):
        job = self.export_job([{"Document Title": "Doc", "Cover Code": "CP"}])
        other_user = get_user_model().objects.create_user("other-doors-importer")
        ProjectRoleAssignment.objects.create(
            project=self.project,
            domain=ProjectRoleAssignment.Domain.COMPLIANCE,
            role=ProjectRoleAssignment.Role.EDITOR,
            user=other_user,
        )
        self.client.force_authenticate(other_user)

        response = self.client.get(self.source_url(job))

        self.assertEqual(response.status_code, 404)

    def test_truncated_module_export_is_rejected_instead_of_partially_imported(self):
        job = self.export_job(
            [{"Document Title": "Doc", "Cover Code": "CP"}],
            truncated=True,
        )

        response = self.client.get(self.source_url(job))

        self.assertEqual(response.status_code, 400)
        self.assertIn(response.data["code"], {"IMPORT_ROW_LIMIT", "VALIDATION_ERROR"})
        self.assertFalse(ComplianceDocument.objects.exists())

    @override_settings(MAX_DOORS_COLUMNS=250)
    def test_source_accepts_configured_column_limit_and_rejects_overflow(self):
        for count, expected_status in ((250, 200), (251, 400)):
            with self.subTest(columns=count):
                job = self.export_job([{f"Field {index}": "value" for index in range(count)}])
                response = self.client.get(self.source_url(job))
                self.assertEqual(response.status_code, expected_status)

    @override_settings(MAX_DOORS_COLUMNS=2)
    def test_source_enforces_lower_configured_column_limit(self):
        job = self.export_job([{"Title": "Doc", "Cover": "CP", "Extra": "value"}])
        response = self.client.get(self.source_url(job))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOORS_IMPORT_COLUMN_LIMIT")
        self.assertIn("2-field", response.data["detail"])

    def test_unreadable_storage_and_malformed_rows_have_distinct_causes(self):
        job = self.export_job([{"Title": "Doc"}, {"Title": {"private-marker": True}}])
        response = self.client.get(self.source_url(job))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOORS_IMPORT_SOURCE_INVALID")
        self.assertIn("row 2", response.data["detail"])
        self.assertNotIn("private-marker", str(response.data))
        for error, code, expected in (
            (FileNotFoundError("private-marker"), "DOORS_IMPORT_SOURCE_UNAVAILABLE", "missing"),
            (PermissionError("private-marker"), "DOORS_IMPORT_SOURCE_DENIED", "permission"),
        ):
            with self.subTest(code=code), patch("compliance.doors_imports.open_verified_private_file", side_effect=error):
                response = self.client.get(self.source_url(job))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], code)
                self.assertIn(expected, response.data["detail"])
                self.assertNotIn("private-marker", str(response.data))

    @override_settings(MAX_DOORS_COLUMNS=250)
    def test_attribute_truncation_is_rejected_with_configured_limit(self):
        job = self.export_job([{"Title": "Doc"}], attributes_truncated=True)
        response = self.client.get(self.source_url(job))
        self.assertEqual(response.status_code, 400)
        self.assertIn("250-field", str(response.data))
        self.assertFalse(ComplianceDocument.objects.exists())

    def test_import_requires_a_job_scoped_to_this_project(self):
        job = self.export_job([{"Title": "Document"}])
        for parameters in ({}, {"project_slug": "hrj"}):
            job.parameters = parameters
            job.save(update_fields=["parameters"])
            self.assertEqual(self.client.get(self.source_url(job)).status_code, 404)

    @patch("integrations.doors.api_views.worker_unavailable_response", return_value=None)
    @patch("integrations.doors.job_executor.has_doors_target", return_value=True)
    def test_disabling_doors_blocks_queue_source_and_pending_worker(self, _configured, _available):
        source = self.export_job([{"Title": "Document"}])
        url = "/api/integrations/doors/module-export-jobs/"
        payload = {"module_path": "/Synthetic/Compliance", "project_slug": self.project.slug}
        response = self.client.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="before-disable")
        self.assertEqual(response.status_code, 201, response.data)
        job = Job.objects.get(pk=response.data["id"])
        self.project.module_links.filter(domain="doors").delete()
        self.assertEqual(self.client.get(self.source_url(source)).status_code, 403)
        self.assertEqual(self.client.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="blocked").status_code, 403)
        with patch.dict("integrations.doors.job_executor.DOORS_TASKS", {"doors.run_dxl": self.fail}):
            with self.assertRaises(JobExecutionFailure) as denied:
                execute_doors_job(job)
        self.assertEqual(denied.exception.code, "PROJECT_ROLE_REQUIRED")

    def export_job(self, rows, *, truncated=False, attributes_truncated=False):
        columns = list(rows[0])
        payload = {
            "type": "doors_module_export",
            "schema_version": 1,
            "module_path": "/Project/Compliance",
            "columns": columns,
            "count": len(rows),
            "truncated": truncated,
            "attributes_truncated": attributes_truncated,
            "results": [
                {
                    "absolute_number": index,
                    "identifier": f"REQ-{index}",
                    "level": 1,
                    "attributes": row,
                }
                for index, row in enumerate(rows, start=1)
            ],
        }
        encoded = json.dumps(payload).encode()
        job = Job.objects.create(
            owner=self.user,
            kind="doors.run_dxl",
            title="Export DOORS module for compliance import",
            parameters={"project_slug": self.project.slug},
            status=JobStatus.SUCCEEDED,
            progress=100,
            input_file=SimpleUploadedFile("doors-operation.json", b"{}"),
            input_name="doors-operation.json",
            input_sha256=hashlib.sha256(b"{}").hexdigest(),
            output_name="doors-result.json",
            output_sha256=hashlib.sha256(encoded).hexdigest(),
        )
        job.output_file.save("doors-result.json", ContentFile(encoded), save=True)
        return job

    @staticmethod
    def source_url(job):
        return f"/api/projects/hys/compliance-documents/imports/doors/sources/{job.pk}/"

    @staticmethod
    def preview_url():
        return "/api/projects/hys/compliance-documents/imports/doors/preview/"

    @staticmethod
    def confirm_url():
        return "/api/projects/hys/compliance-documents/imports/doors/confirm/"
