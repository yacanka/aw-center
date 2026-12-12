import hashlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections, transaction
from django.test import TransactionTestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from awcenter.job_executors import resolve_job_executor
from jobs.models import Job, JobStatus
from jobs.retention import cleanup_expired_jobs
from jobs.services import create_job
from jobs.storage import private_job_storage
from jobs.tests.base import JobTestCase
from jobs.worker import claim_next_job, execute_claimed_job
from pptxgallery.models import PendingPresentationDeletion, Presentation, Slide


def _presentation_upload(name="presentation.pptx"):
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        marker = ZipInfo("ppt/presentation.xml", date_time=(1980, 1, 1, 0, 0, 0))
        marker.compress_type = ZIP_DEFLATED
        archive.writestr(marker, "<p:presentation/>")
    return SimpleUploadedFile(
        name,
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )


def _png_bytes(color="blue"):
    output = BytesIO()
    Image.new("RGB", (64, 48), color).save(output, format="PNG")
    return output.getvalue()


class PresentationApiTests(JobTestCase):
    def test_upload_is_private_durable_and_idempotent(self):
        headers = {"HTTP_IDEMPOTENCY_KEY": "presentation-upload-1"}
        first = self.client.post(
            "/api/tools/presentations/presentations/upload/",
            {"title": "Architecture", "file": _presentation_upload()},
            format="multipart",
            **headers,
        )
        replay = self.client.post(
            "/api/tools/presentations/presentations/upload/",
            {"title": "Architecture", "file": _presentation_upload()},
            format="multipart",
            **headers,
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(first.data["id"], replay.data["id"])
        self.assertEqual(Presentation.objects.count(), 1)
        presentation = Presentation.objects.get()
        self.assertTrue(presentation.file.name.startswith(f"presentations/{self.user.id}/"))
        self.assertIsNone(presentation.file.storage.base_url)

    def test_list_is_paginated_and_owner_scoped(self):
        self._create_presentation(self.user, "Owned")
        other = self._create_presentation(self.other_user, "Other")

        response = self.client.get("/api/tools/presentations/presentations/")
        inaccessible = self.client.get(
            f"/api/tools/presentations/presentations/{other.id}/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["slide_count"], 0)
        self.assertNotIn("slides", response.data["results"][0])
        self.assertEqual(inaccessible.status_code, 404)

    def test_slide_download_verifies_owner_and_digest(self):
        presentation = self._create_presentation(self.user, "Owned")
        payload = _png_bytes()
        slide = Slide.objects.create(
            presentation=presentation,
            index=1,
            image=ContentFile(payload, name="slide.png"),
            image_sha256=hashlib.sha256(payload).hexdigest(),
        )

        response = self.client.get(f"/api/tools/presentations/slides/{slide.id}/image/")
        slide.image_sha256 = hashlib.sha256(b"different").hexdigest()
        slide.save(update_fields=["image_sha256"])
        tampered = self.client.get(f"/api/tools/presentations/slides/{slide.id}/image/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(tampered.status_code, 409)
        self.assertEqual(tampered.data["code"], "SLIDE_INTEGRITY_FAILED")

    def test_gallery_cover_uses_private_thumb_and_only_appears_when_ready(self):
        deck = self._create_presentation(self.user, "Gallery cover")
        payload = _png_bytes()
        for index in (2, 1):
            slide = Slide.objects.create(
                presentation=deck, index=index,
                thumb=ContentFile(payload, name="thumb.png"),
                thumb_sha256=hashlib.sha256(payload).hexdigest(),
            )
        url = "/api/tools/presentations/presentations/"
        self.assertIsNone(self.client.get(url).data["results"][0]["cover_url"])
        deck.status = "ready"
        deck.save(update_fields=["status"])
        summary = self.client.get(url).data["results"][0]
        self.assertEqual(summary["slide_count"], 2)
        self.assertEqual(summary["cover_url"], f"/api/tools/presentations/slides/{slide.pk}/thumb/")
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(summary["cover_url"]).status_code, 404)

    def _create_presentation(self, owner, title):
        upload = _presentation_upload()
        digest = hashlib.sha256(upload.read()).hexdigest()
        upload.seek(0)
        presentation = Presentation.objects.create(
            owner=owner,
            title=title,
            source_name=upload.name,
            source_sha256=digest,
        )
        presentation.file.save(upload.name, upload, save=True)
        return presentation


class PresentationJobTests(JobTestCase):
    @patch("pptxgallery.job_executor.render_pptx_to_images")
    def test_executor_publishes_fenced_private_slides(self, render):
        upload = _presentation_upload()
        digest = hashlib.sha256(upload.read()).hexdigest()
        upload.seek(0)
        presentation = Presentation.objects.create(
            owner=self.user,
            title="Durable",
            source_name=upload.name,
            source_sha256=digest,
        )
        presentation.file.save(upload.name, upload, save=True)
        upload.seek(0)
        job, _ = create_job(
            self.user,
            "presentations.convert",
            "Convert Durable",
            {"presentation_id": str(presentation.id), "title": presentation.title},
            upload,
        )
        presentation.conversion_job = job
        presentation.save(update_fields=["conversion_job"])

        def render_slide(_source, work_directory):
            image_path = work_directory / "slide-1.png"
            image_path.write_bytes(_png_bytes())
            return [image_path]

        render.side_effect = render_slide
        claimed = claim_next_job("presentation-worker")
        execute_claimed_job(claimed, resolve_job_executor)

        job.refresh_from_db()
        presentation.refresh_from_db()
        slide = presentation.slides.get()
        self.assertEqual(job.status, JobStatus.SUCCEEDED)
        self.assertEqual(job.result_summary["presentation_id"], str(presentation.id))
        self.assertEqual(presentation.status, "ready")
        self.assertTrue(slide.image.storage.exists(slide.image.name))
        self.assertEqual(len(slide.image_sha256), 64)


class PresentationEnqueueTests(TransactionTestCase):
    """A worker can claim as soon as enqueue commits, including before HTTP returns."""

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        override = override_settings(PRIVATE_MEDIA_ROOT=Path(directory.name))
        override.enable()
        self.addCleanup(override.disable)
        self.user = get_user_model().objects.create_user("presentation-enqueue-owner")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_upload_associates_presentation_before_job_becomes_claimable(self):
        with (
            patch("pptxgallery.views.create_job", side_effect=self.queue_and_run_on_commit),
            patch("pptxgallery.job_executor.render_pptx_to_images", side_effect=self.render_slide),
        ):
            response = self.upload("early-upload-worker")

        self.assertEqual(response.status_code, 201)
        self.assert_conversion_succeeded(response.data["id"])

    def test_reconvert_replaces_previous_job_before_new_job_becomes_claimable(self):
        original = self.upload("original-conversion")
        self.assertEqual(original.status_code, 201)
        Job.objects.filter(pk=original.data["id"]).update(status=JobStatus.FAILED)
        presentation = Presentation.objects.get()

        with (
            patch("pptxgallery.views.create_job", side_effect=self.queue_and_run_on_commit),
            patch("pptxgallery.job_executor.render_pptx_to_images", side_effect=self.render_slide),
        ):
            response = self.client.post(
                f"/api/tools/presentations/presentations/{presentation.pk}/reconvert/",
                HTTP_IDEMPOTENCY_KEY="early-reconversion-worker",
            )

        self.assertEqual(response.status_code, 201)
        self.assert_conversion_succeeded(response.data["id"])

    def test_locked_old_image_does_not_remove_new_committed_slides(self):
        with (
            patch("pptxgallery.views.create_job", side_effect=self.queue_and_run_on_commit),
            patch("pptxgallery.job_executor.render_pptx_to_images", side_effect=self.render_slide),
        ):
            self.assert_conversion_succeeded(self.upload("first-render").data["id"])
            old = Slide.objects.get()
            delete = private_job_storage.delete

            def locked(name):
                if name == old.image.name:
                    raise PermissionError("Locked")
                delete(name)

            with patch.object(private_job_storage, "delete", side_effect=locked):
                response = self.client.post(
                    f"/api/tools/presentations/presentations/{old.presentation_id}/reconvert/",
                    HTTP_IDEMPOTENCY_KEY="replace-locked",
                )
                cleanup_expired_jobs()
                self.assertTrue(private_job_storage.exists(old.image.name))
        cleanup_expired_jobs()
        self.assertFalse(private_job_storage.exists(old.image.name))
        self.assert_conversion_succeeded(response.data["id"])
        current = Slide.objects.get()
        self.assertFalse(private_job_storage.exists(old.thumb.name))
        for file, digest in ((current.image, current.image_sha256), (current.thumb, current.thumb_sha256)):
            with file.open("rb") as stream:
                self.assertEqual(hashlib.sha256(stream.read()).hexdigest(), digest)

    def test_first_replacement_preserves_another_slides_image_until_last_reference(self):
        with (
            patch("pptxgallery.views.create_job", side_effect=self.queue_and_run_on_commit),
            patch("pptxgallery.job_executor.render_pptx_to_images", side_effect=self.render_slide),
        ):
            self.assert_conversion_succeeded(self.upload("shared-thumb").data["id"])
        old = Slide.objects.get()
        other = Slide.objects.create(
            presentation=old.presentation, index=2, image=old.thumb.name, image_sha256=old.thumb_sha256,
        )
        endpoint = f"/api/tools/presentations/slides/{other.id}/image/"
        with closing(self.client.get(endpoint)) as before:
            self.assertEqual(before.status_code, 200)
        response = self.client.patch(
            f"/api/tools/presentations/slides/{old.id}/",
            {"image": SimpleUploadedFile("slide.png", _png_bytes("red"), content_type="image/png")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        with closing(self.client.get(endpoint)) as after:
            self.assertEqual(after.status_code, 200)
        self.assertFalse(private_job_storage.exists(old.image.name))
        other.delete()
        self.assertFalse(private_job_storage.exists(old.thumb.name))
        self.assertFalse(PendingPresentationDeletion.objects.exists())

    def test_cleanup_recovers_after_commit_without_callback(self):
        self.assertEqual(self.upload("lost-callback").status_code, 201)
        presentation = Presentation.objects.get()
        name = presentation.file.name
        with patch("pptxgallery.cleanup.transaction.on_commit"):
            presentation.delete()
        self.assertTrue(private_job_storage.exists(name))
        self.assertEqual(PendingPresentationDeletion.objects.get(pk=name).sha256, presentation.source_sha256)
        cleanup_expired_jobs()
        self.assertFalse(private_job_storage.exists(name))
        self.assertFalse(PendingPresentationDeletion.objects.exists())

    def test_first_cleanup_rejects_paths_outside_presentations(self):
        name = private_job_storage.save("other/example.png", ContentFile(b"example"))
        presentation = Presentation.objects.create(
            owner=self.user, title="Synthetic", file=name,
            source_sha256=hashlib.sha256(b"example").hexdigest(),
        )
        presentation.delete()
        self.assertTrue(private_job_storage.exists(name))
        self.assertFalse(PendingPresentationDeletion.objects.exists())

    def test_first_cleanup_rejects_changed_content(self):
        self.assertEqual(self.upload("changed-source").status_code, 201)
        presentation = Presentation.objects.get()
        path = Path(presentation.file.path)
        with transaction.atomic():
            presentation.delete()
            path.write_bytes(b"new content")
        self.assertEqual(path.read_bytes(), b"new content")
        self.assertFalse(PendingPresentationDeletion.objects.exists())

    def test_manual_replacement_retries_only_obsolete_unmodified_files(self):
        with (
            patch("pptxgallery.views.create_job", side_effect=self.queue_and_run_on_commit),
            patch("pptxgallery.job_executor.render_pptx_to_images", side_effect=self.render_slide),
        ):
            self.assert_conversion_succeeded(self.upload("manual-slide").data["id"])
        old = Slide.objects.get()
        with patch.object(private_job_storage, "delete", side_effect=PermissionError("private name")):
            response = self.client.patch(
                f"/api/tools/presentations/slides/{old.id}/",
                {"image": SimpleUploadedFile("slide.png", _png_bytes("red"), content_type="image/png")},
                format="multipart",
            )
        self.assertEqual(response.status_code, 200)
        current = Slide.objects.get()
        Path(old.image.path).write_bytes(b"different contents")
        # Another slide still needs the original thumbnail, even with the same digest.
        other = Slide.objects.create(
            presentation=old.presentation, index=2, image=old.thumb.name, image_sha256=old.thumb_sha256,
        )
        cleanup_expired_jobs()
        for file in (old.image, old.thumb, current.image, current.thumb):
            self.assertTrue(private_job_storage.exists(file.name))
        other.image = ""
        other.save(update_fields=["image"])
        cleanup_expired_jobs()
        self.assertFalse(private_job_storage.exists(old.thumb.name))
        self.assertEqual(Path(old.image.path).read_bytes(), b"different contents")

    def test_source_cleanup_survives_lock_and_respects_rollback(self):
        self.assertEqual(self.upload("locked-source").status_code, 201)
        presentation = Presentation.objects.get()
        name = presentation.file.name
        with transaction.atomic():
            presentation.delete()
            transaction.set_rollback(True)
        self.assertTrue(private_job_storage.exists(name))
        self.assertFalse(PendingPresentationDeletion.objects.exists())
        with (
            patch.object(private_job_storage, "delete", side_effect=PermissionError("private path")),
            self.assertLogs("pptxgallery.cleanup", level="WARNING") as logs,
        ):
            Presentation.objects.get().delete()
        self.assertNotIn("private path", " ".join(logs.output))
        self.assertEqual(PendingPresentationDeletion.objects.get().name, name)
        cleanup_expired_jobs()
        self.assertFalse(private_job_storage.exists(name))
        self.assertFalse(PendingPresentationDeletion.objects.exists())

    def test_concurrent_reconvert_requests_reserve_one_job(self):
        original = self.upload("concurrent-reconvert-original")
        self.assertEqual(original.status_code, 201)
        Job.objects.filter(pk=original.data["id"]).update(status=JobStatus.FAILED)
        presentation = Presentation.objects.get()
        start = Barrier(2)

        def reconvert(index):
            client = APIClient()
            client.force_authenticate(self.user)
            try:
                start.wait(timeout=10)
                return client.post(
                    f"/api/tools/presentations/presentations/{presentation.pk}/reconvert/",
                    HTTP_IDEMPOTENCY_KEY=f"concurrent-reconvert-{index}",
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(reconvert, (1, 2)))

        self.assertCountEqual(outcomes, [201, 409])
        self.assertEqual(Job.objects.count(), 2)

    def upload(self, key):
        return self.client.post(
            "/api/tools/presentations/presentations/upload/",
            {"title": "Architecture", "file": _presentation_upload()},
            format="multipart",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def queue_and_run_on_commit(self, *args, **kwargs):
        job, created = create_job(*args, **kwargs)
        transaction.on_commit(
            lambda: execute_claimed_job(
                claim_next_job("early-presentation-worker", ["presentations.convert"]),
                resolve_job_executor,
            )
        )
        return job, created

    def render_slide(self, _source, directory):
        image = directory / "slide-1.png"
        image.write_bytes(_png_bytes())
        return [image]

    def assert_conversion_succeeded(self, job_id):
        job = Job.objects.get(pk=job_id)
        presentation = Presentation.objects.get()
        self.assertEqual(job.status, JobStatus.SUCCEEDED, job.error_code)
        self.assertEqual(presentation.conversion_job_id, job.id)
        self.assertEqual(presentation.status, "ready")
        self.assertEqual(presentation.slides.count(), 1)
