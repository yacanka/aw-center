"""Exercise the Compliance export's fixed DXL and strict result boundary."""

from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase
from integrations.doors.builder_common import wrap_dxl
from integrations.doors.client import DoorsClient

from integrations.doors.compliance_export import (
    ApplyResult,
    ExportField,
    TargetRow,
    TargetSnapshot,
    TargetUpdate,
    apply_target,
    read_target,
    validate_apply_target,
)
from integrations.doors.config import RESULT_MODE_APPLICATION, RESULT_MODE_FILE, DoorsClientConfig
from integrations.doors.exceptions import DoorsDxlError, DoorsOperationError
from integrations.doors.models import OperationResult


FIELDS = (ExportField("title", "Document Name", "text"), ExportField("date", "Target Date", "date"))
PATH = "/Project/Register"


class ComplianceDoorsAdapterTests(SimpleTestCase):
    def setUp(self):
        boundary = patch("integrations.doors.compliance_export.execute_with_client")
        self.call = boundary.start()
        self.addCleanup(boundary.stop)
        self.snapshot = TargetSnapshot(
            True, "db:module", {"title": "text", "date": "date"},
            (TargetRow(14, {"title": "Old", "date": ""}, True),
             TargetRow(18, {"title": "Remove", "date": ""}, True)), "db", "db:parent", PATH,
        )

    def _reply(self, *lines):
        self.call.return_value = OperationResult(True, "OK", lines)

    def test_target_verification_reads_exact_module_and_rejects_partial_or_unrelated_results(self):
        client = DoorsClient(DoorsClientConfig())
        with patch.object(client, "run_dxl") as run:
            end = "OK\tTARGET_VERIFIED"
            target = "TARGET\tdatabase\t" + PATH
            run.return_value = OperationResult(True, "OK", (target, end))
            self.assertEqual(client.verify_export_target(PATH), "database")
            script = run.call_args.args[0]
            self.assertIn("getDatabaseIdentifier()", script)
            self.assertIn('read("/Project/Register", false, true)', script)
            self.assertIn("awc_database_path(name(module)", script)
            self.assertIn("awc_owns_module", script)
            self.assertNotIn("edit(", script)
            self.assertNotIn("save(", script)
            for lines in ((target,), (target + "2", end), ("TARGET\t\t" + PATH, end), (target, target, end),
                          ("TARGET\t" + "x" * 129 + "\t" + PATH, end), ("OK\tMODULE_OPENED",)):
                run.return_value = OperationResult(True, "OK", lines)
                with self.assertRaises(DoorsDxlError):
                    client.verify_export_target(PATH)
            run.return_value = OperationResult(False, "ERR\tOPEN_MODULE\t", ("ERR\tOPEN_MODULE\t",))
            with self.assertRaises(DoorsOperationError):
                client.verify_export_target(PATH)

    def test_read_returns_typed_schema_and_entire_live_objects(self):
        self._reply(
            "TARGET\tEXISTS\tdb\tdb:parent\tdb:module\t/Project/Register", "FIELD\ttitle\ttext",
            "ROW\t21\t0\tLine\\nTwo\\tTabbed\\\\Slash\t", "OK\tCOMPLIANCE_TARGET_READ",
        )
        read = read_target(PATH, FIELDS, row_limit=30, allowed_database_ids=("db",))

        self.assertEqual(asdict(read), {
            "exists": True, "module_id": "db:module", "attributes": {"title": "text"},
            "rows": ({"absolute_number": 21, "values": {"title": "Line\nTwo\tTabbed\\Slash", "date": ""},
                      "can_delete": False},),
            "database_id": "db", "parent_id": "db:parent", "module_path": PATH,
        })
        script = self._capture_script()
        self.assertIn('awc_database == "db"', script)
        self.assertIn("for target_object in entire(target)", script)
        self.assertIn('read(awc_target_path, false, true)', script)

    def test_read_uses_absolute_paths_for_targets_inside_nested_projects(self):
        path = "/Portfolio/OuterProject/InnerProject/Register"
        self._reply(f"TARGET\tEXISTS\tdb\tdb:parent\tdb:module\t{path}", "OK\tCOMPLIANCE_TARGET_READ")
        self.assertEqual(read_target(path, FIELDS, row_limit=30).module_path, path)

        script = self._capture_script()
        self.assertIn('string awc_parent_path = "/Portfolio/OuterProject/InnerProject"', script)
        self.assertIn('Folder next_ancestor = getParentFolder(ancestor)', script)
        self.assertIn('absolute_path = "/" (name(ancestor)) absolute_path', script)
        self.assertIn('awc_database_path(name(target_item), getParentFolder(target_item)) != awc_target_path', script)
        self.assertIn('awc_database_path(name(target), getParentFolder(target))', script)
        self.assertNotIn('fullName(', script)

    def test_both_target_headers_are_complete_dxl_statements_on_one_line(self):
        self._reply(f"TARGET\tABSENT\tdb\tdb:parent\t\t{PATH}", "OK\tCOMPLIANCE_TARGET_READ")
        read_target(PATH, FIELDS, row_limit=30, allowed_database_ids=("db",))
        body = self._capture_script()
        identity = r'(awc_escape(awc_database)) "\t" (awc_escape(parent_id))'
        for mode, output in ((RESULT_MODE_APPLICATION, None), (RESULT_MODE_FILE, Path("result.txt"))):
            with self.subTest(mode=mode):
                script = wrap_dxl(body, output, mode, "current")
                headers = [line.strip() for line in script.splitlines() if 'awc_emit("TARGET' in line]
                self.assertEqual(headers, [
                    rf'awc_emit("TARGET\tABSENT\t" {identity} "\t\t" (awc_escape(awc_target_path)))',
                    rf'awc_emit("TARGET\tEXISTS\t" {identity} "\t" '
                    r'(awc_escape(qualifiedUniqueID(target))) "\t" (awc_escape(module_path)))',
                ])

    def test_preview_checks_links_without_the_exclusive_delete_permission_call(self):
        self._reply("TARGET\tABSENT\tdb\tdb:parent\t\t/Project/Register", "OK\tCOMPLIANCE_TARGET_READ")
        read_target(PATH, FIELDS, row_limit=30)

        script = self._capture_script()
        self.assertIn('bool allowed = awc_can_soft_delete(target_object, false)', script)
        self.assertIn('if (check_delete_access) {\n        bool delete_access = canDelete(target_object)', script)
        self.assertIn('for incoming in target_object <- "*"', script)
        self.assertIn('for outgoing in target_object -> "*"', script)
        self.assertIn('for external_link in target_object -> ""', script)

    def test_absent_target_differs_from_inaccessible_target(self):
        self._reply("TARGET\tABSENT\tdb\tdb:parent\t\t/Project/Register", "OK\tCOMPLIANCE_TARGET_READ")
        absence = read_target(PATH, FIELDS, row_limit=30)
        self.assertFalse(absence.exists)
        self.assertEqual(absence.parent_id, "db:parent")

        line = "ERR\tEXPORT_TARGET_UNAVAILABLE\tprivate upstream text"
        self.call.return_value = OperationResult(False, line, (line,))
        with self.assertRaises(DoorsOperationError) as raised:
            read_target(PATH, FIELDS, row_limit=30)
        self.assertEqual(raised.exception.code, "EXPORT_TARGET_UNAVAILABLE")
        self.assertNotIn("private upstream", str(raised.exception))

    def test_stale_schema_and_partial_snapshot_outputs_fail_closed(self):
        header = "TARGET\tEXISTS\tdb\tdb:parent\tdb:module\t/Project/Register"
        for rows in ((), ("OK\tCOMPLIANCE_TARGET_READ", "EXTRA"), (
            "FIELD\ttitle\ttext", "FIELD\ttitle\tstring", "OK\tCOMPLIANCE_TARGET_READ",
        ), ("ROW\t21\t1\ta\t", "ROW\t21\t1\tb\t", "OK\tCOMPLIANCE_TARGET_READ")):
            with self.subTest(rows=rows), self.assertRaises(DoorsDxlError):
                self._reply(header, *rows)
                read_target(PATH, FIELDS, row_limit=30)

    def test_apply_checks_target_before_mutating_and_correlates_receipts(self):
        self._reply(
            "CREATED\t24", "UPDATED\t14", "DELETED\t18", "APPLIED\tdb\tdb:module",
            "OK\tCOMPLIANCE_TARGET_APPLIED",
        )
        result = apply_target(
            PATH, FIELDS, self.snapshot, creates=({"title": 'New "quoted"\ncontent'},),
            updates=(TargetUpdate(14, {"date": "2027-01-07"}),), deletes=(18,), row_limit=30,
        )
        self.assertEqual(result, ApplyResult("db:module", (24,), (14,), (18,)))
        script = self._capture_script()
        operation = script[script.index("void awc_apply_target() {"):]
        self.assertLess(operation.index("edit(awc_target_path"), operation.index("awc_scan_target("))
        self.assertLess(operation.index("awc_scan_target("), operation.index("awc_create_missing_fields("))
        self.assertLess(operation.index("awc_check_access("), operation.index("awc_write_rows("))
        self.assertLess(operation.index("awc_write_rows("), operation.index("save(target)"))
        self.assertIn('awc_database != awc_expected_database', operation)
        self.assertIn('awc_database_path(name(target), getParentFolder(target)) != awc_target_path', operation)
        self.assertIn('awc_can_soft_delete(target_object, true)', script)
        self.assertIn('softDelete(target_object, true)', script)
        self.assertIn('for incoming in target_object <- "*"', script)
        self.assertIn('!leaf(target_object)', script)
        self.assertNotIn('hardDelete', script)
        self.assertIn(r'New \"quoted\"\ncontent', script)

    def test_new_empty_module_and_existing_missing_fields_write_only_after_approval(self):
        self._reply("APPLIED\tdb\tdb:module", "OK\tCOMPLIANCE_TARGET_APPLIED")
        absence = TargetSnapshot(False, database_id="db", parent_id="db:parent", module_path=PATH)
        apply_target(PATH, FIELDS, absence, creates=(), updates=(), deletes=(), row_limit=30)
        script = self._capture_script()
        self.assertIn("bool awc_requires_write = true", script)
        self.assertIn('target = create(awc_target_path, "AW Center Compliance Documents", "", 1, false)', script)

        existing = TargetSnapshot(True, "db:module", {"title": "text"}, database_id="db", parent_id="db:parent")
        apply_target(PATH, FIELDS, existing, creates=(), updates=(), deletes=(), row_limit=30)
        script = self._capture_script()
        self.assertIn('string awc_expected_kinds[] = {"text", "missing"}', script)
        self.assertIn("bool awc_requires_write = true", script)

    def test_adoption_only_revalidates_without_saving(self):
        self._reply("APPLIED\tdb\tdb:module", "OK\tCOMPLIANCE_TARGET_APPLIED")
        apply_target(PATH, FIELDS, self.snapshot, creates=(), updates=(), deletes=(), row_limit=30)
        script = self._capture_script()
        self.assertIn("bool awc_requires_write = false", script)
        operation = script[script.index("void awc_apply_target() {"):]
        self.assertLess(operation.index("awc_scan_target("), operation.index("if (ready && !awc_requires_write)"))
        self.assertLess(operation.index("if (ready && !awc_requires_write)"), operation.index("save(target)"))

    def test_incorrect_receipt_and_incompatible_schema_are_rejected(self):
        self._reply("UPDATED\t29", "APPLIED\tdb\tdb:module", "OK\tCOMPLIANCE_TARGET_APPLIED")
        with self.assertRaises(DoorsDxlError):
            apply_target(PATH, FIELDS, self.snapshot, creates=(), updates=(TargetUpdate(14, {"title": "New"}),),
                         deletes=(), row_limit=30)

        snapshot = TargetSnapshot(True, "db:module", {"title": "integer"}, database_id="db", parent_id="db:parent")
        self.call.reset_mock()
        with self.assertRaises(DoorsOperationError) as raised:
            apply_target(PATH, FIELDS, snapshot, creates=(), updates=(), deletes=(), row_limit=30)
        self.assertEqual(raised.exception.code, "EXPORT_TARGET_INCOMPATIBLE")
        self.call.assert_not_called()

    def test_preflight_checks_size_and_row_capacity_without_com(self):
        args = {"creates": ({"title": "New"},), "updates": (), "deletes": ()}
        with self.assertRaises(DoorsOperationError) as row_limit:
            validate_apply_target(PATH, FIELDS, self.snapshot, **args, row_limit=2)
        self.assertEqual(row_limit.exception.code, "EXPORT_TARGET_LIMIT")
        with (
            patch("integrations.doors.compliance_export.MAX_SCRIPT_BYTES", 1),
            self.assertRaises(DoorsOperationError) as script_limit,
        ):
            validate_apply_target(PATH, FIELDS, self.snapshot, **args, row_limit=30)
        self.assertEqual(script_limit.exception.code, "EXPORT_INPUT_LIMIT")
        self.call.assert_not_called()

    def _capture_script(self):
        callback = self.call.call_args.args[0]
        with patch("integrations.doors.client.DoorsClient.run_dxl") as run:
            from integrations.doors.client import DoorsClient

            client = DoorsClient(DoorsClientConfig(debug_dxl=True))
            callback(client)
        self.assertFalse(client.config.debug_dxl)
        return run.call_args.args[0]
