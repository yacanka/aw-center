"""Load mail configuration in an isolated settings process."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase


class MailTimeoutSettingsTests(SimpleTestCase):
    def load_settings(self, timeout, *, lease="900"):
        with TemporaryDirectory() as directory:
            environment_file = Path(directory) / "empty.env"
            environment_file.touch()
            environment = os.environ.copy()
            environment.update(
                SECRET_KEY="isolated-mail-test",
                AWCENTER_DEPLOYMENT_MODE="development",
                AWCENTER_ENV_FILE=str(environment_file),
                EMAIL_TIMEOUT=timeout,
                COMPDOC_NOTIFICATION_LOCK_SECONDS=lease,
            )
            return subprocess.run(
                [sys.executable, "-c", "from awcenter import settings as s; print(s.EMAIL_TIMEOUT, s.COMPDOC_NOTIFICATION_LOCK_SECONDS)"],
                cwd=Path(__file__).resolve().parents[2],
                env=environment,
                capture_output=True,
                text=True,
                timeout=10,
            )

    def test_smtp_timeout_is_fixed_and_shorter_than_notification_lease(self):
        for value in ("0", "-1", "30.1", "nan", "inf", "0.5", "10", "30"):
            with self.subTest(timeout=value):
                result = self.load_settings(value, lease="30")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "10.0 900")
