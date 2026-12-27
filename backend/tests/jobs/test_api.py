import hashlib
from unittest.mock import patch

from django.core.files.base import ContentFile

from jobs.models import Job, JobStatus, WorkerHeartbeat
from jobs.services import create_job, set_job_state
from tests.jobs.base import JobTestCase


class JobApiTests(JobTestCase):
    """Verify ownership, idempotency, cancellation, and downloads."""

    def test_invalid_filters_and_submission_keys_explain_their_allowed_values(self):
        invalid = self.client.get("/api/jobs/", {"status": "invalid-state"})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("queued", invalid.data["detail"])
        self.assertIn("failed", invalid.data["detail"])
        self.assertNotIn("invalid-state", str(invalid.data))

        rejected = self.client.post(
            "/api/tools/media/jobs/",
            {"file": self.image_upload(), "output_extension": "png"},
            format="multipart", HTTP_IDEMPOTENCY_KEY="bad key!",
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("hyphens", rejected.data["detail"])
        self.assertNotIn("bad key!", str(rejected.data))
        self.assertFalse(Job.objects.exists())

    def test_cancel_explains_why_an_unconfirmed_job_is_not_running(self):
        job = Job.objects.create(owner=self.user, status=JobStatus.AWAITING_CONFIRMATION)
        response = self.client.post(f"/api/jobs/{job.id}/cancel/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirmation", response.data["detail"])
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.AWAITING_CONFIRMATION)

    def test_media_job_is_durable_and_idempotent(self):
        """Repeated safe keys return the same persisted job."""

        headers = {"HTTP_IDEMPOTENCY_KEY": "media-request-123"}
        payload = {"file": self.image_upload(), "output_extension": "png"}
        first = self.client.post("/api/tools/media/jobs/", payload, format="multipart", **headers)
        replay = self.client.post(
            "/api/tools/media/jobs/",
            {"file": self.image_upload(), "output_extension": "png"},
            format="multipart",
            **headers,
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(first.data["id"], replay.data["id"])
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(replay["Idempotency-Replayed"], "true")

    def test_job_list_never_exposes_another_users_job(self):
        """Job Center results are owner-scoped by default."""

        create_job(self.other_user, "media.convert", "Private", {}, self.image_upload())

        response = self.client.get("/api/jobs/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_status_ordering_and_filters_apply_before_pagination(self):
        from django.utils import timezone
        completed = Job.objects.create(owner=self.user, kind="excel.cover_pages", status="succeeded",
                                       request_id="test-reference", completed_at=timezone.now())
        Job.objects.bulk_create([Job(owner=self.user, kind="excel.cover_pages") for _ in range(21)])
        Job.objects.create(owner=self.other_user, kind="excel.cover_pages", status="succeeded",
                           request_id="test-reference", completed_at=timezone.now())
        day = timezone.localdate().isoformat()
        params = dict(status="succeeded", kind="excel.cover_pages", ordering="-completed_at",
                      date_from=day, date_to=day, reference="test-reference", page_size=4)
        result = self.client.get("/api/jobs/", params)
        self.assertEqual([item["id"] for item in result.data["results"]], [str(completed.pk)])
        self.assertEqual(self.client.get("/api/jobs/", {"reference": completed.pk}).data["count"], 1)

    def test_queue_activity_omits_other_owners_identifiers(self):
        Job.objects.create(owner=self.other_user, kind="media.convert", title="Private", request_id="secret-ref")
        self.assertNotIn("queues", self.client.get("/api/jobs/system/").data)
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        result = self.client.get("/api/jobs/system/").data
        self.assertTrue(result["queues"]["local"]["oldest_queued_at"])
        self.assertNotIn("Private", str(result))
        self.assertNotIn("secret-ref", str(result))

    def test_idempotency_key_rejects_different_input(self):
        """One idempotency key cannot silently alias a different operation."""

        headers = {"HTTP_IDEMPOTENCY_KEY": "media-request-456"}
        self.client.post(
            "/api/tools/media/jobs/",
            {"file": self.image_upload(), "output_extension": "png"},
            format="multipart",
            **headers,
        )

        response = self.client.post(
            "/api/tools/media/jobs/",
            {"file": self.image_upload("other.jpg"), "output_extension": "webp"},
            format="multipart",
            **headers,
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "IDEMPOTENCY_CONFLICT")

    def test_queued_job_can_be_cancelled_without_generic_retry_api(self):
        """Feature endpoints own creation; Job API cannot duplicate an operation."""

        job, _ = create_job(self.user, "media.convert", "Convert", {}, self.image_upload())
        cancelled = self.client.post(f"/api/jobs/{job.id}/cancel/")
        retried = self.client.post(f"/api/jobs/{job.id}/retry/")

        self.assertEqual(cancelled.data["status"], JobStatus.CANCELLED)
        self.assertEqual(retried.status_code, 404)
        self.assertEqual(Job.objects.count(), 1)

    def test_job_serializer_does_not_advertise_retry_or_handoff_controls(self):
        """The status surface cannot expose removed generic mutation controls."""

        job, _ = create_job(self.user, "media.convert", "Convert", {}, self.image_upload())
        self.client.post(f"/api/jobs/{job.id}/cancel/")

        detail = self.client.get(f"/api/jobs/{job.id}/")

        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("can_retry", detail.data)
        self.assertNotIn("retryable", detail.data)
        self.assertNotIn("handoffs", detail.data)

    def test_output_download_requires_ownership(self):
        """A completed artifact cannot be downloaded by another user."""

        job, _ = create_job(self.user, "media.convert", "Convert", {}, self.image_upload())
        payload = b"result"
        job.output_file.save("converted.png", ContentFile(payload), save=False)
        job.output_name = "converted.png"
        job.output_sha256 = hashlib.sha256(payload).hexdigest()
        set_job_state(job, JobStatus.SUCCEEDED, 100, "Done")
        self.client.force_authenticate(self.other_user)

        response = self.client.get(f"/api/jobs/{job.id}/download/")

        self.assertEqual(response.status_code, 404)

    def test_output_download_rejects_tampered_artifact(self):
        """Stored content must still match the worker-published digest."""

        job, _ = create_job(self.user, "media.convert", "Convert", {}, self.image_upload())
        job.output_file.save("converted.png", ContentFile(b"tampered"), save=False)
        job.output_name = "converted.png"
        job.output_sha256 = hashlib.sha256(b"expected").hexdigest()
        set_job_state(job, JobStatus.SUCCEEDED, 100, "Done")

        response = self.client.get(f"/api/jobs/{job.id}/download/")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "JOB_OUTPUT_INTEGRITY_FAILED")

    def test_download_distinguishes_storage_errors_from_tampering(self):
        job, _ = create_job(self.user, "media.convert", "Convert", {}, self.image_upload())
        url = f"/api/jobs/{job.id}/download/"
        waiting = self.client.get(url)
        self.assertEqual(waiting.status_code, 404)
        self.assertEqual(waiting.data["code"], "JOB_OUTPUT_NOT_READY")
        self.assertIn("queued", waiting.data["detail"].lower())
        self.assertIn("Job Center", waiting.data["recovery_hint"])

        job.output_file.name = "result.png"
        job.output_sha256 = hashlib.sha256(b"result").hexdigest()
        set_job_state(job, JobStatus.SUCCEEDED, 100, "Done")
        for error, code, word in (
            (FileNotFoundError, "JOB_OUTPUT_MISSING", "missing"),
            (PermissionError, "JOB_OUTPUT_READ_FAILED", "permission"),
            (OSError, "JOB_OUTPUT_READ_FAILED", "read"),
        ):
            with self.subTest(error=error), patch(
                "jobs.views.open_verified_private_file", side_effect=error("private-path")
            ):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.data["code"], code)
                self.assertIn(word, response.data["detail"].lower())
                self.assertNotIn("private-path", str(response.data))

    def test_input_digest_is_streamed_and_persisted(self):
        """Queued inputs retain a SHA-256 integrity fingerprint."""

        upload = self.image_upload()
        expected = hashlib.sha256(upload.read()).hexdigest()
        upload.seek(0)

        job, _ = create_job(self.user, "media.convert", "Convert", {}, upload)

        self.assertEqual(job.input_sha256, expected)
        self.assertNotIn(upload.name, job.input_file.name)

    def test_system_status_reports_durable_worker_heartbeat(self):
        """Job Center can distinguish safe queueing from worker availability."""

        WorkerHeartbeat.objects.create(worker_id="worker-1")

        response = self.client.get("/api/jobs/system/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["available"])
        self.assertEqual(response.data["active_workers"], 1)
