"""Run pip-audit with the temporary, documented Pillow exception for CI."""

import json
import subprocess
import sys
from urllib.request import urlopen


ADVISORY = "GHSA-rr9w-vmjp-9cg9"


def latest_pillow_affected() -> bool:
    """Also catch a fixed PyPI release before the pinned version lists its fix."""
    with urlopen("https://pypi.org/pypi/pillow/json", timeout=20) as response:
        latest = json.load(response)
    return any(
        item["id"] == ADVISORY and not item.get("withdrawn") and item["fixed_in"] == []
        for item in latest["vulnerabilities"]
    )


def findings(report):
    dependencies = report["dependencies"]
    if not isinstance(dependencies, list) or not dependencies:
        raise ValueError("Missing dependency list")
    for dependency in dependencies:
        if ("skip_reason" in dependency or not dependency["name"] or not dependency["version"]
                or not isinstance(dependency["vulns"], list)):
            raise ValueError("Incomplete dependency scan")
        for issue in dependency["vulns"]:
            yield dependency["name"], dependency["version"], issue["id"], issue["fix_versions"]


def main() -> int:
    # pip-audit uses exit 1 for both vulnerabilities and operational failures.
    # Only a complete, consistent JSON report can qualify for the exception.
    result = subprocess.run(
        [sys.executable, "-m", "pip_audit", "--strict", "-r", "requirements.txt", "--format", "json"],
        stdout=subprocess.PIPE, text=True, check=False,
    )
    try:
        issues = list(findings(json.loads(result.stdout)))
        expected_status = 1 if issues else 0
        if result.returncode != expected_status:
            raise ValueError("Inconsistent pip-audit status")
        if not issues:
            return 0
        for issue in issues:
            print("pip-audit finding", json.dumps(issue))
        if issues == [("pillow", "13.0.0", ADVISORY, [])] and latest_pillow_affected():
            print(f"::warning::Pillow 13.0.0 - {ADVISORY} remains unfixed. See docs/pillow-audit.md")
            return 0
    except (OSError, ValueError, KeyError, TypeError):
        print("::error::Could not verify the complete pip-audit report or Pillow release status.")
        return 1
    print("::error::Blocking dependency findings. Review the pip-audit output above.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
