import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import skipUnless

import yaml
from django.test import SimpleTestCase

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
COMPOSE_COMMAND = (
    [shutil.which("docker-compose")] if shutil.which("docker-compose") else None
)
AI_SETTING_NAMES = (
    "URL", "MODEL_ID", "ALLOWED_HOSTS", "READ_TIMEOUT_SECONDS",
)


class DeploymentContractTests(SimpleTestCase):
    """Protect the future immutable container topology."""

    def test_product_lock_excludes_local_inference_packages(self):
        packages = {
            line.partition("==")[0].strip().lower()
            for line in self.read("requirements.txt").splitlines()
            if "==" in line and not line.startswith(("#", " "))
        }
        self.assertIn("django", packages)
        local_inference = {
            "torch", "sentence-transformers", "transformers", "sentencepiece",
            "tokenizers", "huggingface-hub", "hf-xet", "safetensors", "antalia-mini", "pywhispercpp",
        }
        self.assertEqual(packages & local_inference, set())

    @skipUnless(COMPOSE_COMMAND, "Compose CLI is required for environment rendering")
    def test_compose_keeps_unset_central_settings_absent_and_explicit_empty_present(self):
        with TemporaryDirectory(prefix="ai-compose-test-") as directory:
            env_file = Path(directory) / "empty.env"
            env_file.write_text("", encoding="utf-8")
            environment = {
                "PATH": os.environ.get("PATH", ""),
                "AWCENTER_RELEASE": "synthetic-release",
                "SECRET_KEY": "synthetic-test-secret",
                "AWCENTER_HOST": "awcenter.example.test",
                "DATABASE_URL": "postgres://synthetic:synthetic@database/awcenter",
                "REDIS_PASSWORD": "synthetic-password",
                "AWCENTER_IMAGE": "example.test/awcenter@sha256:" + "a" * 64,
                "DOCUMENT_TEMPLATE_DIRECTORY": directory,
                "TLS_CERTIFICATE_FILE": str(Path(directory) / "cert.pem"),
                "TLS_PRIVATE_KEY_FILE": str(Path(directory) / "key.pem"),
                "POSTGRES_PASSWORD": "synthetic-password",
            }
            for explicit_empty in (False, True):
                with self.subTest(explicit_empty=explicit_empty):
                    fixture = {**environment}
                    if explicit_empty:
                        fixture["AI_API_URL"] = ""
                    result = subprocess.run(
                        [*COMPOSE_COMMAND, "--env-file", str(env_file), "-f",
                         str(REPOSITORY_ROOT / "docker-compose.yml"), "config", "--format", "json"],
                        env=fixture, capture_output=True, text=True, check=True, timeout=30,
                    )
                    services = json.loads(result.stdout)["services"]
                    backend_environment = services["backend"]["environment"]
                    for suffix in AI_SETTING_NAMES:
                        name = f"AI_API_{suffix}"
                        if explicit_empty and suffix == "URL":
                            self.assertEqual(backend_environment[name], "")
                        else:
                            # Compose retains unresolved passthrough keys as null;
                            # they are unset in the container, unlike explicit "".
                            self.assertIsNone(backend_environment.get(name))

    def test_ai_provider_environment_is_limited_to_backend_lifecycle(self):
        services = yaml.safe_load(self.read("docker-compose.yml"))["services"]
        backend_environment = services["backend"]["environment"]
        self.assertFalse(any(key.startswith("ASSESSMENT_API_") for key in backend_environment))
        for fixed in ("AI_API_CONNECT_TIMEOUT_SECONDS", "AI_API_MAX_RESPONSE_BYTES", "DATABASE_CONN_MAX_AGE"):
            self.assertNotIn(fixed, backend_environment)
        for suffix in AI_SETTING_NAMES:
            self.assertIn(f"AI_API_{suffix}", backend_environment)
        for name in ("worker", "notification-worker", "cleanup-worker"):
            self.assertFalse(any(
                key.startswith(("AI_API_", "ASSESSMENT_API_"))
                for key in services[name]["environment"]
            ))

    def test_docker_context_excludes_workstation_generated_and_secret_state(self):
        """Local ignored artifacts cannot alter or leak into a release image build."""

        ignored = {
            line.strip()
            for line in self.read(".dockerignore").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        required = {
            ".runtime/",
            "backend/tests/",
            "frontend/tests/",
            "frontend/.cache/",
            "scripts/tests/",
            "tools/demo-video/",
            "artifacts/aw-center-video/",
            ".env",
            ".env.*",
            "backend/.env*",
            "frontend/.env*",
            "backend/static/",
            "backend/staticfiles/",
            "frontend/test-results/",
            "frontend/playwright-report/",
            "release-metadata/",
            "image-build-metadata.json",
            "image-frontend-dist/",
        }

        self.assertTrue(required.issubset(ignored), required - ignored)

    def test_backend_image_builds_and_verifies_frontend_before_runtime(self):
        """The runtime image must contain a verified frontend without Node."""

        dockerfile = self.read("backend/Dockerfile")
        frontend_stage = dockerfile.index("FROM node:22-alpine@sha256:")
        runtime_stage = dockerfile.index("FROM python:3.11-slim@sha256:", frontend_stage)
        runtime_stage = dockerfile.index("FROM python:3.11-slim@sha256:", runtime_stage + 1)

        self.assertLess(frontend_stage, runtime_stage)
        self.assertIn("RUN npm ci", dockerfile[:runtime_stage])
        self.assertIn("COPY --from=frontend-build /frontend/dist /app/frontend-dist", dockerfile)
        self.assertIn("python manage.py collectstatic --clear --noinput", dockerfile)
        self.assertIn("python manage.py verify_frontend_artifact", dockerfile)
        self.assertIn("AWCENTER_DEPLOYMENT_MODE=container", dockerfile)
        self.assertIn("SECRET_KEY=\"$(python -c 'import secrets; print(secrets.token_urlsafe(64))')\"", dockerfile)
        self.assertNotRegex(
            dockerfile,
            r"(?m)^\s*(JIRA_URL|DOCPROOF_URL|TEAMCENTER_BASE_URL|NUMARATOR_BASE_URL|DOORS_EXECUTABLE|DOORS_DATABASE)=\S",
        )
        self.assertNotIn("/app/ai-models", dockerfile)
        self.assertIn("/app/document-templates", dockerfile)
        self.assertIn("chmod -R a-w /app", dockerfile)
        self.assertIn("USER 10001:10001", dockerfile)
        self.assertNotIn("chown -R awcenter:awcenter /app\n", dockerfile)
        self.assertNotIn("node:22", dockerfile[runtime_stage:])
        self.assertNotIn("build-essential", dockerfile[runtime_stage:])
        self.assertNotIn("pip install --upgrade pip", dockerfile)
        for line in dockerfile.splitlines():
            if line.startswith("FROM "):
                self.assertIn("@sha256:", line)

    def test_compose_uses_one_origin_without_masking_image_static_files(self):
        """Compose must expose Django's SPA and API through one service."""

        compose = yaml.safe_load(self.read("docker-compose.yml"))
        services = compose["services"]
        backend = services["backend"]

        self.assertNotIn("frontend", compose["services"])
        self.assertEqual(
            services["ingress"]["ports"],
            ["80:80", "443:443"],
        )
        self.assertNotIn("ports", backend)
        self.assertNotIn("build", backend)
        self.assertIn("AWCENTER_IMAGE", backend["image"])
        self.assertIn("immutable digest", backend["image"])
        self.assertNotIn("backend-static", compose["volumes"])
        self.assertNotIn("/app/static", " ".join(backend.get("volumes", [])))
        rendered = self.read("docker-compose.yml")
        self.assertIn("${SECRET_KEY:?", rendered)
        self.assertIn("${DATABASE_URL:?", rendered)
        self.assertNotIn("change-me-local-only", rendered)
        self.assertIn(
            "/etc/nginx/templates/default.conf.template:ro",
            " ".join(services["ingress"]["volumes"]),
        )
        self.assertNotIn("windows-bridge-ingress", services)
        for name in ("ingress", "database", "redis"):
            self.assertIn("@sha256:", services[name]["image"])
        for name in ("backend", "worker", "notification-worker", "cleanup-worker"):
            self.assertEqual(services[name]["user"], "10001:10001")
            self.assertEqual(services[name]["cap_drop"], ["ALL"])
            self.assertIn("no-new-privileges:true", services[name]["security_opt"])

    def test_compose_supervises_each_background_lifecycle_with_health(self):
        """Execution, notification, and retention responsibilities stay independent."""

        compose = yaml.safe_load(self.read("docker-compose.yml"))
        services = compose["services"]

        for name in ("worker", "notification-worker", "cleanup-worker"):
            service = services[name]
            self.assertEqual(service["restart"], "unless-stopped")
            self.assertIn("healthcheck", service)
            self.assertTrue(service["init"])
        self.assertIn("run_job_worker", services["worker"]["command"])
        self.assertIn(
            "run_notification_worker", services["notification-worker"]["command"]
        )
        self.assertIn("run_job_cleanup_worker", services["cleanup-worker"]["command"])
        self.assertIn("private-artifacts:/app/private_media", services["cleanup-worker"]["volumes"])
        self.assertIn("--heartbeat-file", services["notification-worker"]["command"])
        self.assertEqual(services["notification-worker"]["volumes"], [])
        self.assertNotIn(
            "TEAMCENTER_PASSWORD",
            services["cleanup-worker"]["environment"],
        )
        self.assertNotIn(
            "EMAIL_HOST_PASSWORD",
            services["worker"]["environment"],
        )
        self.assertNotIn(
            "EMAIL_HOST_PASSWORD",
            services["backend"]["environment"],
        )
        self.assertNotIn("NUMARATOR_API_KEY", services["backend"]["environment"])
        self.assertNotIn("NUMARATOR_API_KEY", services["worker"]["environment"])
        self.assertIn("INTEGRATION_CREDENTIAL_ENCRYPTION_KEY", services["backend"]["environment"])
        self.assertIn("INTEGRATION_CREDENTIAL_ENCRYPTION_KEY", services["worker"]["environment"])
        for role in ("notification-worker", "cleanup-worker"):
            self.assertNotIn("INTEGRATION_CREDENTIAL_ENCRYPTION_KEY", services[role]["environment"])
        for service_name in ("backend", "worker"):
            service = services[service_name]
            self.assertNotIn("JIRA_SESSION_ENCRYPTION_KEY", service["environment"])
            volumes = " ".join(service["volumes"])
            self.assertNotIn("/app/ai-models", volumes)
            self.assertIn("/app/document-templates:ro", volumes)
            self.assertNotIn("/app/models", volumes)
            self.assertNotIn("MODEL_RUNTIME_DIR", service["environment"])
            self.assertEqual(
                service["environment"]["CUSTOM_TEMPLATE_DIR"],
                "/app/document-templates",
            )
            self.assertNotIn("PROJECT_CONFIGURATION_FILE", service["environment"])
            self.assertEqual(
                service["environment"]["GOKBEY_DCC_POLICY_FILE"],
                "/app/document-templates/gokbey-dcc-policy.json",
            )
        for service_name in ("notification-worker", "cleanup-worker"):
            self.assertNotIn("GOKBEY_DCC_POLICY_FILE", services[service_name]["environment"])
            self.assertNotIn("PROJECT_CONFIGURATION_FILE", services[service_name]["environment"])
        self.assertEqual(services["backend"]["environment"]["DDF_ASSESSMENT_POLICY_FILE"],
                         "/app/document-templates/ddf-assessment-policy.json")
        for service_name in ("worker", "notification-worker", "cleanup-worker"):
            self.assertNotIn("DDF_ASSESSMENT_POLICY_FILE", services[service_name]["environment"])
        self.assertEqual(services["redis"]["user"], "redis")
        self.assertIn("requirepass %s", " ".join(services["redis"]["command"]))
        self.assertNotIn("--requirepass", services["redis"]["command"][-1])
        self.assertIn("unset REDIS_PASSWORD", services["redis"]["command"][-1])

    def test_windows_launcher_discovery_and_native_opt_in_gates(self):
        ci_steps = yaml.safe_load(self.read(".github/workflows/ci.yml"))["jobs"]["windows-native"]["steps"]
        self.assertTrue(any(
            step.get("run") == 'python -m unittest discover -s scripts/tests/launcher -t . -p "test_launcher*.py"'
            for step in ci_steps
        ))
        self.assertTrue(any(
            step.get("env", {}).get("AWCENTER_RUN_WINDOWS_INSTALL_SMOKE") == "1"
            and "scripts.tests.launcher.test_launcher_windows_smoke" in step.get("run", "")
            and "scripts.tests.launcher.test_launcher_bootstrap.NativeTrustChainSmokeTests" in step.get("run", "")
            for step in ci_steps
        ))
        manager = yaml.safe_load(self.read(".github/workflows/manager-windows.yml"))
        self.assertTrue(any(
            step.get("env", {}).get("AWCENTER_RUN_RUNTIME_PROBE_SMOKE") == "1"
            and "scripts.tests.launcher.test_launcher_runtime_validation" in step.get("run", "")
            for job in manager["jobs"].values() for step in job["steps"]
        ))

    def test_ci_browser_shards_and_backend_verify_one_release_build(self):
        jobs = yaml.safe_load(self.read(".github/workflows/ci.yml"))["jobs"]
        browser = jobs["browser"]
        shards = browser["strategy"]["matrix"]["shard"]
        self.assertFalse(browser["strategy"]["fail-fast"])
        self.assertGreater(len(shards), 1)
        self.assertEqual(shards, list(range(1, len(shards) + 1)))
        run = next(step for step in browser["steps"] if "npm run test:e2e" in step.get("run", ""))
        self.assertIn("--shard=${{ matrix.shard }}/" + str(len(shards)), run["run"])
        self.assertEqual(run["env"]["AWCENTER_TEST_BUILT_DIST"], "1")
        artifacts = {"frontend-dist", "frontend-checksums"}
        for name in ("frontend-build", "backend", "browser"):
            job = jobs[name]
            if name == "frontend-build":
                action = "actions/upload-artifact@"
            else:
                self.assertEqual(job["needs"], "frontend-build")
                action = "actions/download-artifact@"
                self.assertTrue(any("sha256sum --strict --quiet --check frontend.sha256" in step.get("run", "")
                                    for step in job["steps"]))
            self.assertTrue(artifacts.issubset({
                step["with"]["name"] for step in job["steps"] if step.get("uses", "").startswith(action)
            }))
        self.assertTrue({"backend", "frontend", "browser"}.issubset(jobs["container"]["needs"]))

    def test_manager_acceptance_requires_both_package_and_contracts(self):
        jobs = yaml.safe_load(self.read(".github/workflows/manager-windows.yml"))["jobs"]
        self.assertTrue({"windows-manager", "manager-contracts"}.issubset(jobs["native-acceptance"]["needs"]))
        self.assertNotIn("needs", jobs["manager-contracts"])
        self.assertNotIn("if", jobs["manager-contracts"])
        for name in ("windows-manager", "source-acceptance"):
            self.assertEqual(jobs[name]["needs"], "scope")
            self.assertEqual(jobs[name]["if"], "needs.scope.outputs.full == 'true'")

    def test_manager_release_and_runtime_cache_guards(self):
        workflow = yaml.safe_load(self.read(".github/workflows/manager-windows.yml"))
        events = workflow[True]  # PyYAML interprets the key "on" as a boolean.
        self.assertTrue(events["schedule"])
        self.assertIn("workflow_dispatch", events)
        self.assertIsNone(events["push"])  # Includes every tag, without a changed-file limit.
        self.assertIn("pull_request", events)
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        steps = workflow["jobs"]["windows-manager"]["steps"]
        cache = next(i for i, step in enumerate(steps) if step.get("uses", "").startswith("actions/cache@"))
        self.assertRegex(steps[cache]["uses"], r"^actions/cache@[0-9a-f]{40}$")
        self.assertIn("hashFiles('scripts/launcher/installation_catalog.json')", steps[cache]["with"]["key"])
        self.assertNotIn("restore-keys", steps[cache]["with"])
        verify = next(i for i, step in enumerate(steps) if "verify_runtime_payload" in step.get("run", ""))
        build = next(i for i, step in enumerate(steps) if "python scripts/build_manager.py" in step.get("run", ""))
        self.assertLess(cache, verify)
        self.assertLess(verify, build)
        self.assertNotIn("if", steps[verify])
        self.assertIn("--repository", steps[build]["run"])

    def test_container_canary_uses_a_process_local_mailbox(self):
        steps = yaml.safe_load(self.read(".github/workflows/ci.yml"))["jobs"]["container"]["steps"]
        smoke = next(step["run"] for step in steps if "AWCENTER_MAIL_TRANSPORT=django" in step.get("run", ""))
        self.assertNotIn("-e EMAIL_BACKEND=", smoke)
        self.assertIn('with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")', smoke)
        self.assertIn('call_command("run_release_smoke", stage="notification"', smoke)
        self.assertIn("len(mail.outbox) != 1", smoke)
        self.assertIn("mail.outbox[0].recipients() != [recipient]", smoke)

    def test_ci_uses_strict_read_only_and_container_quality_gates(self):
        """CI cannot mutate sources or bypass type and artifact checks."""

        workflow = self.read(".github/workflows/ci.yml")

        self.assertNotIn("npm run format\n", workflow)
        self.assertNotIn("--noCheck", workflow)
        for obsolete in ("MODEL_RUNTIME_DIR", "AI_MODEL_DIRECTORY", "ai-models"):
            self.assertNotIn(obsolete, workflow)
            self.assertNotIn(obsolete, self.read("docker-compose.yml"))
        self.assertGreaterEqual(workflow.count("npm ci"), 2)
        self.assertIn("npx playwright install --with-deps chromium", workflow)
        self.assertIn("npm run test:e2e", workflow)
        self.assertIn("makemigrations --check --dry-run", workflow)
        self.assertIn("python manage.py check_project_registry", workflow)
        self.assertNotIn("Project.objects.count() == 8", workflow)
        self.assertIn("python manage.py verify_frontend_artifact", workflow)
        self.assertIn("docker build", workflow)
        self.assertIn("docker run --rm", workflow)
        self.assertIn('python-version: "3.11"', workflow)
        self.assertEqual(self.read(".python-version").strip(), "3.11")
        for workflow_path in (".github/workflows/ci.yml", ".github/workflows/manager-windows.yml"):
            parsed = yaml.safe_load(self.read(workflow_path))
            versions = [
                str(step["with"]["python-version"])
                for job in parsed["jobs"].values() for step in job.get("steps", [])
                if "python-version" in step.get("with", {})
            ]
            self.assertTrue(versions, workflow_path)
            self.assertTrue(all(version == "3.11" or version.startswith("3.11.") for version in versions), versions)
        self.assertIn("runs-on: windows-latest", workflow)
        self.assertIn('AWCENTER_DEPLOYMENT_MODE = "windows-native"', workflow)
        self.assertIn('DATABASE_URL = "sqlite:///$databasePath"', workflow)
        self.assertIn("python backend/manage.py check --deploy --fail-level ERROR", workflow)
        self.assertIn("scripts.tests.launcher.test_launcher_jobs", workflow)
        self.assertIn("postgres:17-alpine", workflow)
        self.assertIn("redis:7-alpine", workflow)
        self.assertIn("build_release_metadata.py", workflow)
        self.assertIn("verify_release_image.py", workflow)
        self.assertIn('docker cp "$container_id:/app/frontend-dist/." -', workflow)
        self.assertIn("--no-same-owner --delay-directory-restore", workflow)
        self.assertNotIn("PROJECT_CONFIGURATION_FILE", workflow)
        self.assertIn("save_project(validate_data(", workflow)
        self.assertIn("deployment_preflight.py", workflow)
        self.assertIn("--release-manifest", workflow)
        self.assertIn("--image-verification", workflow)
        self.assertIn("--sbom=true", workflow)
        self.assertIn(
            "python -m unittest scripts.tests.launcher.test_launcher scripts.tests.launcher.test_launcher_jobs scripts.tests.release.test_release_metadata",
            workflow,
        )
        self.assertIn("not os.access('/app/manage.py', os.W_OK)", workflow)
        self.assertIn('JIRA_URL: ""', workflow)
        self.assertNotIn("JIRA_LEGACY_URL", workflow)
        self.assertNotIn("JIRA_BTB_URL", workflow)
        for line in workflow.splitlines():
            stripped = line.strip()
            if stripped.startswith("uses: actions/"):
                action = stripped.split("#", 1)[0].rstrip()
                self.assertRegex(action, r"@[0-9a-f]{40}$")

        launcher = self.read("launcher.py")
        self.assertNotIn('"typecheck:ci"', launcher)
        runtime = self.read("scripts/launcher/runtime.py")
        parser = self.read("scripts/launcher/parser.py")
        self.assertIn("def prod(", runtime)
        self.assertIn('"prod",', parser)
        self.assertIn('"awcenter.asgi:application"', runtime)
        self.assertIn('"--ssl-certfile"', runtime)

    def test_root_npm_manifest_is_dependency_free_strict_proxy(self):
        """Root npm commands cannot use stale dependencies or bypass frontend gates."""

        manifest = json.loads(self.read("package.json"))
        scripts = manifest["scripts"]

        self.assertTrue(manifest["private"])
        self.assertNotIn("dependencies", manifest)
        self.assertNotIn("devDependencies", manifest)
        self.assertNotIn("typecheck:ci", scripts)
        self.assertNotIn("deploy", scripts)
        self.assertTrue(all("--prefix frontend" in command for command in scripts.values()))

    def test_nginx_rejects_public_media_and_matches_backend_upload_ceiling(self):
        """The reverse proxy cannot expose media or reject backend-approved uploads early."""

        nginx = self.read("deploy/nginx/awcenter.conf")
        media_start = nginx.index("location ^~ /media/")
        media_end = nginx.index("location ^~ /internal/", media_start)
        media_block = nginx[media_start:media_end]

        self.assertIn("client_max_body_size 600m;", nginx)
        self.assertIn("return 404;", media_block)
        self.assertNotIn("proxy_pass", media_block)
        self.assertIn("listen 443 ssl", nginx)
        self.assertIn("listen 127.0.0.1:8080", nginx)
        self.assertIn("return 308 https://${AWCENTER_HOST}$request_uri;", nginx)
        self.assertIn('"$request_method $uri $server_protocol"', nginx)
        self.assertIn("access_log /var/log/nginx/access.log awcenter_safe;", nginx)
        self.assertNotIn("listen 8765;", nginx)
        self.assertFalse((REPOSITORY_ROOT / "deploy/nginx/windows-bridge.conf").exists())

    def read(self, relative_path):
        """Read one bounded repository deployment file."""

        return (REPOSITORY_ROOT / relative_path).read_text(encoding="utf-8")
