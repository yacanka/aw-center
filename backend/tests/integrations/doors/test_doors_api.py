import json
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZIP_DEFLATED, ZipFile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from jobs.models import Job, WorkerHeartbeat

from integrations.doors.builder_read import list_objects
from integrations.doors.builder_link import link_requirements
from integrations.doors.client import DoorsClient
from integrations.doors.config import DoorsClientConfig
from integrations.doors.escape import decode_field, dxl_quote
from integrations.doors.exceptions import DoorsConnectionError
from integrations.doors.transport import DoorsOleTransport, DxlExecution
from integrations.doors.serializers import ObjectCreateSerializer, ObjectUpdateSerializer
from integrations.doors.services import initialized_com


class DoorsClientFoundationTests(SimpleTestCase):
    """Verify safe DXL construction and line decoding."""

    def test_dxl_quote_escapes_code_breakout_characters(self):
        """Quotes, slashes, and newlines remain inside one DXL literal."""
        quoted = dxl_quote('Module"\nunsafe')

        self.assertEqual(quoted, '"Module\\"\\nunsafe"')

    def test_decode_field_restores_line_protocol_characters(self):
        """Escaped result fields round-trip tabs, newlines, and slashes."""
        decoded = decode_field(r"first\tsecond\nthird\\tail")

        self.assertEqual(decoded, "first\tsecond\nthird\\tail")

    def test_list_builder_applies_server_side_result_limit(self):
        """Generated DXL stops iterating at the validated result limit."""
        script = list_objects("/Project/Module", ["Object Text"], "entire", 25)

        self.assertIn("if (awc_count >= 25) break", script)
        self.assertIn('read("/Project/Module", false, true)', script)

    def test_linker_builder_escapes_input_and_preserves_direction(self):
        """The fixed Linker emits no caller-controlled DXL and edits only its source."""

        script = link_requirements(
            'Reference"\nunsafe',
            "/Project/Target",
            "/Project/Links",
            "PoC List",
            "Requirement",
            "PoC Info",
            2,
            -1,
            "ref2tar",
            True,
        )

        self.assertIn('string awc_ref_module_name = "Reference\\"\\nunsafe"', script)
        self.assertIn("awc_ref_module = edit", script)
        self.assertIn("Module awc_target_module = read", script)
        self.assertIn("awc_link_source -> awc_link_module_name -> awc_link_target", script)
        self.assertIn("save(awc_ref_module)", script)
        self.assertIn("Skip awc_groups = createString", script)
        self.assertIn("put(awc_requirements, identifier(awc_ref_object), awc_ref_object)", script)
        self.assertIn("AMBIGUOUS_TARGET", script)
        self.assertIn("if (null awc_key) continue", script)
        self.assertNotIn("yck.dxl", script)

    def test_linker_builder_reverses_source_without_changing_matching(self):
        """Target-to-reference mode edits and saves the target module only."""

        script = link_requirements(
            "/Project/Reference",
            "/Project/Target",
            "/Project/Links",
            "PoC List",
            "Requirement",
            "PoC Info",
            0,
            8,
            "tar2ref",
            True,
        )

        self.assertIn("Module awc_ref_module = read", script)
        self.assertIn("awc_target_module = edit", script)
        self.assertIn("Object awc_link_source = awc_matched_target", script)
        self.assertIn("Object awc_link_target = awc_group_object", script)
        self.assertIn("save(awc_target_module)", script)

    def test_linker_client_returns_grouped_preview_and_summary(self):
        """Line-oriented DXL output becomes the typed result consumed by the page."""

        transport = Mock()
        transport.run_dxl.return_value = DxlExecution(
            "AW_DOORS_OK|result",
            (
                "GROUP\tPoC-1\tREQ-1",
                "GROUP\tPoC-1\tREQ-2",
                "TARGET\tPoC-1",
                "GROUP\tPoC-2\tREQ-3",
                "MISSING\tPoC-2",
                "SUMMARY\t3\t2\t3\t1\t1\t0\t0",
                "OK\tREQUIREMENT_LINKER_DONE",
            ),
        )
        client = DoorsClient(DoorsClientConfig("doors.exe"), transport=transport)
        values = {
            "ref_module_name": "/Project/Reference",
            "target_module_name": "/Project/Target",
            "link_module_name": "/Project/Links",
            "ref_attr_poc": "PoC List",
            "ref_attr_req": "Requirement",
            "target_attr_poc": "PoC Info",
            "start_index": 0,
            "text_length": -1,
            "direction": "ref2tar",
            "activeness": False,
        }

        result = client.link_requirements(values)

        self.assertEqual(result["summary"]["candidates"], 3)
        self.assertEqual(result["groups"][0]["requirements"], ["REQ-1", "REQ-2"])
        self.assertTrue(result["groups"][0]["target_found"])
        self.assertEqual(result["missing_targets"], ["PoC-2"])

    def test_start_command_uses_argument_list_for_database(self):
        """Optional database selection never passes through a shell string."""
        config = DoorsClientConfig(r"C:\IBM\DOORS\doors.exe", database="36677@doors.example")

        command = DoorsOleTransport(config).start_command()

        self.assertEqual(command, [r"C:\IBM\DOORS\doors.exe", "-d", "36677@doors.example"])

    @override_settings(AW_USERNAME="unused", AW_PASSWORD="unused")
    def test_start_command_uses_existing_login_policy_without_configured_credentials(self):
        """Empty dedicated credentials leave authentication to the desktop policy."""

        command = DoorsOleTransport(DoorsClientConfig("doors.exe")).start_command()

        self.assertEqual(command, ["doors.exe"])
        self.assertNotIn("-u", command)
        self.assertNotIn("-P", command)

    def test_process_inspection_matches_configured_executable_name(self):
        """Process inspection identifies the configured DOORS executable."""
        transport = DoorsOleTransport(DoorsClientConfig("doors.exe"))
        inspector = Mock()
        inspector.ProcessIdToSessionId.return_value = 7
        inspector.WTSEnumerateProcesses.return_value = ((7, 42, "DOORS.EXE", None),)

        with patch.object(transport, "load_process_inspector", return_value=inspector):
            is_running = transport.is_client_running()

        self.assertTrue(is_running)

    def test_running_client_is_not_started_again_when_ole_is_not_ready(self):
        """An existing process blocks auto-start while its OLE object initializes."""
        transport = DoorsOleTransport(
            DoorsClientConfig(r"C:\IBM\DOORS\doors.exe", auto_start_client=True)
        )
        automation = Mock()
        with (
            patch.object(transport, "load_automation", return_value=automation),
            patch.object(transport, "is_client_running", return_value=True),
            patch.object(
                transport,
                "wait_for_application",
                side_effect=DoorsConnectionError("not ready"),
            ),
            patch.object(transport, "start_client") as start_client,
        ):
            transport.start_if_missing()
            with self.assertRaises(DoorsConnectionError):
                transport.connect()
        start_client.assert_not_called()

    def test_absent_client_can_still_be_started_when_enabled(self):
        """Auto-start remains available when no DOORS process exists."""
        config = DoorsClientConfig(r"C:\IBM\DOORS\doors.exe", auto_start_client=True)
        transport = DoorsOleTransport(config)
        with (
            patch.object(transport, "is_client_running", return_value=False),
            patch.object(transport, "start_client") as start_client,
        ):
            transport.start_if_missing()

        start_client.assert_called_once_with()

    def test_update_serializer_rejects_nested_attribute_values(self):
        """Nested data cannot be stringified into unexpected DXL assignments."""
        serializer = ObjectUpdateSerializer(
            data={
                "module_path": "/Project/Module",
                "absolute_number": 1,
                "attributes": {"Object Text": {"nested": True}},
            }
        )

        self.assertFalse(serializer.is_valid())

    def test_create_serializer_requires_relative_object(self):
        """Relative insertion modes require an absolute object number."""
        serializer = ObjectCreateSerializer(
            data={
                "module_path": "/Project/Module",
                "position": "after",
                "attributes": {"Object Text": "New"},
            }
        )

        self.assertFalse(serializer.is_valid())

    @patch("integrations.doors.services.sys.platform", "linux")
    def test_com_initialization_fails_closed_outside_windows(self):
        """Non-Windows workers cannot attempt platform-specific OLE imports."""
        with self.assertRaises(DoorsConnectionError):
            with initialized_com():
                pass


@override_settings(
    DOORS_EXECUTABLE=r"C:\IBM\DOORS\doors.exe",
    DOORS_DATABASE="36677@doors.example",
    DOORS_OLE_PROG_ID="DOORS.Application",
    DOORS_PREFER_ACTIVE_INSTANCE=True,
    DOORS_AUTO_START_CLIENT=False,
    DOORS_STARTUP_TIMEOUT_SECONDS=30.0,
    DOORS_RUN_TIMEOUT_SECONDS=120.0,
)
class DoorsApiTests(TestCase):
    """Verify durable DOORS API authorization, availability, and ownership."""

    @patch("integrations.doors.api_views.integration_status")
    def test_baseline_and_search_reads_require_session_csrf_and_distinct_job_inputs(self, status):
        status.return_value = self.bridge_state(available=True)
        for route, extra in (
            ("doors_baseline_list_job", {}),
            ("doors_baseline_compare_job", {"from_baseline": "1.0", "to_baseline": "2.0"}),
            ("doors_object_search_job", {"query": "text"}),
        ):
            with self.subTest(route=route):
                url = reverse(route)
                values = {"module_path": "/P/M", **extra}
                session = APIClient(enforce_csrf_checks=True)
                self.assertIn(session.post(url, values, format="json").status_code, (401, 403))
                session.force_login(self.user)
                self.assertEqual(session.post(url, values, format="json").status_code, 403)
                self.assertEqual(self.client.post(url, values, format="json").status_code, 400)
                first = self.client.post(url, values, format="json", HTTP_IDEMPOTENCY_KEY=route)
                self.assertEqual(first.status_code, 201)
                replay = self.client.post(url, values, format="json", HTTP_IDEMPOTENCY_KEY=route)
                self.assertEqual(replay.data["id"], first.data["id"])
                conflict = self.client.post(
                    url, {**values, "module_path": "/P/Other"}, format="json", HTTP_IDEMPOTENCY_KEY=route,
                )
                self.assertEqual(conflict.status_code, 409)
                job = Job.objects.get(pk=first.data["id"])
                self.assertEqual(job.kind, "doors.run_dxl")
                self.assertFalse(job.reconcile_on_lease_loss)

    @patch("integrations.doors.api_views.integration_status")
    def test_attribute_job_is_idempotent_read_only_and_owner_scoped(self, status):
        status.return_value = self.bridge_state(available=True)
        url = "/api/integrations/doors/module-attributes-jobs/"
        response = self.client.post(
            url, {"module_path": "/P/M"}, format="json",
            HTTP_IDEMPOTENCY_KEY="attributes-1",
        )
        self.assertEqual(response.status_code, 201)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.kind, "doors.run_dxl")
        self.assertFalse(job.reconcile_on_lease_loss)
        with job.input_file.open("rb") as artifact:
            self.assertEqual(
                json.load(artifact), {"operation": "list_attributes", "module_path": "/P/M"}
            )
        replay = self.client.post(
            url, {"module_path": "/P/M"}, format="json",
            HTTP_IDEMPOTENCY_KEY="attributes-1",
        )
        self.assertEqual(replay.data["id"], response.data["id"])
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(f"/api/jobs/{job.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/jobs/{job.pk}/download/").status_code, 404)

    @patch("integrations.doors.api_views.integration_status")
    def test_attribute_job_validates_input_and_worker_and_requires_csrf(self, status):
        url = "/api/integrations/doors/module-attributes-jobs/"
        session = APIClient(enforce_csrf_checks=True)
        self.assertIn(session.post(url, {}).status_code, (401, 403))
        session.force_login(self.user)
        self.assertEqual(session.post(url, {"module_path": "/P/M"}).status_code, 403)
        status.return_value = self.bridge_state(available=True)
        for payload in ({"module_path": ""}, {"module_path": "/P/M", "script": "unexpected"}):
            self.assertEqual(self.client.post(url, payload, format="json").status_code, 400)
        self.assertEqual(
            self.client.post(url, {"module_path": "/P/M"}, format="json").data["code"],
            "IDEMPOTENCY_KEY_REQUIRED",
        )
        status.return_value = self.bridge_state(available=False)
        response = self.client.post(
            url, {"module_path": "/P/M"}, format="json",
            HTTP_IDEMPOTENCY_KEY="attributes-unavailable",
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["code"], "DOORS_WORKER_UNAVAILABLE")
        self.assertFalse(Job.objects.exists())

    def setUp(self):
        """Create authenticated callers and isolated private artifact storage."""

        self.media_directory = Path(tempfile.mkdtemp())
        self.settings_override = override_settings(
            MEDIA_ROOT=self.media_directory / "public",
            PRIVATE_MEDIA_ROOT=self.media_directory / "private",
        )
        self.settings_override.enable()
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="doors-user")
        self.other_user = get_user_model().objects.create_user(username="doors-other")
        self.admin = get_user_model().objects.create_superuser(username="doors-admin")
        self.client.force_authenticate(self.user)

    def tearDown(self):
        """Remove isolated job artifacts."""

        self.settings_override.disable()
        shutil.rmtree(self.media_directory, ignore_errors=True)

    @patch("integrations.doors.api_views.integration_status")
    def test_status_never_returns_database_or_credentials(self, bridge_status):
        """DOORS readiness output contains only non-secret worker state."""

        bridge_status.return_value = self.bridge_state(available=True)

        response = self.client.get(reverse("doors_status"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "configured": True,
                "available": True,
                "active_workers": 1,
                "transport": "windows-worker",
            },
        )
        self.assertNotIn("database", response.data)
        self.assertNotIn("password", response.data)

    @override_settings(
        JOB_WORKER_STALE_SECONDS=10,
    )
    @patch("integrations.doors.services.sys.platform", "win32")
    def test_status_accepts_a_live_windows_worker(self):
        WorkerHeartbeat.objects.create(worker_id="doors-worker:production")

        response = self.client.get(reverse("doors_status"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "configured": True,
                "available": True,
                "active_workers": 1,
                "transport": "windows-worker",
            },
        )

    @override_settings(DOORS_EXECUTABLE="", DOORS_DATABASE="")
    @patch("integrations.doors.services.sys.platform", "win32")
    def test_unconfigured_integration_stays_unavailable_when_worker_is_live(self):
        """A live worker cannot bypass the DOORS target requirement."""
        WorkerHeartbeat.objects.create(worker_id="doors-worker:production")

        status_response = self.client.get(reverse("doors_status"))
        create_response = self.enqueue_module("doors-disabled-1")

        self.assertEqual(status_response.status_code, 200)
        self.assertFalse(status_response.data["configured"])
        self.assertFalse(status_response.data["available"])
        self.assertEqual(status_response.data["active_workers"], 0)
        self.assertEqual(create_response.status_code, 503)
        self.assertEqual(create_response.data["code"], "DOORS_WORKER_UNAVAILABLE")
        self.assertFalse(Job.objects.exists())

    @patch("integrations.doors.api_views.integration_status")
    def test_module_check_creates_credential_free_private_job(self, bridge_status):
        """HTTP serializes an allowlisted operation and never invokes COM."""

        bridge_status.return_value = self.bridge_state(available=True)

        with patch("integrations.doors.services.execute_with_client") as execute_client:
            response = self.enqueue_module("doors-module-1")

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get()
        self.assertEqual(job.owner, self.user)
        self.assertEqual(job.kind, "doors.run_dxl")
        self.assertIn(f"jobs/{self.user.pk}/{job.pk}/", job.input_file.name)
        with job.input_file.open("rb") as artifact:
            payload = json.load(artifact)
        self.assertEqual(
            payload,
            {"module_path": "/Project/Module", "operation": "check_module"},
        )
        self.assertNotRegex(json.dumps(payload), r"password|credential|username|token")
        execute_client.assert_not_called()

    @patch("integrations.doors.api_views.integration_status")
    def test_read_routes_persist_only_their_allowlisted_operation(self, bridge_status):
        """Each read route emits its fixed operation rather than caller-selected DXL."""

        bridge_status.return_value = self.bridge_state(available=True)
        cases = [
            (
                "doors_module_export_job",
                {"module_path": "/Project/Module", "limit": 10000},
                "export_module",
            ),
            (
                "doors_object_list_job",
                {
                    "module_path": "/Project/Module",
                    "attributes": ["Object Text"],
                    "loop": "entire",
                    "limit": 25,
                },
                "list_objects",
            ),
            (
                "doors_object_detail_job",
                {"module_path": "/Project/Module", "absolute_number": 42},
                "get_object",
            ),
            (
                "doors_discipline_check_job",
                {"module_path": "/Project/Module"},
                "check_applicable_disciplines",
            ),
        ]

        for index, (route, payload, operation) in enumerate(cases, start=1):
            with self.subTest(route=route):
                response = self.client.post(
                    reverse(route),
                    payload,
                    format="json",
                    HTTP_IDEMPOTENCY_KEY=f"doors-read-{index}",
                )
                self.assertEqual(response.status_code, 201)
                job = Job.objects.get(pk=response.data["id"])
                with job.input_file.open("rb") as artifact:
                    stored = json.load(artifact)
                self.assertEqual(stored.pop("operation"), operation)
                self.assertNotRegex(json.dumps(stored), r"password|credential|username|token")

    @patch("integrations.doors.api_views.integration_status")
    def test_idempotent_replay_is_owner_scoped(self, bridge_status):
        """Exact retries replay per owner while another owner gets a new job."""

        bridge_status.return_value = self.bridge_state(available=True)

        first = self.enqueue_module("doors-replay-1")
        replay = self.enqueue_module("doors-replay-1")
        first_job = Job.objects.get(owner=self.user)
        self.client.force_authenticate(self.other_user)
        other = self.enqueue_module("doors-replay-1")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay["Idempotency-Replayed"], "true")
        self.assertEqual(first.data["id"], replay.data["id"])
        self.assertEqual(other.status_code, 201)
        self.assertEqual(Job.objects.count(), 2)
        detail = self.client.get(reverse("job_detail", args=[first_job.id]))
        self.assertEqual(detail.status_code, 404)

    @patch("integrations.doors.api_views.integration_status")
    def test_idempotency_key_cannot_be_reused_for_different_input(self, bridge_status):
        """One owner cannot alias two different operations to the same request key."""

        bridge_status.return_value = self.bridge_state(available=True)
        self.enqueue_module("doors-conflict-1")

        response = self.client.post(
            reverse("doors_module_check_job"),
            {"module_path": "/Project/Other"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="doors-conflict-1",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "IDEMPOTENCY_CONFLICT")
        self.assertEqual(Job.objects.count(), 1)

    @patch("integrations.doors.api_views.integration_status")
    def test_enqueue_requires_live_runner_and_idempotency_key(self, bridge_status):
        """No unclaimable job or keyless external operation enters the queue."""

        bridge_status.return_value = self.bridge_state(available=False)
        unavailable = self.enqueue_module("doors-unavailable-1")
        bridge_status.return_value = self.bridge_state(available=True)
        keyless = self.client.post(
            reverse("doors_module_check_job"),
            {"module_path": "/Project/Module"},
            format="json",
        )

        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(unavailable.data["code"], "DOORS_WORKER_UNAVAILABLE")
        self.assertEqual(keyless.status_code, 400)
        self.assertEqual(keyless.data["code"], "IDEMPOTENCY_KEY_REQUIRED")
        self.assertFalse(Job.objects.exists())

    @patch("integrations.doors.api_views.integration_status")
    def test_enqueue_rejects_unknown_credential_fields(self, bridge_status):
        """Credentials cannot be silently accepted or persisted with an operation."""

        bridge_status.return_value = self.bridge_state(available=True)

        response = self.client.post(
            reverse("doors_module_check_job"),
            {"module_path": "/Project/Module", "password": "not-accepted"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="doors-unknown-1",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "VALIDATION_ERROR")
        self.assertNotIn("not-accepted", json.dumps(response.data))
        self.assertFalse(Job.objects.exists())

    @override_settings(JOB_JSON_MAX_INPUT_BYTES=16)
    @patch("integrations.doors.api_views.integration_status")
    def test_enqueue_rejects_artifacts_the_runner_cannot_claim(self, bridge_status):
        """The HTTP boundary and DOORS worker enforce the same payload limit."""

        bridge_status.return_value = self.bridge_state(available=True)

        response = self.enqueue_module("doors-size-limit-1")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOORS_OPERATION_PAYLOAD_LIMIT")
        self.assertFalse(Job.objects.exists())

    def test_object_update_requires_administrator(self):
        """A normal authenticated user cannot mutate DOORS objects."""

        response = self.client.post(
            reverse("doors_object_update_job"),
            {
                "module_path": "/Project/Module",
                "absolute_number": 42,
                "attributes": {"Status": "Approved"},
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="doors-update-1",
        )

        self.assertEqual(response.status_code, 403)

    @patch("integrations.doors.api_views.integration_status")
    def test_administrator_can_queue_validated_object_update(self, bridge_status):
        """An administrator mutation becomes a durable operation-specific job."""

        bridge_status.return_value = self.bridge_state(available=True)
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            reverse("doors_object_update_job"),
            {
                "module_path": "/Project/Module",
                "absolute_number": 42,
                "attributes": {"Status": "Approved"},
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="doors-update-2",
        )

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get()
        self.assertEqual(job.kind, "doors.update_object")
        with job.input_file.open("rb") as artifact:
            payload = json.load(artifact)
        self.assertEqual(payload["absolute_number"], 42)
        self.assertNotIn("operation", payload)

    @patch("integrations.doors.api_views.integration_status")
    def test_administrator_can_queue_validated_object_create(self, bridge_status):
        """Object creation is an explicit durable write with scalar-only input."""

        bridge_status.return_value = self.bridge_state(available=True)
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            reverse("doors_object_create_job"),
            {
                "module_path": "/Project/Module",
                "position": "after",
                "relative_absolute_number": 42,
                "attributes": {"Object Heading": "New requirement"},
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="doors-create-1",
        )

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get()
        self.assertEqual(job.kind, "doors.create_object")
        with job.input_file.open("rb") as artifact:
            payload = json.load(artifact)
        self.assertEqual(payload["relative_absolute_number"], 42)
        self.assertNotIn("operation", payload)

    @patch("integrations.doors.api_views.integration_status")
    def test_authenticated_user_can_queue_link_preview(self, bridge_status):
        """Show mode remains available without granting an external write."""

        bridge_status.return_value = self.bridge_state(available=True)
        response = self.enqueue_linker("doors-link-preview-1", activeness=False)

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get()
        self.assertEqual(job.kind, "doors.link_requirements")
        self.assertFalse(job.reconcile_on_lease_loss)
        with job.input_file.open("rb") as artifact:
            payload = json.load(artifact)
        self.assertFalse(payload["activeness"])
        self.assertEqual(payload["direction"], "ref2tar")
        self.assertNotRegex(json.dumps(payload), r"password|credential|username|token")

    def test_link_creation_requires_administrator(self):
        """A regular authenticated user cannot queue the DOORS write mode."""

        response = self.enqueue_linker("doors-link-denied-1", activeness=True)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "DOORS_LINK_PERMISSION_REQUIRED")
        self.assertFalse(Job.objects.exists())

    @patch("integrations.doors.api_views.integration_status")
    def test_administrator_can_queue_fenced_link_creation(self, bridge_status):
        """Link mode is durable and reconciles an uncertain Windows outcome."""

        bridge_status.return_value = self.bridge_state(available=True)
        self.client.force_authenticate(self.admin)
        response = self.enqueue_linker("doors-link-active-1", activeness=True)

        self.assertEqual(response.status_code, 201)
        job = Job.objects.get()
        self.assertTrue(job.reconcile_on_lease_loss)
        self.assertEqual(job.kind, "doors.link_requirements")

    def test_legacy_synchronous_routes_are_absent(self):
        """No browser route can directly invoke COM or arbitrary DXL."""

        paths = [
            "/api/integrations/doors/run_dxl/",
            "/api/integrations/doors/application-result/probe/",
            "/api/integrations/doors/modules/check/",
            "/api/integrations/doors/objects/",
            "/api/integrations/doors/objects/detail/",
            "/api/integrations/doors/objects/update/",
            "/api/integrations/doors/objects/create/",
            "/api/integrations/doors/checklist/check_applicable_disciplines/",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, {}, format="json").status_code, 404)

    def test_script_generator_returns_escaped_canonical_json(self):
        """Workbook data and attribute names remain inside escaped DXL literals."""

        workbook = self.workbook_upload(
            ["Search Key", "Source Text"],
            [['REQ-"1"\nunsafe', 'value"; delete all']],
        )
        response = self.client.post(
            reverse("script"),
            {
                "file": workbook,
                "json": json.dumps(
                    [
                        {"excel": "Search Key", "doors": 'Identifier"', "search": True},
                        {"excel": "Source Text", "doors": "Object Text", "search": False},
                    ]
                ),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"script", "row_count", "mapping_count"})
        self.assertEqual(response.data["row_count"], 1)
        self.assertEqual(response.data["mapping_count"], 2)
        self.assertIn(r'"Identifier\""', response.data["script"])
        self.assertIn(r'"REQ-\"1\"\nunsafe"', response.data["script"])
        self.assertIn(r'"value\"; delete all"', response.data["script"])
        self.assertNotIn("yck.dxl", response.data["script"])
        self.assertIn("bool awc_matches(", response.data["script"])
        self.assertIn("bool SetObjectAttribute(", response.data["script"])

    def test_script_generator_validates_match_modes_and_read_only_targets(self):
        for target, mode, search, match_mode, expected in (
            ("Object Text", "update", False, "contains", 200),
            ("Object Text", "update", False, "regex", 400),
            ("object number", "update", True, "contains", 200),
            ("Object Number", "update", False, "exact", 400),
            ("Absolute Number", "create", True, "exact", 400),
        ):
            with self.subTest(target=target, mode=mode, match_mode=match_mode):
                response = self.client.post(reverse("script"), {
                    "file": self.workbook_upload(["Key", "Value"], [["REQ-1", "1"]]),
                    "mode": mode,
                    "json": json.dumps([
                        {"excel": "Key", "doors": "Identifier", "search": True},
                        {"excel": "Value", "doors": target, "search": search,
                         "match_mode": match_mode},
                    ]),
                }, format="multipart")
                self.assertEqual(response.status_code, expected, response.data)
                if expected == 400:
                    self.assertIn("code", response.data)
                elif target == "object number":
                    self.assertIn('awc_attribute_matches(candidate, "Object Number"', response.data["script"])

    def test_script_generator_rejects_ambiguous_or_missing_mappings(self):
        """At least one unique key must resolve to a workbook column."""

        no_search = self.client.post(
            reverse("script"),
            {
                "file": self.workbook_upload(["Key"], [["REQ-1"]]),
                "json": json.dumps(
                    [{"excel": "Key", "doors": "Identifier", "search": False}]
                ),
            },
            format="multipart",
        )
        missing_header = self.client.post(
            reverse("script"),
            {
                "file": self.workbook_upload(["Key"], [["REQ-1"]]),
                "json": json.dumps(
                    [{"excel": "Missing", "doors": "Identifier", "search": True}]
                ),
            },
            format="multipart",
        )

        self.assertEqual(no_search.status_code, 400)
        self.assertEqual(no_search.data["code"], "VALIDATION_ERROR")
        self.assertEqual(missing_header.status_code, 400)
        self.assertEqual(missing_header.data["code"], "DOORS_SCRIPT_MAPPING_INVALID")
        self.assertNotIn("Missing", missing_header.data["detail"])

    def test_only_create_accepts_mappings_without_unique_attributes(self):
        for mode, expected in (("create", 200), ("update", 400)):
            with self.subTest(mode=mode):
                response = self.client.post(
                    reverse("script"),
                    {
                        "file": self.workbook_upload(["Text"], [["New text"]]),
                        "json": json.dumps([{"excel": "Text", "doors": "Object Text"}]),
                        "mode": mode,
                    },
                    format="multipart",
                )
                self.assertEqual(response.status_code, expected, response.data)
                if mode == "create":
                    self.assertIn("pragma runLim, 0", response.data["script"])
                    self.assertIn("Object awc_tail = awc_find_tail(refModule)", response.data["script"])
                    self.assertNotIn("awc_matches", response.data["script"])
                else:
                    self.assertEqual(response.data["code"], "VALIDATION_ERROR")

    def test_script_generator_accepts_composite_keys_in_both_modes(self):
        """Both operation modes accept multiple unique attribute mappings."""

        mappings = [
            {"excel": "Key", "doors": "Identifier", "search": True},
            {"excel": "Group", "doors": "Group", "search": True},
            {"excel": "Text", "doors": "Object Text", "search": False},
        ]
        for mode in ("update", "create"):
            with self.subTest(mode=mode):
                response = self.client.post(
                    reverse("script"),
                    {
                        "file": self.workbook_upload(
                            ["Key", "Group", "Text"], [["REQ-1", "A", "New text"]]
                        ),
                        "json": json.dumps(mappings),
                        "mode": mode,
                    },
                    format="multipart",
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["mapping_count"], 3)
                self.assertEqual(response.data["row_count"], 1)
                self.assertEqual("create after" in response.data["script"], mode == "create")

    def test_script_generator_rejects_invalid_modes(self):
        """Unknown operations never silently fall back to update."""

        response = self.client.post(
            reverse("script"),
            {
                "file": self.workbook_upload(["Key"], [["REQ-1"]]),
                "json": json.dumps(
                    [{"excel": "Key", "doors": "Identifier", "search": True}]
                ),
                "mode": "upsert",
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "VALIDATION_ERROR")

    def test_script_generation_still_requires_session_and_csrf(self):
        """Adding create mode does not expose anonymous or CSRF-free generation."""

        client = APIClient(enforce_csrf_checks=True)
        self.assertIn(client.post(reverse("script"), {}).status_code, (401, 403))
        client.force_login(self.user)
        response = client.post(
            reverse("script"),
            {
                "file": self.workbook_upload(["Key"], [["REQ-1"]]),
                "json": json.dumps(
                    [{"excel": "Key", "doors": "Identifier", "search": True}]
                ),
                "mode": "create",
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 403)

    def test_script_generator_sanitizes_workbook_parser_failures(self):
        """Malformed OOXML internals never reach the API response."""

        archive = BytesIO()
        with ZipFile(archive, "w", ZIP_DEFLATED) as workbook:
            workbook.writestr("xl/workbook.xml", "<sensitive-parser-input")
        upload = SimpleUploadedFile(
            "malformed.xlsx",
            archive.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        response = self.client.post(
            reverse("script"),
            {
                "file": upload,
                "json": json.dumps(
                    [{"excel": "Key", "doors": "Identifier", "search": True}]
                ),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOORS_WORKBOOK_INVALID")
        self.assertNotIn("sensitive-parser-input", json.dumps(response.data))

    @patch("integrations.doors.views.MAX_SCRIPT_SOURCE_BYTES", 3)
    def test_script_generator_enforces_source_size_before_rendering(self):
        """Large selected cell content is rejected before a large script is built."""

        response = self.client.post(
            reverse("script"),
            {
                "file": self.workbook_upload(["Key"], [["REQ-1"]]),
                "json": json.dumps(
                    [{"excel": "Key", "doors": "Identifier", "search": True}]
                ),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "DOORS_SCRIPT_SIZE_LIMIT")

    @patch("integrations.doors.api_views.integration_status")
    def test_quality_job_is_read_only_idempotent_and_owner_scoped(self, status):
        status.return_value = self.bridge_state(available=True)
        url = reverse("doors_module_quality_job")
        values = {"module_path": "/Project/Module"}
        response = self.client.post(url, values, format="json", HTTP_IDEMPOTENCY_KEY="quality-1")
        self.assertEqual(response.status_code, 201)
        job = Job.objects.get(pk=response.data["id"])
        self.assertEqual(job.kind, "doors.check_module_quality")
        self.assertFalse(job.reconcile_on_lease_loss)
        from automations.catalog import executor_metadata
        self.assertEqual(executor_metadata(job.kind).queue, "doors")
        with job.input_file.open("rb") as artifact:
            self.assertEqual(json.load(artifact), values)
        replay = self.client.post(url, values, format="json", HTTP_IDEMPOTENCY_KEY="quality-1")
        self.assertEqual(str(replay.data["id"]), str(job.pk))
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(f"/api/jobs/{job.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/jobs/{job.pk}/download/").status_code, 404)

    @patch("integrations.doors.api_views.integration_status")
    def test_quality_endpoint_rejects_unknown_fields_and_requires_session_csrf(self, status):
        status.return_value = self.bridge_state(available=True)
        url = reverse("doors_module_quality_job")
        response = self.client.post(url, {"module_path": "/P/M", "script": "unexpected"},
                                    format="json", HTTP_IDEMPOTENCY_KEY="quality-invalid")
        self.assertEqual(response.status_code, 400)
        session = APIClient(enforce_csrf_checks=True)
        self.assertIn(session.post(url, {"module_path": "/P/M"}).status_code, (401, 403))
        session.force_login(self.user)
        self.assertEqual(session.post(url, {"module_path": "/P/M"},
                                      HTTP_IDEMPOTENCY_KEY="quality-csrf").status_code, 403)
        self.assertFalse(Job.objects.exists())

    @patch("integrations.doors.worker_tasks.execute_with_client")
    @patch("integrations.doors.api_views.integration_status")
    def test_quality_worker_persists_fenced_steps_and_a_private_report(self, status, execute):
        from integrations.doors.job_executor import execute_doors_job
        from tests.integrations.doors.test_doors_quality import snapshot
        from jobs.execution import bind_execution
        from jobs.worker import claim_next_job
        from jobs.artifacts import remove_temporary_artifact
        from jobs.contracts import JobLeaseLost

        status.return_value = self.bridge_state(available=True)
        response = self.client.post(reverse("doors_module_quality_job"),
                                    {"module_path": "/Project/Module"}, format="json",
                                    HTTP_IDEMPOTENCY_KEY="quality-progress")
        self.assertEqual(response.status_code, 201)
        client = Mock()
        client.export_module.return_value = snapshot([("27", "A"), ("27", "B")])
        execute.side_effect = lambda operation: operation(client)
        claimed = claim_next_job("quality-worker", ("doors.check_module_quality",))
        with bind_execution(claimed):
            result = execute_doors_job(claimed)
        try:
            report = json.loads(result.path.read_text())
            self.assertEqual(report["summary"]["conflicting_chapters"], 1)
            self.assertEqual(list(claimed.events.filter(progress__gt=0).values_list("progress", flat=True)),
                             [10, 45, 55, 80, 95])
            response = self.client.get(f"/api/jobs/{claimed.pk}/")
            self.assertEqual(response.data["progress"], 95)
            self.assertTrue(any("Step 4/5" in event["message"] for event in response.data["events"]))
            self.assertNotIn("/Project/Module", str(response.data["events"]))
        finally:
            remove_temporary_artifact(result.path)
        execute.reset_mock()
        with self.assertRaises(JobLeaseLost):
            execute_doors_job(claimed)
        execute.assert_not_called()

    def enqueue_module(self, key):
        """Queue the canonical module-check request."""

        return self.client.post(
            reverse("doors_module_check_job"),
            {"module_path": "/Project/Module"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def enqueue_linker(self, key, *, activeness):
        """Queue the canonical Requirement PoC Linker request."""

        return self.client.post(
            reverse("doors_requirement_link_job"),
            {
                "ref_module_name": "/Project/Reference",
                "target_module_name": "/Project/Target",
                "link_module_name": "/Project/Links",
                "ref_attr_poc": "PoC List",
                "ref_attr_req": "Requirement",
                "target_attr_poc": "PoC Info",
                "start_index": 0,
                "text_length": -1,
                "direction": "ref2tar",
                "activeness": activeness,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    @staticmethod
    def bridge_state(available):
        """Return a complete non-secret worker state fixture."""

        return {
            "configured": True,
            "available": available,
            "active_workers": 1 if available else 0,
            "transport": "windows-worker",
        }

    @staticmethod
    def workbook_upload(headers, rows):
        """Build a signature-valid in-memory OOXML workbook."""

        from openpyxl import Workbook

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(headers)
        for row in rows:
            worksheet.append(row)
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        return SimpleUploadedFile(
            "doors-input.xlsx",
            output.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
