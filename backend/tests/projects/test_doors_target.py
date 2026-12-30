"""Exercise the admin flow with the durable job and a simulated DOORS desktop."""

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from awcenter.job_executors import resolve_worker_executor
from jobs.models import Job, JobStatus
from jobs.worker import claim_specific_job, execute_claimed_job
from orgs.models import DoorsExportTarget, Project


ROOT = "/api/projects/management/"
VERIFY = ROOT + "doors/verify/"
ITEM = ROOT + "items/example/"
MODULE = "/Engineering/Approved/Register"
FOLDER = "/Engineering/Approved"
DATABASE = "verification-db"


class DoorsTargetTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(PRIVATE_MEDIA_ROOT=Path(directory), DOORS_DATABASE="worker.example"))
        self.available = self.enterContext(patch("integrations.doors.api_views.doors_worker_status",
                                                 return_value={"available": True}))
        self.admin = get_user_model().objects.create_superuser("project-admin")
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.data = {"slug": "example", "name": "Example", "capabilities": ["certification", "doors"],
                     "doors_module_path": MODULE, "doors_module_path_editable": False}

    def enqueue(self, version=None, path=MODULE, key=None):
        return self.client.post(VERIFY, {"slug": "example", "version": version, "module_path": path},
                                format="json", HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def verify(self, version=None, path=MODULE):
        key = str(uuid4())
        response = self.enqueue(version, path, key)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.enqueue(version, path, key).data["id"], response.data["id"])
        job = claim_specific_job("doors-worker:verification", response.data["id"], "doors.run_dxl")
        with patch("integrations.doors.worker_tasks.execute_with_client") as execute:
            desktop = execute.return_value
            desktop.verify_export_target.return_value = DATABASE
            execute.side_effect = lambda operation: operation(desktop)
            execute_claimed_job(job, resolve_worker_executor)
            desktop.verify_export_target.assert_called_once_with(path)
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.SUCCEEDED, job.error_code)
        return {"job_id": str(job.pk), "confirmed": True}

    def test_only_confirmed_verified_identity_can_grant_export_access(self):
        approval = self.verify()
        self.assertFalse(Project.objects.exists())
        self.assertFalse(DoorsExportTarget.objects.exists())
        for invalid in (dict(approval, confirmed=False), dict(approval, database_id="other"), {}, None):
            rejected = self.client.post(ROOT, dict(self.data, doors_export_approval=invalid), format="json")
            self.assertEqual(rejected.status_code, 400, rejected.data)
        payload = dict(self.data, doors_export_approval=approval)
        for substitution in ({"slug": "other"}, {"doors_module_path": MODULE + "2"}):
            self.assertEqual(self.client.post(ROOT, {**payload, **substitution}, format="json").status_code, 400)
        self.client.force_authenticate(get_user_model().objects.create_superuser("other-admin"))
        self.assertEqual(self.client.post(ROOT, payload, format="json").status_code, 400)
        self.client.force_authenticate(self.admin)
        self.assertFalse(Project.objects.exists())
        result = self.client.post(ROOT, payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        project = Project.objects.get()
        target = project.doors_export_targets.get()
        self.assertEqual((target.folder_path, target.database_id), (FOLDER, DATABASE))
        self.assertIn("doors_export_target", project.changes.get().fields)
        self.assertNotIn(DATABASE, str(self.client.get("/api/projects/").data))
        self.assertNotIn(DATABASE, str(self.client.get("/api/projects/export/").json()))
        self.assertFalse(self.client.get(ITEM).data["doors_module_path_editable"])
        self.assertEqual(self.client.patch(ITEM, {"version": 1, "doors_export_approval": approval},
                                           format="json").status_code, 400)

    def test_existing_default_revalidation_replacement_and_manual_target_preservation(self):
        self.assertEqual(self.client.post(ROOT, self.data, format="json").status_code, 201)
        project = Project.objects.get()
        self.assertFalse(project.doors_export_targets.exists())
        manual = DoorsExportTarget.objects.create(project=project, database_id=DATABASE, folder_path="/Manual")
        for version, path in ((1, MODULE), (2, "/New/Register")):
            approval = self.verify(version, path)
            result = self.client.patch(ITEM, {"version": version, "doors_module_path": path,
                                              "doors_export_approval": approval}, format="json")
            self.assertEqual(result.status_code, 200, result.data)
            self.assertCountEqual(project.doors_export_targets.values_list("folder_path", flat=True),
                                  [manual.folder_path, path.rsplit("/", 1)[0]])
        response = self.client.patch(ITEM, {"version": 3, "doors_module_path": ""}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(project.doors_export_targets.get(), manual)

    def test_reject_stale_corrupt_or_conflicting_approval_atomically(self):
        approval = self.verify()
        payload = dict(self.data, doors_export_approval=approval)
        other = Project.objects.create(name="Other", slug="other")
        DoorsExportTarget.objects.create(project=other, database_id=DATABASE, folder_path="/Engineering")
        self.assertEqual(self.client.post(ROOT, payload, format="json").status_code, 400)
        self.assertFalse(Project.objects.filter(slug="example").exists())
        DoorsExportTarget.objects.filter(project=other).update(database_id="different")
        Job.objects.update(completed_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.client.post(ROOT, payload, format="json").status_code, 400)
        Job.objects.update(completed_at=timezone.now(), output_sha256="0" * 64)
        self.assertEqual(self.client.post(ROOT, payload, format="json").status_code, 400)
        self.assertFalse(Project.objects.filter(slug="example").exists())

    def test_demoted_admin_cannot_read_or_approve_the_result(self):
        approval = self.verify()
        url = reverse("job_download", kwargs={"job_id": approval["job_id"]})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn(DATABASE.encode(), b"".join(response.streaming_content))
        self.admin.is_superuser = False
        self.admin.save(update_fields=["is_superuser"])
        self.assertEqual(self.client.get(url).status_code, 404)
        result = self.client.post(ROOT, dict(self.data, doors_export_approval=approval), format="json")
        self.assertEqual(result.status_code, 403)
        self.assertFalse(DoorsExportTarget.objects.exists())

    def test_verification_requires_csrf_for_session_authentication(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.admin)
        self.assertEqual(self.enqueue().status_code, 403)
        self.assertFalse(Job.objects.exists())

    def test_verification_requires_active_superuser_worker_and_valid_path(self):
        self.client.force_authenticate(get_user_model().objects.create_user("staff", is_staff=True))
        self.assertEqual(self.enqueue().status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.enqueue(path="/Relative/../Test").status_code, 400)
        self.available.return_value = {"available": False}
        self.assertEqual(self.enqueue().status_code, 503)
        self.assertFalse(Job.objects.exists())
