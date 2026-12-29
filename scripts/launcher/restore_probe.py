"""Internal subprocess for restore_rehearsal. Run only against its verified clone."""

from io import BytesIO, StringIO
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
from uuid import uuid4


def _expect(value):
    if not value:
        raise RuntimeError("Rehearsal check failed")


def _block_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.bind"}:
        raise PermissionError("Restore rehearsals are offline")


def inspect_historical_source(clone, backend):
    """Verify the historical Django app against its temporary SQLite snapshot."""
    stage = "startup"
    try:
        _expect(clone == Path.cwd() and backend == clone.parent / "source" / "backend")
        _expect(Path(os.environ["AWCENTER_ENV_FILE"]) == clone / ".env")
        _expect((clone / ".env").stat().st_size == 0)
        sys.path[:0] = [str(backend), str(backend.parent)]
        sys.addaudithook(_block_network)

        import django
        django.setup()
        from django.conf import settings
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        from django.test import Client
        from orgs.models import Project

        stage = "schema"
        _expect(connection.vendor == "sqlite" and Path(connection.settings_dict["NAME"]).resolve() == clone / "database.sqlite3")
        _expect(Path(settings.PRIVATE_MEDIA_ROOT).resolve() == clone / "private_media")
        _expect(settings.AWCENTER_MAIL_TRANSPORT == "disabled")
        executor = MigrationExecutor(connection)
        loader = executor.loader
        loader.check_consistent_history(connection)
        _expect(set(loader.applied_migrations) <= set(loader.disk_migrations))
        _expect(not loader.detect_conflicts() and not executor.migration_plan(loader.graph.leaf_nodes()))
        call_command("check", verbosity=0, stdout=StringIO(), stderr=StringIO())

        stage = "records"
        users = get_user_model().objects
        projects = sum(1 for _ in Project.objects.values_list("name", "slug").iterator())
        accounts = users.count()
        client = Client(HTTP_HOST="localhost")
        _expect(client.get("/api/session/").json()["state"] == "anonymous")
        user = users.filter(is_active=True).order_by("-is_superuser", "pk").first()
        if user is not None:
            client.force_login(user)
            _expect(client.get("/api/session/").json()["state"] == "authenticated")
            _expect(client.get("/api/projects/").status_code == 200)
        connection.close()
    except (Exception, SystemExit):
        print(stage)
        return 1
    print(json.dumps({"projects": projects, "accounts": accounts, "session": user is not None}))
    return 0


def verify_download(client, job, outsider):
    url = f"/api/jobs/{job.pk}/download/"
    download = client.get(url, secure=True)
    _expect(download.status_code == 200)
    digest = hashlib.sha256()
    for chunk in download.streaming_content:
        digest.update(chunk)
    _expect(digest.hexdigest() == job.output_sha256)
    _expect(outsider.get(url, secure=True).status_code == 404)


def main(clone):
    stage = "schema"
    try:
        _expect(clone == Path.cwd() and clone.name.startswith("restore-probe-"))
        _expect(Path(os.environ["AWCENTER_ENV_FILE"]) == clone / ".env")
        _expect((clone / ".env").stat().st_size == 0)
        root = Path(__file__).resolve().parents[2]
        sys.path[:0] = [str(root / "backend"), str(root)]

        sys.addaudithook(_block_network)
        from scripts.launcher.installation_probe import inspect_backend
        state = inspect_backend(startup_only=True)
        from django.conf import settings
        from django.core.management import call_command
        from django.db import connections
        _expect(Path(settings.DATABASES["default"]["NAME"]).resolve() == clone / "database.sqlite3")
        _expect(Path(settings.PRIVATE_MEDIA_ROOT).resolve() == clone / "private_media")
        _expect(settings.AWCENTER_MAIL_TRANSPORT == "disabled")
        _expect(state["schema"] in {"pending", "ready"} and state["auto_migrate_safe"])
        call_command("migrate", interactive=False, verbosity=0, stdout=StringIO())
        call_command("check", verbosity=0, stdout=StringIO())
        call_command("migrate", check_unapplied=True, verbosity=0, stdout=StringIO())
        from django.contrib.auth import get_user_model
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIClient
        from docx import Document
        from jobs.models import Job
        from jobs.worker import claim_specific_job, execute_claimed_job
        from awcenter.job_executors import resolve_job_executor
        from awcenter.release_smoke import _smoke_username

        stage = "login"
        username, password = _smoke_username("R"), secrets.token_urlsafe(32)
        user = get_user_model().objects.create_user(username=username, password=password)
        browser = APIClient(enforce_csrf_checks=True, HTTP_HOST="localhost")
        session = "/api/session/"
        _expect(browser.get(session, secure=True).status_code == 200)
        browser.credentials(HTTP_REFERER="https://localhost/app/", HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value)
        login = browser.post(session, {"username": username, "password": password}, format="json", secure=True)
        _expect(login.status_code == 200 and login.data["state"] == "authenticated")
        browser.credentials(HTTP_REFERER="https://localhost/app/", HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value)

        stage = "local_job"
        inputs = {}
        for key in ("first", "second"):
            doc = Document()
            doc.add_paragraph(f"Synthetic revision {key}")
            stream = BytesIO()
            doc.save(stream)
            inputs[key] = SimpleUploadedFile(key + ".docx", stream.getvalue(), "application/octet-stream")
        response = browser.post("/api/tools/compare/jobs/", {**inputs, "parameters": json.dumps({"output_type": "excel"})},
                                format="multipart", secure=True, HTTP_IDEMPOTENCY_KEY="rehearsal-" + uuid4().hex)
        _expect(response.status_code == 201)
        job = Job.objects.get(pk=response.data["id"], owner=user, kind="comparison.compare")
        claimed = claim_specific_job("restore-" + uuid4().hex, job.pk, job.kind)
        _expect(claimed is not None)
        execute_claimed_job(claimed, resolve_job_executor)
        job.refresh_from_db()
        _expect(job.status == "succeeded")

        stage = "private_download"
        outsider = APIClient(HTTP_HOST="localhost")
        outsider.force_authenticate(get_user_model().objects.create_user(username=_smoke_username("Q")))
        verify_download(browser, job, outsider)
        restored = Job.objects.filter(status="succeeded", owner__is_active=True).exclude(pk=job.pk).exclude(
            output_file=""
        ).select_related("owner").order_by("-completed_at").first()
        if restored is not None:
            owner_client = APIClient(HTTP_HOST="localhost")
            owner_client.force_login(restored.owner)
            verify_download(owner_client, restored, outsider)
        connections.close_all()
    except (Exception, SystemExit):
        print(stage)
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    clone = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 3:
        sys.exit(inspect_historical_source(clone, Path(sys.argv[2]).resolve()))
    sys.exit(main(clone))
