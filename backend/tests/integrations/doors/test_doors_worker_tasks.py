"""Tests for DB-independent DOORS worker task adapters."""

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from integrations.doors.worker_tasks import (
    WorkerTaskPayloadError,
    create_object,
    execute_dxl,
    link_requirements,
    update_object,
)
from integrations.doors.job_executor import execute_doors_job
from integrations.doors.exceptions import DoorsOperationError
from integrations.doors.models import DoorsObjectPage
from jobs.contracts import JobExecutionFailure, JobExecutionUncertain


class DoorsWorkerTaskTests(SimpleTestCase):
    """Verify artifact-only payloads delegate to allowlisted client methods."""

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_returns_only_module_attribute_names(self, execute):
        client = Mock()
        client.list_attributes.return_value = ["Object Text", "Identifier"]
        execute.side_effect = lambda operation: operation(client)
        metadata, output = self.run_task(
            execute_dxl, {"operation": "list_attributes", "module_path": "/P/M"}
        )
        payload = json.loads(output.read_text())
        self.assertEqual(payload["type"], "doors_module_attributes")
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["module_path"], "/P/M")
        self.assertEqual(payload["attributes"], ["Object Text", "Identifier"])
        self.assertNotIn("results", payload)
        self.assertEqual(payload["operation_result"]["operation"], "list_attributes")
        self.assertTrue(metadata["sha256_required"])

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_dispatches_only_named_read_operation(self, execute):
        client = Mock()
        client.check_module.return_value.ok = True
        execute.side_effect = lambda operation: operation(client)

        result, output = self.run_task(
            execute_dxl,
            {"operation": "check_module", "module_path": "/Project/Module"},
        )

        self.assertTrue(json.loads(output.read_text())["accessible"])
        self.assertEqual(result["filename"], "doors-result.json")
        client.check_module.assert_called_once_with("/Project/Module")

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_lists_objects_with_validated_bounds(self, execute):
        """List artifacts delegate all validated bounds to the Windows client."""

        client = Mock()
        item = Mock()
        item.to_dict.return_value = {"absolute_number": 42}
        client.list_objects.return_value = DoorsObjectPage([item], offset=0, limit=25, has_more=False)
        execute.side_effect = lambda operation: operation(client)

        _result, output = self.run_task(
            execute_dxl,
            {
                "operation": "list_objects",
                "module_path": "/Project/Module",
                "attributes": ["Object Text"],
                "loop": "entire",
                "limit": 25,
            },
        )

        client.list_objects.assert_called_once_with(
            "/Project/Module", ["Object Text"], "entire", 25
        )
        self.assertEqual(json.loads(output.read_text())["count"], 1)
        self.assertFalse(json.loads(output.read_text())["has_more"])

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_exports_module_for_compliance_import(self, execute):
        client = Mock()
        client.export_module.return_value = {
            "columns": ["Document Name", "Cover Number"],
            "results": [{"attributes": {"Document Name": "Doc", "Cover Number": "CP"}}],
            "truncated": False,
            "attributes_truncated": False,
        }
        execute.side_effect = lambda operation: operation(client)

        _result, output = self.run_task(
            execute_dxl,
            {
                "operation": "export_module",
                "module_path": "/Project/Module",
                "limit": 10000,
            },
        )

        payload = json.loads(output.read_text())
        client.export_module.assert_called_once_with("/Project/Module", 10000)
        self.assertEqual(payload["type"], "doors_module_export")
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["columns"], ["Document Name", "Cover Number"])
        self.assertFalse(payload["truncated"])
        self.assertFalse(payload["attributes_truncated"])

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_reads_one_object(self, execute):
        """Object-detail artifacts cannot select an arbitrary client method."""

        client = Mock()
        item = Mock()
        item.to_dict.return_value = {"absolute_number": 42}
        client.get_object.return_value = item
        execute.side_effect = lambda operation: operation(client)

        self.run_task(
            execute_dxl,
            {
                "operation": "get_object",
                "module_path": "/Project/Module",
                "absolute_number": 42,
                "attributes": ["Object Text"],
            },
        )

        client.get_object.assert_called_once_with(
            "/Project/Module", 42, ["Object Text"]
        )

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_checks_disciplines(self, execute):
        """Discipline checks dispatch only the fixed high-level client operation."""

        client = Mock()
        item = Mock()
        item.to_dict.return_value = {"absolute_number": 42}
        client.check_applicable_disciplines.return_value = [item]
        execute.side_effect = lambda operation: operation(client)

        _result, output = self.run_task(
            execute_dxl,
            {
                "operation": "check_applicable_disciplines",
                "module_path": "/Project/Module",
            },
        )

        client.check_applicable_disciplines.assert_called_once_with("/Project/Module")
        self.assertEqual(json.loads(output.read_text())["count"], 1)

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_rejects_arbitrary_operation(self, execute):
        with self.assertRaises(WorkerTaskPayloadError):
            self.run_task(execute_dxl, {"operation": "raw_dxl", "script": "delete all"})
        execute.assert_not_called()

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_reserved_reads_validate_inputs_and_only_dispatch_the_named_method(self, execute):
        client = Mock()
        execute.side_effect = lambda operation: operation(client)
        focus = {"module_path": "/P/M", "absolute_number": 9}
        for operation, values in (
            ("list_projects", {}), ("list_modules", {"project_path": "/P"}),
            ("get_incoming_links", focus), ("get_outgoing_links", focus), ("get_object_history", focus),
        ):
            with self.subTest(operation=operation):
                method = getattr(client, operation)
                method.return_value = [{"result": operation}]
                payload = {"operation": operation, "limit": 10, **values}
                _, output = self.run_task(execute_dxl, payload)
                method.assert_called_once_with(**values, limit=10)
                result = json.loads(output.read_text())
                self.assertEqual(result["operation_result"]["operation"], operation)
                self.assertEqual(result["count"], 1)
                self.assertEqual(result["results"], [{"result": operation}])

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_read_worker_never_dispatches_external_mutations_or_unvalidated_reads(self, execute):
        for payload in (
            {"operation": "move_object", "confirm": True},
            {"operation": "delete_link", "confirm": True},
            {"operation": "list_projects", "script": "untrusted"},
            {"operation": "list_modules", "project_path": "../P"},
            {"operation": "get_incoming_links", "module_path": "/P/*", "absolute_number": 3},
            {"operation": "get_object_history", "module_path": "/P/M", "absolute_number": 0},
            {"operation": "list_objects_paginated", "module_path": "/P/M", "limit": 1001},
        ):
            with self.subTest(payload=payload), self.assertRaises(WorkerTaskPayloadError):
                self.run_task(execute_dxl, payload)
        execute.assert_not_called()

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_execute_dxl_rejects_unknown_or_credential_fields(self, execute):
        """Artifacts cannot smuggle credentials past an operation serializer."""

        with self.assertRaisesRegex(
            WorkerTaskPayloadError,
            "DOORS automation payload failed validation.",
        ):
            self.run_task(
                execute_dxl,
                {
                    "operation": "check_module",
                    "module_path": "/Project/Module",
                    "password": "must-not-cross-the-worker",
                },
            )
        execute.assert_not_called()

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_malformed_payload_returns_sanitized_error(self, execute):
        """Parser details and invalid content never escape the task boundary."""

        with self.assertRaisesRegex(
            WorkerTaskPayloadError,
            "^DOORS automation payload is invalid\\.$",
        ) as raised:
            self.run_raw_task(execute_dxl, b'{"sensitive-value"')
        self.assertNotIn("sensitive-value", str(raised.exception))
        execute.assert_not_called()

    @override_settings(JOB_JSON_MAX_INPUT_BYTES=16)
    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_payload_limit_matches_runner_catalog_policy(self, execute):
        """Oversized artifacts fail before client construction in the worker."""

        with self.assertRaisesRegex(
            WorkerTaskPayloadError,
            "DOORS automation payload size is invalid.",
        ):
            self.run_task(
                execute_dxl,
                {"operation": "check_module", "module_path": "/Project/Module"},
            )
        execute.assert_not_called()

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_update_object_uses_validated_scalar_contract(self, execute):
        client = Mock()
        execute.side_effect = lambda operation: operation(client)

        _result, output = self.run_task(
            update_object,
            {
                "module_path": "/Project/Module",
                "absolute_number": 42,
                "attributes": {"Object Text": "Reviewed"},
            },
        )

        client.set_object_attributes.assert_called_once_with(
            "/Project/Module", 42, {"Object Text": "Reviewed"}
        )
        self.assertTrue(json.loads(output.read_text())["updated"])

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_update_object_rejects_nested_values(self, execute):
        """Unsupported nested values fail before any Windows-side call."""

        with self.assertRaisesRegex(
            WorkerTaskPayloadError,
            "DOORS automation payload failed validation.",
        ):
            self.run_task(
                update_object,
                {
                    "module_path": "/Project/Module",
                    "absolute_number": 42,
                    "attributes": {"Object Text": {"nested": True}},
                },
            )
        execute.assert_not_called()

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_create_object_writes_bounded_representation(self, execute):
        client = Mock()
        created = Mock()
        created.to_dict.return_value = {
            "absolute_number": 43,
            "identifier": "REQ-43",
            "level": 1,
            "attributes": {"Object Text": "Created"},
        }
        client.create_object.return_value = created
        execute.side_effect = lambda operation: operation(client)

        _result, output = self.run_task(
            create_object,
            {
                "module_path": "/Project/Module",
                "position": "after",
                "relative_absolute_number": 42,
                "attributes": {"Object Text": "Created"},
            },
        )

        client.create_object.assert_called_once_with(
            "/Project/Module", "after", 42, {"Object Text": "Created"}
        )
        self.assertEqual(json.loads(output.read_text())["absolute_number"], 43)

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_link_requirements_uses_only_the_validated_client_operation(self, execute):
        """The agent receives structured Linker fields rather than executable DXL."""

        client = Mock()
        client.link_requirements.return_value = {
            "type": "doors_requirement_linker",
            "schema_version": 1,
            "mode": "preview",
            "groups": [],
        }
        execute.side_effect = lambda operation: operation(client)
        payload = {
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

        _result, output = self.run_task(link_requirements, payload)

        client.link_requirements.assert_called_once_with(payload)
        self.assertEqual(json.loads(output.read_text())["mode"], "preview")

    @patch("integrations.doors.worker_tasks.execute_with_client")
    def test_link_requirements_rejects_script_or_unknown_fields(self, execute):
        """A worker artifact cannot append arbitrary code to the Linker contract."""

        with self.assertRaisesRegex(
            WorkerTaskPayloadError,
            "DOORS automation payload failed validation.",
        ):
            self.run_task(
                link_requirements,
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
                    "activeness": True,
                    "script": "delete all",
                },
            )
        execute.assert_not_called()

    def run_task(self, task, payload):
        return self.run_raw_task(task, json.dumps(payload).encode("utf-8"))

    def run_raw_task(self, task, payload):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            input_path = directory / "input.json"
            output_path = directory / "output.json"
            input_path.write_bytes(payload)
            result = task(input_path, output_path)
            copied_output = directory / "copied.json"
            copied_output.write_bytes(output_path.read_bytes())
            return result, DetachedPath(copied_output.read_bytes())


class DoorsWorkerAdapterTests(SimpleTestCase):
    """Adapt artifact-only DOORS tasks to the durable Windows worker contract."""

    @override_settings(DOORS_DATABASE="fixture-database")
    def test_locked_cleanup_preserves_success_and_structured_operation_failure(self):
        for failed in (False, True):
            for locked_file in ("input", "output") if failed else ("input",):
                with self.subTest(failed=failed, locked_file=locked_file):
                    input_path, output_path = Mock(), Mock()
                    paths = {"input": input_path, "output": output_path}
                    paths[locked_file].unlink.side_effect = PermissionError("private path")
                    task = Mock(return_value={"sha256_required": True})
                    if failed:
                        task.side_effect = DoorsOperationError("private upstream detail", "OPEN_MODULE")
                    job = SimpleNamespace(kind="doors.run_dxl", parameters={}, reconcile_on_lease_loss=False)
                    with (
                        patch("integrations.doors.job_executor.materialize_job_input", return_value=input_path),
                        patch("integrations.doors.job_executor.temporary_output", return_value=output_path),
                        patch.dict("integrations.doors.job_executor.DOORS_TASKS", {job.kind: task}),
                        patch("jobs.artifacts.Path", side_effect=lambda path: path),
                        patch("jobs.artifacts.time.sleep"),
                    ):
                        if failed:
                            with self.assertRaises(JobExecutionFailure) as raised:
                                execute_doors_job(job)
                            self.assertEqual(raised.exception.code, "DOORS_OPEN_MODULE")
                            self.assertNotIn("private", str(raised.exception))
                            output_path.unlink.assert_called()
                        else:
                            self.assertIs(execute_doors_job(job).path, output_path)
                            output_path.unlink.assert_not_called()
                    self.assertEqual(paths[locked_file].unlink.call_count, 6)

    @override_settings(DOORS_DATABASE="fixture-database")
    def test_worker_adapter_returns_a_private_job_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = root / "input.json"
            output_path = root / "output.json"
            input_path.write_text("{}", encoding="utf-8")

            def task(_input, output):
                output.write_text('{"ok":true}', encoding="utf-8")
                return {
                    "filename": "doors-result.json",
                    "sha256_required": True,
                    "bytes": output.stat().st_size,
                }

            job = SimpleNamespace(kind="doors.run_dxl", parameters={}, reconcile_on_lease_loss=False)
            with (
                patch(
                    "integrations.doors.job_executor.materialize_job_input",
                    return_value=input_path,
                ),
                patch(
                    "integrations.doors.job_executor.temporary_output",
                    return_value=output_path,
                ),
                patch.dict(
                    "integrations.doors.job_executor.DOORS_TASKS",
                    {"doors.run_dxl": task},
                    clear=True,
                ),
            ):
                result = execute_doors_job(job)

            self.assertEqual(result.path, output_path)
            self.assertEqual(result.filename, "doors-result.json")

    @override_settings(DOORS_DATABASE="fixture-database")
    def test_ambiguous_doors_write_requires_reconciliation(self):
        from integrations.doors import DoorsDxlError

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = root / "input.json"
            output_path = root / "output.json"
            input_path.write_text("{}", encoding="utf-8")

            def task(_input, _output):
                raise DoorsDxlError("provider detail")

            job = SimpleNamespace(kind="doors.update_object", reconcile_on_lease_loss=True)
            with (
                patch(
                    "integrations.doors.job_executor.materialize_job_input",
                    return_value=input_path,
                ),
                patch(
                    "integrations.doors.job_executor.temporary_output",
                    return_value=output_path,
                ),
                patch.dict(
                    "integrations.doors.job_executor.DOORS_TASKS",
                    {"doors.update_object": task},
                    clear=True,
                ),
                self.assertRaises(JobExecutionUncertain),
            ):
                execute_doors_job(job)

    @override_settings(DOORS_EXECUTABLE="", DOORS_DATABASE="")
    def test_worker_adapter_fails_closed_when_doors_is_disabled(self):
        job = SimpleNamespace(kind="doors.run_dxl", parameters={}, reconcile_on_lease_loss=False)

        with self.assertRaises(JobExecutionFailure):
            execute_doors_job(job)


class DetachedPath:
    """Retain temporary output bytes after the task directory is removed."""

    def __init__(self, content):
        self.content = content

    def read_text(self):
        return self.content.decode("utf-8")
