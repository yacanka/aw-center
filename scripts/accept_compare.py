"""Exercise the built SPA, Django session, durable worker and XLSX output in a disposable install."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
from urllib.parse import quote
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]


def run(channel=None):
    with tempfile.TemporaryDirectory(prefix="aw-compare-") as temporary, ExitStack() as stack:
        root = Path(temporary)
        envfile = root / "isolated.env"
        envfile.touch()
        env = {**os.environ, "AWCENTER_ENV_FILE": str(envfile),
               "SECRET_KEY": secrets.token_urlsafe(48), "DEBUG": "True",
               "DATABASE_URL": "sqlite:///" + quote((root / "test.sqlite3").as_posix(), safe="/:"),
               "CACHE_URL": "", "CACHE_DIRECTORY": str(root / "cache"),
               "MEDIA_ROOT": str(root / "media"), "PRIVATE_MEDIA_ROOT": str(root / "private"),
               "STATIC_ROOT": str(root / "static"), "AWCENTER_DEPLOYMENT_MODE": "development",
               "ALLOWED_HOSTS": "127.0.0.1", "SESSION_COOKIE_SECURE": "False", "CSRF_COOKIE_SECURE": "False",
               "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
               "DJANGO_SUPERUSER_USERNAME": "R12345", "DJANGO_SUPERUSER_EMAIL": "test@example.invalid",
               "DJANGO_SUPERUSER_PASSWORD": secrets.token_urlsafe(24)}
        for key in ("TEAMCENTER_BASE_URL", "DOORS_EXECUTABLE", "DOORS_DATABASE", "JIRA_URL",
                    "DOCPROOF_URL", "NUMARATOR_BASE_URL"):
            env[key] = ""
        manage = [sys.executable, str(ROOT / "backend/manage.py")]
        for args in (["migrate", "--noinput"], ["createsuperuser", "--noinput"],
                     ["collectstatic", "--noinput"], ["verify_frontend_artifact"]):
            subprocess.run(manage + args, env=env, check=True, stdout=subprocess.DEVNULL)
        with socket.socket() as port_probe:
            port_probe.bind(("127.0.0.1", 0))
            port = port_probe.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        for args in (["runserver", f"127.0.0.1:{port}", "--noreload"],
                     ["run_job_worker", "--poll-interval", "0.2"]):
            process = subprocess.Popen(manage + args, env=env, stdout=subprocess.DEVNULL)
            stack.callback(stop, process)
        for _ in range(100):
            try:
                with urlopen(origin + "/health/ready/", timeout=1):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("The isolated Django service did not become ready")
        for filename, cell in (("old", "Synthetic before"), ("new", "Synthetic after")):
            book = Workbook()
            book.active.append(["ID", "Name"])
            book.active.append([1, cell])
            book.save(root / (filename + ".xlsx"))
            book.close()
        subprocess.run(["node", str(ROOT / "frontend/tests/e2e/accept-compare.mjs"),
                        origin, str(root), channel or ""], env=env, check=True, timeout=180)
        book = load_workbook(root / "download.xlsx", read_only=True)
        try:
            if not any(row[-2:] == ("Synthetic before", "Synthetic after")
                       for row in book["Differences"].values):
                raise RuntimeError("The downloaded report did not contain the changed cell")
        finally:
            book.close()
        print("PASS: Chromium login, two XLSX uploads, worker inspection and comparison, downloaded cell.")


def stop(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="Optional installed Chromium channel, e.g. chrome")
    run(parser.parse_args().channel)
