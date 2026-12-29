"""CI must distinguish the one documented advisory from audit failures."""

import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts import check_python_audit as audit


class PythonAuditTests(unittest.TestCase):
    def setUp(self):
        self.finding = {"id": "GHSA-rr9w-vmjp-9cg9", "fix_versions": []}
        self.pillow = {"name": "pillow", "version": "13.0.0", "vulns": [self.finding]}
        self.clean = {"name": "other", "version": "1.0", "vulns": []}

    def run_scan(self, dependencies, status=1):
        result = subprocess.CompletedProcess([], status, stdout=json.dumps({"dependencies": dependencies}))
        output = io.StringIO()
        with patch.object(audit.subprocess, "run", return_value=result) as scan, redirect_stdout(output):
            code = audit.main()
        self.assertIn("--strict", scan.call_args.args[0])
        self.assertNotIn("--ignore-vuln", scan.call_args.args[0])
        return code, output.getvalue()

    def test_clean_report_needs_no_exception(self):
        self.assertEqual(self.run_scan([self.clean], status=0), (0, ""))

    def test_warning_identifies_the_unfixed_advisory(self):
        with patch.object(audit, "latest_pillow_affected", return_value=True):
            code, log = self.run_scan([self.clean, self.pillow])
        self.assertEqual(code, 0)
        self.assertIn("::warning::", log)
        self.assertIn("GHSA-rr9w-vmjp-9cg9", log)
        self.assertIn("13.0.0", log)

    def test_fix_or_unaffected_new_release_ends_exception(self):
        with patch.object(audit, "latest_pillow_affected", return_value=False):
            self.assertNotEqual(self.run_scan([self.pillow])[0], 0)
        self.finding["fix_versions"] = ["13.1.0"]
        with patch.object(audit, "latest_pillow_affected", return_value=True):
            self.assertNotEqual(self.run_scan([self.pillow])[0], 0)

    def test_latest_pypi_release_must_still_list_the_active_unfixed_advisory(self):
        entry = {"id": self.finding["id"], "fixed_in": [], "withdrawn": None}
        for records, expected in (([entry], True), ([], False), ([dict(entry, id="other")], False),
                                  ([dict(entry, fixed_in=["13.1.0"])], False),
                                  ([dict(entry, withdrawn="2027-01-01")], False)):
            response = io.StringIO(json.dumps({"vulnerabilities": records}))
            with self.subTest(records=records), patch.object(audit, "urlopen", return_value=response):
                self.assertEqual(audit.latest_pillow_affected(), expected)

    def test_other_findings_always_block(self):
        other = {"id": "GHSA-other", "fix_versions": []}
        for row in (dict(self.pillow, name="other"), dict(self.pillow, version="12.0.0"),
                    dict(self.pillow, vulns=[other]), dict(self.pillow, vulns=[self.finding, other])):
            with self.subTest(row=row), patch.object(audit, "latest_pillow_affected", return_value=True):
                self.assertNotEqual(self.run_scan([row])[0], 0)

    def test_missing_data_skipped_dependencies_and_scan_errors_block(self):
        for dependencies, status in (([], 0), ([self.clean], 1), ([self.pillow], 2),
                                     ([self.pillow], 0), ([{"skip_reason": "unknown"}], 1),
                                     ([dict(self.pillow, vulns=[{"id": self.finding["id"]}])], 1)):
            with self.subTest(status=status, dependencies=dependencies):
                self.assertNotEqual(self.run_scan(dependencies, status)[0], 0)
        with patch.object(audit, "latest_pillow_affected", side_effect=OSError("offline")):
            self.assertNotEqual(self.run_scan([self.pillow])[0], 0)

    def test_scanner_failure_without_a_report_is_an_error(self):
        result = subprocess.CompletedProcess([], 1, stdout="")
        with patch.object(audit.subprocess, "run", return_value=result), redirect_stdout(io.StringIO()):
            self.assertNotEqual(audit.main(), 0)
