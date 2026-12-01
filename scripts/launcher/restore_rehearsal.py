"""Rehearse a Manager pre-migration snapshot in disposable owner-only storage."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
import json
import os
from pathlib import Path
from urllib.parse import quote
import re
import secrets
import subprocess
import tempfile
import time
import uuid

from .installation_backup import (
    _copy_media, _digest_json, _publish, _read_receipt, _reject_journals, _verify_backup,
)
from .installation_permissions import require_private, require_unlinked, secure_path
from .installation_state import private_directory
from .model import LauncherError


STAGES = ("schema", "login", "local_job", "private_download")
TURKEY = timezone(timedelta(hours=3))


def _report_path(home, profile):
    if profile not in {"dev", "prod"}:
        raise LauncherError("Unknown restore profile")
    return home / "restore-rehearsals" / profile / "last-success.json"


def latest_success(home, profile):
    path = _report_path(home, profile)
    require_unlinked(path)
    if not path.exists():
        return None
    require_private(path)
    try:
        if path.stat().st_size > 2048:
            raise ValueError
        report = json.loads(path.read_text(encoding="utf-8"))
        if (set(report) != {"completed_at", "elapsed_ms", "checks"}
                or report["checks"] != list(STAGES)
                or type(report["elapsed_ms"]) is not int or report["elapsed_ms"] < 0
                or datetime.fromisoformat(report["completed_at"]).tzinfo is None):
            raise ValueError
        return report
    except (ValueError, TypeError, OSError):
        raise LauncherError("Restore rehearsal summary could not be verified") from None


def format_success(report):
    if report is None:
        return "Bu profil için başarılı geri yükleme provası kaydedilmedi."
    completed = datetime.fromisoformat(report["completed_at"]).astimezone(TURKEY)
    return (f"Son başarılı prova {completed:%d.%m.%Y %H:%M:%S} (İstanbul), "
            f"{report['elapsed_ms'] / 1000:.2f} saniye. Şema, oturum, yerel iş ve özel indirme doğrulandı.")


def rehearsal_environment(clone):
    # Inherit only OS runtime paths. The empty explicit env file excludes a real
    # backend/.env, including provider credentials and production storage paths.
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "LANG", "LC_ALL")
           if key in os.environ}
    empty_env = clone / ".env"
    empty_env.touch(exist_ok=False)
    secure_path(empty_env)
    return {
        **env, "AWCENTER_ENV_FILE": str(empty_env), "AWCENTER_DEPLOYMENT_MODE": "development",
        "DEBUG": "True", "SECRET_KEY": secrets.token_urlsafe(48), "ALLOWED_HOSTS": "localhost",
        "DJANGO_SETTINGS_MODULE": "awcenter.settings", "DATABASE_URL": "sqlite:///" + quote((clone / "database.sqlite3").as_posix(), safe="/:"),
        "PRIVATE_MEDIA_ROOT": str(clone / "private_media"), "MEDIA_ROOT": str(clone / "public"),
        "MODEL_RUNTIME_DIR": str(clone / "models"), "CUSTOM_TEMPLATE_DIR": str(clone / "templates"),
        "STATIC_ROOT": str(clone / "static"), "AWCENTER_MAIL_TRANSPORT": "disabled",
        "EMAIL_BACKEND": "django.core.mail.backends.dummy.EmailBackend",
        "TEMP": str(clone), "TMP": str(clone), "TMPDIR": str(clone),
    }


def rehearse_snapshot(home, profile, snapshot_id, python, *, timeout=900):
    report_path = _report_path(home, profile)
    if not re.fullmatch(r"[a-f0-9]{32}", snapshot_id):
        raise LauncherError("Invalid migration snapshot identifier")
    home = home.absolute()
    require_private(home)
    source = home / "backups" / profile / snapshot_id
    require_private(source)
    receipt = _read_receipt(source / "receipt.json")
    manifest_path = source / "manifest.json"
    if (receipt.get("initialized") is not False or receipt["status"] not in
            {"snapshot_verified", "started", "failed", "verified"} or not manifest_path.is_file()):
        raise LauncherError("A verified pre-migration snapshot with private media is required")
    require_private(manifest_path)
    started = time.monotonic()

    def check():
        if time.monotonic() - started >= timeout:
            raise LauncherError("Restore rehearsal timed out")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (_digest_json(manifest) != receipt.get("manifest_sha256")
                or not isinstance(manifest, dict) or manifest.get("binding") != receipt.get("binding")
                or manifest.get("plan") != receipt.get("plan")):
            raise ValueError
    except (ValueError, TypeError, UnicodeError):
        raise LauncherError("Migration snapshot manifest could not be verified") from None
    require_private(source / "private_media")
    _reject_journals(source / "database.sqlite3")
    _verify_backup(source, manifest, check)

    directory = private_directory(report_path.parent, root=home)
    with tempfile.TemporaryDirectory(prefix="restore-probe-", dir=directory) as temp:
        clone = Path(temp)
        secure_path(clone)
        database = clone / "database.sqlite3"
        with (source / "database.sqlite3").open("rb") as incoming, database.open("xb") as outgoing:
            secure_path(database)
            while block := incoming.read(1024 * 1024):
                check()
                outgoing.write(block)
        _copy_media(source / "private_media", clone / "private_media", manifest["media"], check)
        _verify_backup(clone, manifest, check)
        env = rehearsal_environment(clone)
        check()
        try:
            run = subprocess.run(
                [str(python), "-I", "-B", str(Path(__file__).with_name("restore_probe.py")), str(clone)],
                cwd=clone, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=max(1, timeout - (time.monotonic() - started)),
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise LauncherError("Restore rehearsal timed out") from None
        if run.returncode != 0:
            stage = run.stdout.decode("ascii", errors="ignore").strip()
            raise LauncherError("Restore rehearsal failed during " + (stage if stage in STAGES else "startup"))
        if run.stdout.strip() != b"ok":
            raise LauncherError("Restore rehearsal did not finish every check")
    report = {"completed_at": datetime.now(UTC).isoformat(), "elapsed_ms": round((time.monotonic() - started)*1000),
              "checks": list(STAGES)}
    temporary = directory / (".success-" + uuid.uuid4().hex)
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            secure_path(temporary)
            json.dump(report, stream)
            stream.flush()
            os.fsync(stream.fileno())
        _publish(temporary, report_path, replace=True)
    finally:
        temporary.unlink(missing_ok=True)
    return report
