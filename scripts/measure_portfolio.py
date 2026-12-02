"""Measure the one-worker SQLite profile on a fresh synthetic portfolio."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
from urllib.parse import quote
import secrets
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
from datetime import date, timedelta

ROOT = Path(__file__).resolve().parents[1]


def measure(root, documents, repetitions):
    envfile = root / "measurement.env"
    envfile.touch()
    database = root / "measure.sqlite3"
    os.environ.update(AWCENTER_ENV_FILE=str(envfile), DJANGO_SETTINGS_MODULE="awcenter.settings",
                      AWCENTER_DEPLOYMENT_MODE="development", SECRET_KEY=secrets.token_hex(40),
                      DATABASE_URL="sqlite:///" + quote(database.as_posix(), safe="/:"), DEBUG="True", CACHE_URL="",
                      PRIVATE_MEDIA_ROOT=str(root / "private"), JIRA_ENABLED="False")
    sys.path.insert(0, str(ROOT / "backend"))
    import django
    django.setup()
    from django.core.management import call_command
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from django.contrib.auth import get_user_model
    from orgs.models import Project
    from compliance.models import ComplianceDocument, CoverPage, WorkflowEvent
    from management_reports.services import build_report
    from jobs.models import Job
    from jobs.worker import claim_next_job
    from projects.registry import get_project_definitions_by_capability

    call_command("migrate", verbosity=0)
    available = [item.slug for item in get_project_definitions_by_capability("compliance")]
    projects = list(Project.objects.filter(slug__in=available).order_by("slug")[:3])
    for project in projects:
        cover = CoverPage.objects.create(project=project, number="TEST-001")
        for index in range(documents):
            due = date.today() + timedelta(days=index % 28 - 14)
            status = "to_be_issued" if index % 4 else "authority_review"
            doc = ComplianceDocument.objects.create(project=project, cover_page=cover,
                document_name=f"Synthetic document {index}", document_no=f"D-{index}",
                next_action_due_date=due, target_date=due, status=status)
            WorkflowEvent.objects.create(document=doc, sequence=1, status=status,
                effective_date=due - timedelta(days=30), source="import", reason="Synthetic")
    results = []
    for length in range(1, len(projects) + 1):
        times = []
        for _ in range(repetitions):
            start = time.perf_counter()
            with CaptureQueriesContext(connection) as captured:
                report = build_report(projects[:length])
            times.append(round(1000 * (time.perf_counter() - start), 1))
            assert report["totals"]["document_count"] == documents * length
        results.append(dict(projects=length, documents=documents*length, sql=len(captured),
                            median_ms=statistics.median(times),
                            json_bytes=len(json.dumps(report, ensure_ascii=False).encode())))
    # Measure client-observed wait behind one known writer, without a production connection.
    locked = threading.Event()
    def hold():
        with closing(sqlite3.connect(database)) as db:
            db.execute("BEGIN IMMEDIATE")
            locked.set()
            time.sleep(0.1)
    writer = threading.Thread(target=hold)
    writer.start()
    if not locked.wait(5):
        raise RuntimeError("Synthetic writer did not acquire the SQLite lock")
    with closing(sqlite3.connect(database, timeout=2)) as db:
        start = time.perf_counter()
        db.execute("BEGIN IMMEDIATE")
        lock_ms = round(1000*(time.perf_counter() - start), 1)
    writer.join()
    owner = get_user_model().objects.create_user("S99999")
    for i in range(8):
        Job.objects.create(owner=owner, title=f"Synthetic queue item {i}", kind="measurement", status="queued")
    waits = []
    for _ in range(8):
        job = claim_next_job("measurement-worker", {"measurement"})
        waits.append(round(1000*(job.started_at-job.created_at).total_seconds(), 1))
        time.sleep(0.025)
    connection.close()
    print(json.dumps(dict(portfolio=results, sqlite_writer_wait_ms=lock_ms,
                          writer_hold_ms=100, synthetic_service_ms=25, queue_wait_ms=waits), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, default=200, choices=range(1, 5001), metavar="1..5000")
    parser.add_argument("--repetitions", type=int, default=5, choices=range(1, 21), metavar="1..20")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aw-portfolio-") as directory:
        measure(Path(directory), args.documents, args.repetitions)
