"""Architecture and security fitness functions for the first-production target."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase


BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_ROOT = BACKEND_ROOT.parent
FEATURE_PACKAGES = frozenset(
    {
        "attention",
        "automations",
        "compliance",
        "comparison",
        "jira",
        "ddf",
        "excel",
        "integrations",
        "media_tools",
        "management_reports",
        "orgs",
        "outlook",
        "pdf",
        "pptxgallery",
        "projects",
        "releases",
        "users",
        "word",
    }
)
# Approve individual exports. Adapter modules can also expose imported ORM models.
AUTOMATION_JIRA_IMPORTS = frozenset(
    {
        "integrations.jira.clear_jira_session",
        "integrations.jira.client.JiraConnector",
        "integrations.jira.contracts.JiraDraftPreflightBlocked",
        "integrations.jira.contracts.JiraDraftPreflightUnavailable",
        "integrations.jira.contracts.normalize_project_key",
        "integrations.jira.contracts.validate_extra_fields",
        "integrations.jira.contracts.validate_issue_key",
        "integrations.jira.create_contract.inspect_create_contract",
        "integrations.jira.create_contract.public_field",
        "integrations.jira.create_contract.safe_identity",
        "integrations.jira.effectivity.match_effectivity_options",
        "integrations.jira.effectivity.split_effectivity_values",
        "integrations.jira.failures.create_result_is_uncertain",
        "integrations.jira.publisher.build_create_fields",
        "integrations.jira.reviewed_subtasks.reviewed_subtask_response",
        "integrations.jira.sessions.JiraSessionError",
        "integrations.jira.sessions.has_legacy_jira_credential",
        "integrations.jira.sessions.jira_connector_for",
        "integrations.jira.sessions.require_jira_session",
    }
)
LEGACY_PROJECT_PACKAGES = frozenset(
    {"aesa", "blok30", "blok4050", "gokbey", "havasoj", "hys", "ozgur", "piku"}
)
LEGACY_RUNTIME_PACKAGES = frozenset({"common", "core", "doors", "docproof", "teamcenter"})


class ArchitectureFitnessTests(SimpleTestCase):
    def test_explicit_public_failure_codes_have_specific_recovery_steps(self):
        """Guard literal backend codes from silently falling back to a generic hint."""

        from awcenter.error_guidance import guidance_for

        helpers = {
            "JobExecutionFailure", "error_response", "integration_error", "ValidationError",
            "ScriptGenerationError", "_reject", "ConnectionsError",
        }
        missing = []
        for module, path in production_modules().items():
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") in helpers:
                    values = [arg.value for arg in node.keywords if arg.arg == "code"]
                    if not values and len(node.args) > 1:
                        values = [node.args[1]]
                elif isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "default_code":
                    values = [node.value]
                else:
                    continue
                for value in values:
                    code = getattr(value, "value", None)
                    if not isinstance(code, str) or not code.isupper():
                        continue
                    fallback = guidance_for(code.partition("_")[0] + "_UNKNOWN", 400)
                    if guidance_for(code, 400).recovery_hint == fallback.recovery_hint:
                        missing.append(f"{module}:{node.lineno} {code}")
        self.assertEqual(missing, [])

    def test_layer_tests_stay_out_of_product_sources(self):
        misplaced = []
        for layer in ("backend", "scripts"):
            root = REPOSITORY_ROOT / layer
            for path in root.rglob("test*.py"):
                if not path.is_relative_to(root / "tests"):
                    misplaced.append(path.relative_to(REPOSITORY_ROOT).as_posix())
        for folder in ("src", "scripts"):
            for path in (REPOSITORY_ROOT / "frontend" / folder).rglob("*"):
                if path.is_file() and re.match(r"(test-.*|.*\.(test|spec))\.[cm]?[jt]sx?$", path.name):
                    misplaced.append(path.relative_to(REPOSITORY_ROOT).as_posix())
        self.assertEqual(sorted(misplaced), [])

    def test_product_modules_do_not_import_test_helpers(self):
        violations = []
        for module, path in production_modules().items():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for line, imported in imported_names(module, path, tree):
                if imported.split(".", 1)[0] == "tests":
                    violations.append(f"{module}:{line} imports {imported}")
        self.assertEqual(violations, [])

    def test_ai_core_does_not_import_features_or_models(self):
        modules = production_modules()
        ai_modules = {
            module: path for module, path in modules.items()
            if module == "integrations.ai" or module.startswith("integrations.ai.")
        }
        self.assertTrue(ai_modules, "The central AI package must exist")
        # Shared TLS is infrastructure, not a feature. Audit it too so the AI
        # boundary cannot acquire business or Django dependencies indirectly.
        boundary_modules = {
            module: path for module, path in modules.items()
            if module in ai_modules or module == "integrations.tls"
        }
        violations = []
        for module, path in boundary_modules.items():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for line, imported in imported_names(module, path, tree):
                root = imported.split(".", 1)[0]
                forbidden_feature = root in FEATURE_PACKAGES or root == "jobs"
                within_ai = module in ai_modules and (
                    imported == "integrations.ai" or imported.startswith("integrations.ai.")
                )
                within_tls = longest_module_prefix(imported, modules) == "integrations.tls"
                forbidden_django = imported.startswith("django.") and not (
                    module == "integrations.ai.config"
                    and (imported == "django.conf" or imported.startswith("django.conf."))
                )
                if (forbidden_feature and not (within_ai or within_tls)) or forbidden_django or root == "awcenter":
                    violations.append(f"{module}:{line} -> {imported}")
        self.assertEqual(violations, [])

    def test_production_import_graph_is_acyclic(self):
        modules = production_modules()
        graph = import_graph(modules)
        cycles = [component for component in strongly_connected_components(graph) if len(component) > 1]

        self.assertEqual(cycles, [], f"Production import cycles: {cycles}")

    def test_jira_handlers_do_not_depend_on_other_view_modules(self):
        modules = {
            name: path for name, path in production_modules().items()
            if name.startswith("integrations.jira.")
        }
        violations = [
            (name, target)
            for name, dependencies in import_graph(modules).items()
            if name != "integrations.jira.urls"
            for target in sorted(dependencies)
            if target.endswith((".views", "_views"))
        ]
        self.assertEqual(violations, [])

    def test_jobs_kernel_does_not_import_feature_executors(self):
        violations = []
        for module, path in production_modules().items():
            if module != "jobs" and not module.startswith("jobs."):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for line, imported in imported_names(module, path, tree):
                if imported.split(".", 1)[0] in FEATURE_PACKAGES:
                    violations.append(f"{module}:{line} -> {imported}")
        self.assertEqual(violations, [])

    def test_composition_root_does_not_own_vendor_adapters(self):
        forbidden = {
            "assessment_client.py",
            "docproof.py",
            "doors.py",
            "jira.py",
            "mail.py",
            "teamcenter.py",
        }
        present = {
            path.name
            for path in (BACKEND_ROOT / "awcenter").glob("*.py")
            if path.name in forbidden
        }
        self.assertEqual(present, set())

    def test_vendor_clients_live_behind_the_integrations_boundary(self):
        required = {
            "assessment.py",
            "docproof.py",
            "doors/client.py",
            "jira/client.py",
            "mail.py",
            "teamcenter/client.py",
        }
        missing = {
            relative
            for relative in required
            if not (BACKEND_ROOT / "integrations" / relative).is_file()
        }
        legacy = {
            relative
            for relative in {
                "awcenter/assessment_client.py",
                "docproof/client.py",
                "doors/client/client.py",
                "teamcenter/client.py",
                "teamcenter/transport.py",
            }
            if (BACKEND_ROOT / relative).exists()
        }
        self.assertEqual(missing, set())
        self.assertEqual(legacy, set())

    def test_automations_do_not_import_dcc_implementation_modules(self):
        violations = []
        for module, path in production_modules().items():
            if module != "automations" and not module.startswith("automations."):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for line, imported in imported_names(module, path, tree):
                parts = imported.split(".")
                if (
                    parts[0] == "jira"
                    or parts[:2] == ["integrations", "models"]
                    or (parts[:2] == ["integrations", "jira"] and imported not in AUTOMATION_JIRA_IMPORTS)
                ):
                    violations.append(f"{module}:{line} -> {imported}")
        self.assertEqual(violations, [])

    def test_legacy_runtime_packages_and_model_identity_are_absent(self):
        for package in LEGACY_RUNTIME_PACKAGES:
            self.assertFalse(
                any((BACKEND_ROOT / package).glob("*.py")),
                f"Legacy runtime package remains: {package}",
            )
        for slug in LEGACY_PROJECT_PACKAGES:
            self.assertFalse((BACKEND_ROOT / "projects" / slug).exists())
        violations = source_matches(r"_meta\.app_label", production_modules())
        self.assertEqual(violations, [])

    def test_runtime_does_not_select_behavior_by_known_project_slug(self):
        from tests.fixtures.workflow import sample_catalog

        codes = {row["slug"] for row in sample_catalog()["projects"]}
        violations = []
        for module, path in production_modules().items():
            source = path.read_text(encoding="utf-8-sig")
            if not any(f'"{code}"' in source or f"'{code}'" in source for code in codes):
                continue
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node, (ast.Compare, ast.MatchValue, ast.Dict, ast.keyword)):
                    continue
                if isinstance(node, ast.keyword) and "slug" not in (node.arg or ""):
                    continue
                if any(isinstance(n, ast.Constant) and n.value in codes for n in ast.walk(node)):
                    violations.append((module, node.lineno))
        self.assertEqual(violations, [])

    def test_browser_auth_and_frontend_boundaries_are_fail_closed(self):
        backend_source = combined_source(production_modules())
        self.assertNotIn("TokenAuthentication", backend_source)
        self.assertNotIn("rest_framework.authtoken", backend_source)

        frontend_files = list((REPOSITORY_ROOT / "frontend/src").rglob("*.ts")) + list(
            (REPOSITORY_ROOT / "frontend/src").rglob("*.vue")
        )
        direct_axios = []
        store_locator = []
        credential_storage = []
        for path in frontend_files:
            source = path.read_text(encoding="utf-8")
            relative = path.relative_to(REPOSITORY_ROOT).as_posix()
            if ("/components/" in relative or "/views/" in relative) and re.search(
                r"from\s+['\"]axios['\"]", source
            ):
                direct_axios.append(relative)
            if re.search(r"window\.\$[A-Za-z0-9_]*Store\b", source):
                store_locator.append(relative)
            for line_number, line in enumerate(source.splitlines(), start=1):
                if "localStorage" in line and re.search(
                    r"token|jsessionid|credential", line, re.IGNORECASE
                ):
                    credential_storage.append(f"{relative}:{line_number}")
        self.assertEqual(direct_axios, [])
        self.assertEqual(store_locator, [])
        self.assertEqual(credential_storage, [])

    def test_root_urls_publish_only_canonical_api_and_no_public_media(self):
        source = (BACKEND_ROOT / "awcenter/urls.py").read_text(encoding="utf-8")
        self.assertNotIn('path("media/', source)
        self.assertNotIn('path("download/', source)
        for route in re.findall(r'path\("([^"<]*)', source):
            if route in {
                "",
                "admin/",
                "app/",
                "health/live/",
                "health/ready/",
            }:
                continue
            self.assertTrue(route.startswith("api/"), route)


class JobBoundaryRuleTests(SimpleTestCase):
    def check_boundary(self, package, source):
        with TemporaryDirectory() as directory:
            path = Path(directory) / package / "worker.py"
            path.parent.mkdir()
            path.write_text(source, encoding="utf-8")
            with patch(__name__ + ".BACKEND_ROOT", Path(directory)):
                checks = ArchitectureFitnessTests()
                checks.test_jobs_kernel_does_not_import_feature_executors()
                checks.test_automations_do_not_import_dcc_implementation_modules()

    def test_local_imports_and_public_adapters_are_allowed(self):
        self.check_boundary("jobs", "from . import models, retention as cleanup")
        self.check_boundary("jobs", "from awcenter import job_retention")
        self.check_boundary("automations", "from integrations.jira.client import JiraConnector as adapter")
        self.check_boundary("automations", "from integrations.jira.sessions import JiraSessionError, jira_connector_for")
        self.check_boundary("automations", "from integrations.jira.contracts import validate_issue_key")
        self.check_boundary("automations", "from integrations.jira.reviewed_subtasks import reviewed_subtask_response")
        self.check_boundary("automations", "from integrations.jira import clear_jira_session")

    def test_feature_imports_are_rejected_in_jobs(self):
        for source in (
            "import pathlib, compliance.models as records",
            "from ..integrations.jira import client",
            "from .. import jobs, automations as executors",
            "from users.models import User",
            "from releases.models import ReleaseNote",
        ):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.check_boundary("jobs", source)

    def test_jira_implementation_imports_are_rejected_in_automations(self):
        for source in (
            "import pathlib, jira as vendor",
            "import integrations.jira.workflow_models as records",
            "from integrations.jira import client, issue_draft_models as drafts",
            "from ..integrations.jira.credential_models import JiraSavedToken",
            "from integrations.models import JiraIssueDraft",
            "from integrations.jira.sessions import JiraSavedToken",
            "from integrations.jira import sessions, client as adapter",
            "import integrations.jira.sessions as sessions",
            "from integrations import jira",
            "from ..integrations.jira.sessions import JiraSessionError, JiraSavedToken as token",
            "from integrations.jira.sessions import *",
            "from integrations.jira.issue_draft_services import approve",
            "from integrations.jira.reviewed_subtasks import enqueue_subtask_batch",
        ):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.check_boundary("automations", source)


class AIBoundaryRuleTests(SimpleTestCase):
    def check_boundary(self, source, *, module="integrations.ai.transport", tls_source=""):
        # Supply a small source tree to the real import scanner, never import it.
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name, content in {module: source, "integrations.tls": tls_source}.items():
                path = root.joinpath(*name.split(".")).with_suffix(".py")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            with patch(__name__ + ".BACKEND_ROOT", root):
                ArchitectureFitnessTests(
                    "test_ai_core_does_not_import_features_or_models"
                ).test_ai_core_does_not_import_features_or_models()

    def test_ai_transport_can_use_framework_independent_tls(self):
        for source in (
            "from integrations.tls import tls_post",
            "from ..tls import tls_post",
            "from integrations import tls",
        ):
            with self.subTest(source=source):
                self.check_boundary(source, tls_source="import ssl\nimport requests")

    def test_ai_core_still_rejects_business_and_framework_imports(self):
        for source in (
            "from integrations.assessment import ask_assessment",
            "from .. import assistant",
            "from orgs.models import Project",
            "from users.models import User",
            "from jobs import models",
            "from awcenter import settings",
            "from django.db import models",
            "from django.conf import settings",
            "from integrations.tls_helpers import tls_post",
        ):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.check_boundary(source)

    def test_shared_tls_cannot_hide_business_or_framework_dependencies(self):
        for source in (
            "from integrations.assessment import ask_assessment",
            "from . import assistant",
            "from integrations.ai import client",
            "from orgs.models import Project",
            "from users.models import User",
            "from jobs import models",
            "from awcenter import settings",
            "from django.conf import settings",
        ):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.check_boundary("import requests", tls_source=source)

    def test_only_ai_configuration_can_import_django_settings(self):
        self.check_boundary("from django.conf import settings", module="integrations.ai.config")
        with self.assertRaises(AssertionError):
            self.check_boundary("from django.db import models", module="integrations.ai.config")


def production_modules() -> dict[str, Path]:
    modules = {}
    for path in BACKEND_ROOT.rglob("*.py"):
        relative = path.relative_to(BACKEND_ROOT)
        if "__pycache__" in relative.parts or "migrations" in relative.parts:
            continue
        if relative.parts[0] == "tests":
            continue
        if path.name == "manage.py":
            module = "manage"
        else:
            parts = list(relative.with_suffix("").parts)
            if parts[-1] == "__init__":
                parts.pop()
            module = ".".join(parts)
        if module:
            modules[module] = path
    return modules


def import_graph(modules: dict[str, Path]) -> dict[str, set[str]]:
    graph = {module: set() for module in modules}
    for module, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = longest_module_prefix(alias.name, modules)
                    if target and target != module:
                        graph[module].add(target)
            elif isinstance(node, ast.ImportFrom):
                base = resolve_from_module(module, path.name == "__init__.py", node)
                candidates = [
                    *([] if node.module is None else [base]),
                    *(f"{base}.{alias.name}" for alias in node.names if base),
                ]
                for candidate in candidates:
                    target = longest_module_prefix(candidate, modules)
                    if target and target != module:
                        graph[module].add(target)
    return graph


def resolve_from_module(module: str, is_package: bool, node: ast.ImportFrom) -> str:
    if not node.level:
        return node.module or ""
    package = module.split(".") if is_package else module.split(".")[:-1]
    keep = max(0, len(package) - node.level + 1)
    prefix = package[:keep]
    if node.module:
        prefix.extend(node.module.split("."))
    return ".".join(prefix)


def longest_module_prefix(candidate: str, modules: dict[str, Path]) -> str | None:
    parts = candidate.split(".") if candidate else []
    for length in range(len(parts), 0, -1):
        value = ".".join(parts[:length])
        if value in modules:
            return value
    return None


def imported_names(module: str, path: Path, tree: ast.Module):
    """Resolve each import target before any local alias is applied."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = resolve_from_module(module, path.name == "__init__.py", node)
            for alias in node.names:
                yield node.lineno, f"{base}.{alias.name}" if base else alias.name


def strongly_connected_components(graph: dict[str, set[str]]) -> list[list[str]]:
    index = 0
    stack = []
    indices = {}
    lowlinks = {}
    on_stack = set()
    components = []

    def visit(node):
        nonlocal index
        indices[node] = lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for target in graph[node]:
            if target not in indices:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[target])
        if lowlinks[node] != indices[node]:
            return
        component = []
        while True:
            target = stack.pop()
            on_stack.remove(target)
            component.append(target)
            if target == node:
                break
        components.append(sorted(component))

    for node in graph:
        if node not in indices:
            visit(node)
    return components


def source_matches(pattern: str, modules: dict[str, Path]) -> list[str]:
    compiled = re.compile(pattern)
    return [module for module, path in modules.items() if compiled.search(path.read_text(encoding="utf-8"))]


def combined_source(modules: dict[str, Path]) -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in modules.values())
