"""Exercise real export endpoints and job fencing with an in-process DOORS boundary."""

import json
import re
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from awcenter.job_executors import resolve_worker_executor
from compliance.doors_export_access import APPLY_KIND, PREVIEW_KIND, approved_databases
from compliance.doors_export_plan import FIELDS
from compliance.models import ComplianceDocument, CoverPage, DocumentPurgeAudit, DoorsExportBinding, DoorsImportMapping
from integrations.doors import DoorsClient, DoorsClientConfig
from integrations.doors.compliance_export import ApplyResult, TargetRow, TargetSnapshot, apply_target, read_target
from integrations.doors.exceptions import DoorsDxlError, DoorsOperationError
from jobs.models import Job, JobStatus
from jobs.worker import claim_specific_job, execute_claimed_job
from orgs.models import DoorsExportTarget, Panel, Project, ProjectCapability, ProjectConfiguration, ProjectRoleAssignment
from users.dashboard_role import DASHBOARD_USER_GROUP


PATH = "/Engineering/Approved/Compliance"
DATABASE = "test-doors-database"
MODULE_ID = "test-doors-module"
SCHEMA = {field.key: field.kind for field in FIELDS}


class ComplianceDoorsExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.project = Project.objects.create(slug="engineering", name="Engineering")
        ProjectCapability.objects.create(project=cls.project, domain="certification")
        ProjectCapability.objects.create(project=cls.project, domain="doors")
        cls.root = DoorsExportTarget.objects.create(
            project=cls.project, database_id=DATABASE, folder_path="/Engineering/Approved",
        )
        cls.actor = get_user_model().objects.create_user("doors-export-user")
        cls.grant = ProjectRoleAssignment.objects.create(
            project=cls.project, user=cls.actor, domain="compliance", role="viewer",
        )
        cls.permission = Permission.objects.get(content_type__app_label="compliance", codename="export_to_doors")
        cls.actor.user_permissions.add(cls.permission)
        cover = CoverPage.objects.create(project=cls.project, number="CP-01")
        cls.document = ComplianceDocument.objects.create(
            project=cls.project, cover_page=cover, document_name="System assessment", document_no="000125",
            notes="Assessment notes", requirements=["Clause, with punctuation"],
        )

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(PRIVATE_MEDIA_ROOT=Path(directory)))
        self.enterContext(patch("compliance.doors_export_views.doors_worker_status", return_value={"available": True}))
        self.enterContext(patch("compliance.doors_export_views.worker_unavailable_response", return_value=None))
        self.target = TargetSnapshot(False, database_id=DATABASE, parent_id="test-doors-folder", module_path=PATH)
        self.read = self.enterContext(patch("compliance.doors_export_executor.adapter.read_target", side_effect=self.read_target))
        self.apply = self.enterContext(patch("compliance.doors_export_executor.adapter.apply_target", side_effect=self.apply_target))
        self.client = APIClient()
        self.client.force_authenticate(self.actor)

    def url(self, action, project=None):
        return reverse(f"compliance-doors-export-{action}", kwargs={"project_slug": (project or self.project).slug})

    def submit(self, action, body, *, project=None):
        return self.client.post(self.url(action, project), body, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()))

    def run_job(self, response, kind):
        self.assertEqual(response.status_code, 201, response.data)
        job = claim_specific_job("doors-worker:test-export", response.data["id"], kind)
        self.assertIsNotNone(job)
        execute_claimed_job(job, resolve_worker_executor)
        job.refresh_from_db()
        return job

    def preview(self, **payload):
        job = self.run_job(self.submit("preview", {"module_path": PATH, **payload}), PREVIEW_KIND)
        self.assertEqual(job.status, JobStatus.SUCCEEDED, (job.error_code, job.message))
        download = self.client.get(reverse("job_download", kwargs={"job_id": job.pk}))
        self.assertEqual(download.status_code, 200)
        return job, json.loads(b"".join(download.streaming_content))

    def read_target(self, path, fields, *, row_limit, allowed_database_ids):
        self.assertEqual(path, PATH)
        self.assertEqual(allowed_database_ids, (DATABASE,))
        return self.target

    def apply_target(self, path, fields, expected, *, creates, updates, deletes, row_limit):
        self.assertEqual(expected, self.target)
        rows = {row.absolute_number: row for row in self.target.rows}
        created = []
        for values in creates:
            number = max(rows, default=0) + 1
            rows[number] = TargetRow(number, values, True)
            created.append(number)
        for update in updates:
            prior = rows[update.absolute_number]
            rows[prior.absolute_number] = replace(prior, values={**prior.values, **update.values})
        for number in deletes:
            rows.pop(number)
        self.target = replace(self.target, exists=True, module_id=MODULE_ID, attributes=SCHEMA,
                              rows=tuple(rows.values()))
        return ApplyResult(MODULE_ID, tuple(created), tuple(update.absolute_number for update in updates), tuple(deletes))

    def existing(self, *rows, schema=None):
        self.target = replace(self.target, exists=True, module_id=MODULE_ID, rows=rows,
                              attributes=SCHEMA if schema is None else schema)

    def target_row(self, number, document_no="000125", title="System assessment", **values):
        row = dict.fromkeys(SCHEMA, "")
        row.update(document_name=title, document_no=document_no, **values)
        return TargetRow(number, row, True)

    def test_preview_rejects_mixed_project_matches_before_enqueuing(self):
        other = Project.objects.create(slug="other", name="Other")
        foreign = ComplianceDocument.objects.create(
            project=other, cover_page=CoverPage.objects.create(project=other), document_name="Other",
        )
        response = self.submit("preview", {"module_path": PATH, "matches": [
            {"document_id": str(self.document.pk), "object_number": 10},
            {"document_id": str(foreign.pk), "object_number": 20},
        ]})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Job.objects.exists())

    def test_disabled_doors_blocks_export_even_with_permission_and_target(self):
        self.project.module_links.filter(domain="doors").delete()
        self.assertFalse(self.client.get(self.url("availability")).data["allowed"])
        self.assertEqual(self.submit("preview", {"module_path": PATH}).status_code, 403)
        self.assertEqual(self.submit("apply", {"preview_job_id": str(uuid4())}).status_code, 403)
        self.assertFalse(Job.objects.exists())

    def test_availability_requires_a_target_covering_the_locked_default(self):
        config = ProjectConfiguration.objects.create(
            project=self.project, doors_module_path="/Other/Register", doors_module_path_editable=False,
        )
        url = self.url("availability")
        response = self.client.get(url)
        self.assertFalse(response.data["available"])
        self.assertEqual(response.data["unavailable_reason"], "target")
        config.doors_module_path = PATH
        config.save()
        with patch("compliance.doors_export_views.doors_worker_status", return_value={"available": False}):
            self.assertEqual(self.client.get(url).data["unavailable_reason"], "worker")
        self.assertTrue(self.client.get(url).data["available"])

    def test_locked_path_rechecked_for_preview_approval_and_worker(self):
        preview, _ = self.preview()
        queued = self.submit("preview", {"module_path": PATH})
        config = ProjectConfiguration.objects.create(
            project=self.project, doors_module_path=PATH + "2", doors_module_path_editable=False,
        )
        self.assertFalse(self.client.get(self.url("availability")).data["module_path_editable"])
        self.assertEqual(self.submit("preview", {"module_path": PATH}).status_code, 403)
        self.assertEqual(self.submit("apply", {"preview_job_id": str(preview.pk)}).status_code, 403)
        self.assertEqual(self.run_job(queued, PREVIEW_KIND).error_code, "COMPDOC_DOORS_TARGET_SCOPE")
        self.assertEqual(self.submit("preview", {"module_path": config.doors_module_path}).status_code, 201)
        config.doors_module_path_editable = True
        config.save()
        self.assertEqual(self.submit("preview", {"module_path": PATH}).status_code, 201)

    def test_create_confirm_replay_and_preview_zero_changes(self):
        self.document.moc = "M"
        self.document.moc_values = ["4", "6"]
        self.document.responsible = "A" * 512 + "\n" + "B" * 511
        self.document.save(update_fields=["moc", "moc_values", "responsible"])
        preview, data = self.preview()
        self.assertTrue(data["create_module"])
        self.assertEqual(data["counts"]["create"], 1)
        self.assertNotIn("Object Heading", [field["name"] for field in data["attributes_to_create"]])
        self.assertFalse(DoorsExportBinding.objects.exists())
        self.apply.assert_not_called()

        params = {"preview_job_id": str(preview.pk)}
        self.assertIsNone(self.client.get(self.url("apply"), params).data["job"])
        applied = self.submit("apply", params)
        self.assertEqual(self.client.get(self.url("apply"), params).data["job"]["id"], applied.data["id"])
        self.assertEqual(self.client.get(self.url("apply"), {"preview_job_id": str(uuid4())}).status_code, 404)
        replay = self.submit("apply", {"preview_job_id": str(preview.pk)})
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["id"], applied.data["id"])
        job = self.run_job(applied, APPLY_KIND)
        self.assertEqual(job.status, JobStatus.SUCCEEDED, (job.error_code, job.message))
        self.assertTrue(job.reconcile_on_lease_loss)
        self.assertEqual(job.source_job_id, preview.pk)
        self.assertEqual(DoorsExportBinding.objects.get().document_id, self.document.pk)
        self.assertEqual(self.target.rows[0].values["document_no"], "000125")
        self.assertEqual(self.target.rows[0].values["moc"], "4, 6")
        self.assertEqual(self.target.rows[0].values["responsible"], self.document.responsible)
        _, second = self.preview()
        self.assertEqual(second["counts"]["unchanged"], 1)
        self.assertFalse(second["can_apply"])

    def test_responsible_uses_text_and_preserves_existing_string_targets(self):
        self.assertEqual(SCHEMA["responsible"], "text")
        self.document.responsible = "Team A\nTeam B"
        self.document.save(update_fields=["responsible"])
        self.existing(self.target_row(1), schema={**SCHEMA, "responsible": "string"})
        preview, data = self.preview()
        self.assertTrue(data["can_apply"], data)
        job = self.run_job(self.submit("apply", {"preview_job_id": str(preview.pk)}), APPLY_KIND)
        self.assertEqual(job.status, JobStatus.SUCCEEDED, job.error_code)
        self.assertEqual(self.target.rows[0].values["responsible"], "Team A;Team B")

    def test_legacy_string_target_blocks_oversize_responsible_before_write(self):
        self.document.responsible = "A" * 1024
        self.document.save(update_fields=["responsible"])
        self.existing(self.target_row(1), schema={**SCHEMA, "responsible": "string"})
        _, data = self.preview()
        self.assertFalse(data["can_apply"])
        self.assertEqual(data["counts"]["conflict"], 1)
        self.apply.assert_not_called()

    def test_company_separates_unbound_objects_and_existing_bindings_survive_company_changes(self):
        self.document.company = "North"
        self.document.save(update_fields=["company"])
        other = ComplianceDocument.objects.create(
            project=self.project, cover_page=self.document.cover_page, document_name=self.document.document_name,
            document_no=self.document.document_no, company="South",
        )
        self.existing(self.target_row(10, company="south"), self.target_row(20, company=" NORTH "), self.target_row(30))
        preview, data = self.preview()
        self.assertEqual(data["counts"]["update"], 2)
        self.assertEqual(data["counts"]["protected"], 1)
        self.assertEqual({row["object_number"]: row["document"] for row in data["rows"]}, {
            10: "000125 · South", 20: "000125 · North", 30: "000125",
        })
        applied = self.run_job(self.submit("apply", {"preview_job_id": str(preview.pk)}), APPLY_KIND)
        self.assertEqual(applied.status, JobStatus.SUCCEEDED, applied.message)
        self.assertEqual(dict(DoorsExportBinding.objects.values_list("document_id", "object_number")), {
            self.document.pk: 20, other.pk: 10,
        })

        self.document.company = "East"
        self.document.save(update_fields=["company"])
        preview, data = self.preview()
        update = next(row for row in data["rows"] if row["action"] == "update")
        self.assertEqual(update["object_number"], 20)
        self.assertEqual(update["changes"], [{"field": "Company", "before": "North", "after": "East"}])
        applied = self.run_job(self.submit("apply", {"preview_job_id": str(preview.pk)}), APPLY_KIND)
        self.assertEqual(applied.status, JobStatus.SUCCEEDED, applied.message)
        _, repeated = self.preview()
        self.assertEqual(repeated["counts"]["unchanged"], 2)
        self.assertFalse(repeated["can_apply"])

    def test_unbound_matches_use_panel_names_without_ata_chapters(self):
        panel = Panel.objects.create(project=self.project, name="Systems")
        other = ComplianceDocument.objects.create(
            project=self.project, cover_page=self.document.cover_page, document_name=self.document.document_name,
            document_no=self.document.document_no, panel=panel,
        )
        self.existing(self.target_row(10, panel_assignments=" SYSTEMS: 27-00"),
                      self.target_row(20), self.target_row(30, panel_assignments="Other"))
        preview, data = self.preview()
        self.assertEqual(data["counts"]["update"], 2)
        self.assertEqual(data["counts"]["protected"], 1)
        applied = self.run_job(self.submit("apply", {"preview_job_id": str(preview.pk)}), APPLY_KIND)
        self.assertEqual(applied.status, JobStatus.SUCCEEDED, applied.message)
        self.assertEqual(dict(DoorsExportBinding.objects.values_list("document_id", "object_number")), {
            self.document.pk: 20, other.pk: 10,
        })

    def test_missing_company_attribute_does_not_adopt_an_unbound_object_from_another_company(self):
        self.document.company = "North"
        self.document.save(update_fields=["company"])
        self.existing(self.target_row(10), schema={key: kind for key, kind in SCHEMA.items() if key != "company"})
        preview, data = self.preview()
        self.assertEqual(data["attributes_to_create"], [{"name": "Company", "type": "string"}])
        self.assertEqual(data["counts"]["create"], 1)
        self.assertEqual(data["counts"]["protected"], 1)
        self.apply.assert_not_called()
        job = self.run_job(self.submit("apply", {"preview_job_id": str(preview.pk)}), APPLY_KIND)
        self.assertEqual(job.status, JobStatus.SUCCEEDED, job.message)
        self.assertEqual(self.target.rows[0].values["company"], "")
        self.assertEqual(self.target.rows[1].values["company"], "North")
        self.assertEqual(DoorsExportBinding.objects.get().object_number, 11)

    def test_ambiguous_match_requires_selection_and_only_approved_object_is_bound(self):
        self.existing(self.target_row(10), self.target_row(20), self.target_row(30, "manual", "Local object"),
                      schema={"document_no": "string", "document_name": "text"})
        preview, data = self.preview()
        self.assertFalse(data["can_apply"])
        self.assertEqual([row["object_number"] for row in data["rows"][0]["candidates"]], [10, 20])
        self.assertEqual(self.submit("apply", {"preview_job_id": str(preview.pk)}).status_code, 409)

        selected, data = self.preview(matches=[{"document_id": str(self.document.pk), "object_number": 20}])
        self.assertEqual(data["counts"]["update"], 1)
        self.assertEqual(data["counts"]["protected"], 2)
        self.assertIn({"name": "Target Date", "type": "date"}, data["attributes_to_create"])
        applied = self.run_job(self.submit("apply", {"preview_job_id": str(selected.pk)}), APPLY_KIND)
        self.assertEqual(applied.status, JobStatus.SUCCEEDED, applied.message)
        self.assertEqual(DoorsExportBinding.objects.get().object_number, 20)
        self.assertEqual([row.absolute_number for row in self.target.rows], [10, 20, 30])

    def test_existing_module_uses_saved_attribute_mapping_and_fences_changes_to_it(self):
        saved = DoorsImportMapping.objects.create(
            project=self.project, module_path=PATH, mapping={"Imported date": "target_date", "Publisher": "company"},
            successful_at=timezone.now(),
        )
        self.existing(self.target_row(10))
        preview, data = self.preview()
        fields = self.read.call_args.args[1]
        self.assertEqual(next(field.name for field in fields if field.key == "target_date"), "Imported date")
        self.assertEqual(next(field.name for field in fields if field.key == "company"), "Publisher")
        self.assertEqual(data["counts"]["update"], 1)
        approval = self.submit("apply", {"preview_job_id": str(preview.pk)})
        saved.mapping = {"Other date": "target_date", "Publisher": "company"}
        saved.save(update_fields=["mapping"])
        job = self.run_job(approval, APPLY_KIND)
        self.assertEqual(job.error_code, "COMPDOC_DOORS_PREVIEW_STALE")
        self.apply.assert_not_called()

    def test_only_bound_and_purged_records_are_proposed_for_removal(self):
        purged_id, unknown_id = uuid4(), uuid4()
        for number, document_id in ((10, purged_id), (20, unknown_id)):
            DoorsExportBinding.objects.create(project=self.project, module_id=MODULE_ID,
                                              document_id=document_id, object_number=number)
        DocumentPurgeAudit.objects.create(project=self.project, document_id=purged_id,
                                          document_version=1, purged_by_username="tester", reason="Test evidence")
        self.existing(self.target_row(10, "D-10"), self.target_row(20, "D-20"), self.target_row(30, "D-30"))
        _, data = self.preview()
        self.assertEqual([row["object_number"] for row in data["rows"] if row["action"] == "remove"], [10])
        self.assertEqual([row["object_number"] for row in data["rows"] if row["action"] == "protected"], [20, 30])

    def test_stale_source_and_revoked_permission_never_write(self):
        first, _ = self.preview()
        application = self.submit("apply", {"preview_job_id": str(first.pk)})
        ComplianceDocument.objects.filter(pk=self.document.pk).update(notes="Edited after approval")
        job = self.run_job(application, APPLY_KIND)
        self.assertEqual(job.error_code, "COMPDOC_DOORS_PREVIEW_STALE")

        second, _ = self.preview()
        application = self.submit("apply", {"preview_job_id": str(second.pk)})
        self.actor.user_permissions.remove(self.permission)
        job = self.run_job(application, APPLY_KIND)
        self.assertEqual(job.error_code, "COMPDOC_DOORS_PERMISSION")
        self.apply.assert_not_called()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.actor.pk))
        self.assertEqual(self.client.get(reverse("job_download", kwargs={"job_id": second.pk})).status_code, 404)

    def test_target_changes_and_tampered_preview_never_write(self):
        first, _ = self.preview()
        approved = self.submit("apply", {"preview_job_id": str(first.pk)})
        self.existing(self.target_row(10))
        job = self.run_job(approved, APPLY_KIND)
        self.assertEqual(job.error_code, "COMPDOC_DOORS_PREVIEW_STALE")

        second, _ = self.preview()
        with second.output_file.open("ab") as artifact:
            artifact.write(b" ")
        self.assertEqual(self.submit("apply", {"preview_job_id": str(second.pk)}).status_code, 409)
        self.apply.assert_not_called()

    def test_uncertain_write_requires_reconciliation_before_retrying(self):
        preview, _ = self.preview()
        self.apply.side_effect = DoorsOperationError("non-public vendor details", code="EXPORT_SAVE_FAILED")
        job = self.run_job(self.submit("apply", {"preview_job_id": str(preview.pk)}), APPLY_KIND)
        self.assertEqual(job.status, JobStatus.RECONCILIATION_REQUIRED)
        self.assertFalse(job.retryable)
        self.assertNotIn("non-public", job.message)
        self.assertFalse(DoorsExportBinding.objects.exists())
        replay = self.submit("apply", {"preview_job_id": str(preview.pk)})
        self.assertEqual(replay.data["id"], str(job.pk))
        self.apply.assert_called_once()

    def test_rejected_dxl_check_ends_preview_and_apply_without_dispatch_or_polling(self):
        preview, _ = self.preview()
        for action, kind, body, operation in (
            ("preview", PREVIEW_KIND, {"module_path": PATH}, read_target),
            ("apply", APPLY_KIND, {"preview_job_id": str(preview.pk)}, apply_target),
        ):
            client = DoorsClient(DoorsClientConfig())
            application = client.transport.application = Mock()

            def reject(script):
                marker = re.search(r'oleSetResult\("(AW_DOORS_CHECK_FAILED\|[a-f0-9]+)"\)', script)
                if marker:
                    application.Result = marker.group(1)

            application.runStr.side_effect = reject
            with (
                self.subTest(action=action),
                patch(f"compliance.doors_export_executor.adapter.{operation.__name__}", operation),
                patch("integrations.doors.compliance_export.execute_with_client", lambda run: run(client)),
                patch.object(client.transport, "wait_for_result", return_value="") as wait,
            ):
                job = self.run_job(self.submit(action, body), kind)
                detail = self.client.get(f"/api/jobs/{job.pk}/").data
                self.assertEqual(detail["status"], JobStatus.FAILED)
                self.assertEqual(detail["error_code"], "DOORS_DXL_FAILED")
                self.assertIn("syntax", detail["message"])
                self.assertNotIn(PATH, detail["message"])
                self.assertFalse(detail["download_url"])
                self.assertFalse(job.retryable)
                self.assertFalse(DoorsExportBinding.objects.exists())
                wait.assert_not_called()
                application.runStr.assert_called_once()
                self.assertIn("checkDXL(", application.runStr.call_args.args[0])

    def test_dxl_timeout_reports_the_read_failure_but_never_retries_an_unconfirmed_write(self):
        preview, _ = self.preview()
        error = DoorsDxlError("private vendor text", reason="result_timeout")
        self.read.side_effect = error
        job = self.run_job(self.submit("preview", {"module_path": PATH}), PREVIEW_KIND)
        self.assertEqual(job.status, JobStatus.FAILED)
        self.assertEqual(job.error_code, "DOORS_DXL_FAILED")
        self.assertEqual(job.message, error.public_message)
        self.read.side_effect = self.read_target
        self.apply.side_effect = error
        job = self.run_job(self.submit("apply", {"preview_job_id": str(preview.pk)}), APPLY_KIND)
        self.assertEqual(job.status, JobStatus.RECONCILIATION_REQUIRED)
        self.assertNotIn("private", job.message)
        self.assertFalse(job.retryable)
        self.apply.assert_called_once()

    def test_scope_dashboard_and_incompatible_schema_are_blocked(self):
        self.assertEqual(self.submit("preview", {"module_path": "/Engineering/ApprovedOther/Module"}).status_code, 403)
        other = Project.objects.create(slug="another", name="Another")
        ProjectCapability.objects.create(project=other, domain="certification")
        ProjectCapability.objects.create(project=other, domain="doors")
        self.assertEqual(self.submit("preview", {"module_path": PATH}, project=other).status_code, 403)
        DoorsExportTarget.objects.create(project=other, database_id=DATABASE, folder_path="/Engineering")
        self.assertEqual(approved_databases(self.project, PATH), ())
        DoorsExportTarget.objects.filter(project=other).update(database_id="other-database")

        self.existing(schema={"target_date": "string"})
        _, data = self.preview()
        self.assertFalse(data["can_apply"])
        self.assertEqual(data["counts"]["conflict"], 1)
        self.actor.groups.add(Group.objects.get_or_create(name=DASHBOARD_USER_GROUP)[0])
        self.assertFalse(self.client.get(self.url("availability")).data["allowed"])
        self.assertEqual(self.submit("preview", {"module_path": PATH}).status_code, 403)
        self.apply.assert_not_called()

    def test_session_requires_csrf_and_preview_is_owner_bound(self):
        session = APIClient(enforce_csrf_checks=True)
        session.force_login(self.actor)
        key = str(uuid4())
        path = self.url("preview")
        denied = session.post(path, {"module_path": PATH}, format="json", HTTP_IDEMPOTENCY_KEY=key)
        self.assertEqual(denied.status_code, 403)
        bootstrap = session.get("/api/session/")
        self.assertEqual(bootstrap.status_code, 200)
        submitted = session.post(path, {"module_path": PATH}, format="json", HTTP_IDEMPOTENCY_KEY=key,
                                 HTTP_X_CSRFTOKEN=session.cookies["csrftoken"].value)
        preview = self.run_job(submitted, PREVIEW_KIND)
        self.assertEqual(preview.status, JobStatus.SUCCEEDED, preview.message)

        other = get_user_model().objects.create_user("second-doors-export-user")
        other.user_permissions.add(self.permission)
        ProjectRoleAssignment.objects.create(project=self.project, user=other, domain="compliance", role="viewer")
        self.client.force_authenticate(other)
        self.assertEqual(self.submit("apply", {"preview_job_id": str(preview.pk)}).status_code, 404)
        self.assertEqual(self.client.get(reverse("job_download", kwargs={"job_id": preview.pk})).status_code, 404)
        self.apply.assert_not_called()
