"""Exercise the generated DXL and the line protocol without a live desktop."""

from unittest.mock import Mock

from django.test import SimpleTestCase

from integrations.doors import DoorsClient, DoorsClientConfig, DoorsDxlError, DoorsOperationError
from integrations.doors.transport import DxlExecution


class ConnectorTests(SimpleTestCase):
    def setUp(self):
        self.transport = Mock()
        self.client = DoorsClient(DoorsClientConfig(), self.transport)

    def publish(self, *lines):
        self.transport.run_dxl.return_value = DxlExecution("ok", lines)

    @property
    def script(self):
        return self.transport.run_dxl.call_args.args[0]

    def test_legacy_list_preserves_items_and_exposes_overflow(self):
        self.publish("OBJECT\t8\tR-8\t2\tOne", "TRUNCATED", "OK\tLIST_OBJECTS_DONE")
        items = self.client.list_objects("/P/M", ["Object Text"], "entire", 1)
        self.assertIsInstance(items, list)
        self.assertEqual([item.absolute_number for item in items], [8])
        self.assertTrue(items.has_more)
        self.assertEqual(items.next_offset, 1)
        self.assertIn("for awc_object in entire(module)", self.script)
        self.assertLess(self.script.index("awc_seen++"), self.script.index("if (awc_count >= 1) break"))
        self.assertIn('awc_emit("TRUNCATED")', self.script)

    def test_page_offset_is_a_position_not_an_absolute_number(self):
        self.publish("OBJECT\t2\tR-2\t1\tTwo", "OK\tLIST_OBJECTS_DONE")
        page = self.client.list_objects_paginated("/P/M", ["Object Text"], limit=1, offset=7)
        self.assertEqual(page["results"][0]["absolute_number"], 2)
        self.assertEqual(page["count"], 1)
        self.assertEqual(page["offset"], 7)
        self.assertFalse(page["has_more"])
        self.assertIsNone(page["next_offset"])
        self.assertIn("if (awc_seen <= 7) continue", self.script)
        self.publish("OK\tLIST_OBJECTS_DONE")
        page = self.client.list_objects_paginated("/P/M", limit=1, offset=8)
        self.assertEqual(page["results"], [])
        self.assertIsNone(page["next_offset"])

    def test_object_page_rejects_unfinished_inconsistent_or_oversized_rows(self):
        row = "OBJECT\t2\tR-2\t1\tTwo"
        for lines in ((row, row), ("TRUNCATED", row), ("TRUNCATED",), ("OTHER",), (row, row.replace("2", "3"))):
            with self.subTest(lines=lines), self.assertRaises(DoorsDxlError):
                self.publish(*lines, "OK\tLIST_OBJECTS_DONE")
                self.client.list_objects_paginated("/P/M", ["Object Text"], limit=1)

    def test_search_is_a_literal_match_before_pagination(self):
        self.publish("OBJECT\t2\tR-2\t1\tTürkçe", "TRUNCATED", "OK\tSEARCH_OBJECTS_DONE")
        page = self.client.search_objects("/P/M", 'Türkçe"\n*', ["Object Text"], limit=1, offset=4)
        self.assertEqual(page["next_offset"], 5)
        self.assertIn(r'"Türkçe\"\n*"', self.script)
        self.assertIn("findPlainText(", self.script)
        self.assertLess(self.script.index("findPlainText("), self.script.index("awc_seen++"))
        self.assertNotIn("regexp", self.script)

    def test_baseline_list_retains_exact_designation_and_utc_metadata(self):
        self.publish(
            "BASELINE\t1.0\t1\t0\t\\N\treviewer\t1704067200\t\\N",
            "BASELINE\t2.1(RC)\t2\t1\tRC\treviewer\t1704067201\tLine\\nİki",
            "OK\tLIST_BASELINES_DONE",
        )
        rows = self.client.list_baselines("/P/M")
        self.assertEqual([row["version"] for row in rows], ["1.0", "2.1(RC)"])
        self.assertEqual(rows[0]["created_at"], "2024-01-01T00:00:00Z")
        self.assertEqual(rows[1]["annotation"], "Line\nİki")
        self.assertIn("for awc_baseline in module do", self.script)
        self.assertIn("versionString(", self.script)
        self.assertIn("dateOf(awc_baseline)", self.script)
        self.assertNotIn("edit(", self.script)

    def test_baseline_list_rejects_inconsistent_versions_and_unfinished_results(self):
        row = "BASELINE\t1.0\t1\t0\t\\N\treviewer\t1704067200\t\\N"
        done = "OK\tLIST_BASELINES_DONE"
        for lines in ((row,), (row, row, done), (row.replace("1.0", "1.0(RC)"), done), ("TRUNCATED", done)):
            with self.subTest(lines=lines), self.assertRaises(DoorsDxlError):
                self.publish(*lines)
                self.client.list_baselines("/P/M")
        self.publish(done)
        self.assertEqual(self.client.list_baselines("/P/M"), [])

    def test_compare_baselines_matches_ids_not_positions_or_identifiers(self):
        self.publish(
            "OBJECT\t8\tABC-8\t1\tSame\tOne",
            "OBJECT\t2\tABC-2\t2\tOld\\tHeading\tEski",
            "OBJECT\t5\tABC-5\t1\tGone\t\\N",
            "SNAPSHOT\t1.0\t3",
            "OBJECT\t2\tREQ-2\t2\tNew\\nHeading\tYeni",
            "OBJECT\t9\tREQ-9\t2\tAdded\tTwo",
            "OBJECT\t8\tREQ-8\t1\tSame\tOne",
            "SNAPSHOT\t2.1(RC)\t3",
            "OK\tCOMPARE_BASELINES_DONE",
        )
        result = self.client.compare_baselines("/P/M", "1.0", "2.1(RC)")
        self.assertTrue(result["complete"])
        self.assertEqual(result["summary"], {
            "before": 3, "after": 3, "added": 1, "deleted": 1, "changed": 1, "unchanged": 1,
        })
        self.assertEqual(result["deleted"][0]["absolute_number"], 5)
        self.assertEqual(result["added"][0]["absolute_number"], 9)
        self.assertEqual(result["changed"], [{
            "absolute_number": 2,
            "fields": {
                "Object Heading": {"before": "Old\tHeading", "after": "New\nHeading"},
                "Object Text": {"before": "Eski", "after": "Yeni"},
            },
        }])
        self.assertIn("baselineExists(", self.script)
        self.assertIn("data(awc_version)", self.script)
        self.assertIn("load(awc_version, false)", self.script)
        self.assertIn("isBaseline(awc_snapshot)", self.script)
        self.assertIn("entire(awc_snapshot)", self.script)
        self.assertIn("isDeleted(awc_object)", self.script)
        self.assertIn("canRead(awc_object.", self.script)
        self.assertIn("if (awc_owned", self.script)
        self.assertNotIn("edit(", self.script)
        self.assertNotIn("save(", self.script)

    def test_comparison_fails_closed_on_wrong_version_partial_duplicate_or_missing_rows(self):
        row = "OBJECT\t1\tR-1\t1\tOne\tA"
        before = "SNAPSHOT\t1.0\t1"
        after = "SNAPSHOT\t2.0\t0"
        for rows in (
            (), (row, before), (row, "SNAPSHOT\t1.1\t1", after),
            (row, row, "SNAPSHOT\t1.0\t2", after), (before, after),
            (row, before, "TRUNCATED", after), (row, before, after, after),
            (row, before, "SNAPSHOT\t2.0\t1"), (row, before, after, row),
            (row.replace("OBJECT\t1", "OBJECT\t2147483648"), before, after),
            (row.replace("OBJECT\t1", "OBJECT\t+1"), before, after),
        ):
            with self.subTest(rows=rows), self.assertRaises(DoorsDxlError):
                self.publish(*rows, "OK\tCOMPARE_BASELINES_DONE")
                self.client.compare_baselines("/P/M", "1.0", "2.0")
        self.publish(row, before, "ERR\tBASELINE_NOT_FOUND\t")
        with self.assertRaises(DoorsOperationError):
            self.client.compare_baselines("/P/M", "1.0", "2.0")

    def test_comparison_is_independent_of_object_page_limit(self):
        self.publish(
            *(f"OBJECT\t{i}\tR-{i}\t1\tA" for i in range(1, 1003)),
            "SNAPSHOT\t1.0\t1002", "SNAPSHOT\t2.0\t0", "OK\tCOMPARE_BASELINES_DONE",
        )
        result = self.client.compare_baselines("/P/M", "1.0", "2.0", ["Status"])
        self.assertEqual(result["summary"]["deleted"], 1002)
        self.assertEqual(result["deleted"][-1]["attributes"], {"Status": "A"})

    def test_invalid_read_inputs_do_not_reach_ole(self):
        for call in (
            lambda: self.client.list_objects_paginated("/P/M", limit=0),
            lambda: self.client.list_objects_paginated("/P/M", offset=-1),
            lambda: self.client.list_objects_paginated("/P/M", loop="else"),
            lambda: self.client.search_objects("/P/M", " "),
            lambda: self.client.search_objects("/P/M", None),
            lambda: self.client.list_objects_paginated("/P/M", "ABC"),
            lambda: self.client.compare_baselines("/P/M", "1.0", "1.0"),
            lambda: self.client.compare_baselines("/P/M", "1.0", "current"),
            lambda: self.client.compare_baselines("/P/M", "1.0", "2.0", ["A", "a"]),
        ):
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()
        self.transport.run_dxl.assert_not_called()

    def test_catalog_uses_absolute_paths_for_nested_projects(self):
        self.publish("PROJECT\t/P", "PROJECT\t/P/Folder/Nested", "OK\tLIST_PROJECTS_DONE")
        self.assertEqual(self.client.list_projects()[-1], {"path": "/P/Folder/Nested", "name": "Nested"})
        self.assertIn("for awc_project in database do", self.script)
        self.assertIn("getParentFolder(awc_project)", self.script)
        self.publish("MODULE\t/P/Folder/Nested/M\tFormal", "MODULE\t/P/L\tLink", "OK\tLIST_MODULES_DONE")
        self.assertEqual(self.client.list_modules("/P")[0], {
            "path": "/P/Folder/Nested/M", "name": "M", "type": "Formal",
        })
        self.assertIn("for awc_item in awc_project do", self.script)
        self.assertNotIn("edit(", self.script)
        self.publish("MODULE\t/P-other/M\tFormal", "OK\tLIST_MODULES_DONE")
        with self.assertRaises(DoorsDxlError):
            self.client.list_modules("/P")

    def test_history_only_reads_old_and_new_values_for_modifications(self):
        self.publish(
            "HISTORY\tcreateObject\t1704067200\treviewer\t\\N\t\\N\t\\N",
            "HISTORY\tmodifyObject\t1704067201\treviewer\tStatus\tOpen\tClosed",
            "OK\tOBJECT_HISTORY_DONE",
        )
        rows = self.client.get_object_history("/P/M", 2)
        self.assertEqual(rows[0]["date"], "2024-01-01T00:00:00Z")
        self.assertIsNone(rows[0]["attribute"])
        self.assertEqual(rows[1]["new_value"], "Closed")
        self.assertIn("for awc_record in awc_focus do", self.script)
        self.assertLess(self.script.index("== modifyObject"), self.script.index("awc_record.plainOldValue"))

    def test_links_load_unopened_sources_and_never_guess_missing_endpoints(self):
        link = "LINK\t/P/Links\t/P/A\t4\t/P/B\t8"
        self.publish(link, "OK\tINCOMING_LINKS_DONE")
        incoming = self.client.get_incoming_links("/P/B", 8)
        self.assertEqual(incoming[0]["source_absolute_number"], 4)
        self.assertEqual(incoming[0]["link_module_path"], "/P/Links")
        self.assertLess(self.script.index("load(awc_source_version, false)"), self.script.index("for awc_link in"))
        self.assertIn("close(awc_loaded, false)", self.script)
        self.publish(link, "OK\tOUTGOING_LINKS_DONE")
        self.assertEqual(incoming, self.client.get_outgoing_links("/P/A", 4))
        self.assertIn("targetAbsNo(awc_link)", self.script)
        self.assertNotIn("edit(", self.script)
        with self.assertRaises(DoorsDxlError):
            self.client.get_outgoing_links("/P/A", 5)

    def test_mutations_require_boolean_intent_and_specific_targets(self):
        for call in (
            lambda: self.client.move_object("/P/M", 2, "after", 4),
            lambda: self.client.move_object("/P/M", 2, "after", 4, confirm=1),
            lambda: self.client.move_object("/P/M", 2, "after", 2, confirm=True),
            lambda: self.client.move_object("/P/M", 2, "before", 1, confirm=True),
            lambda: self.client.delete_link("/P/A", 4, "/P/B", 8, "/P/L"),
            lambda: self.client.delete_link("/P/A", 4, "/P/B", 8, "*", confirm=True),
            lambda: self.client.delete_link("/P/A", 4, "/P/B", 8, "/P/*", confirm=True),
            lambda: self.client.delete_link("/P/A", 4, "../M", 8, "/P/L", confirm=True),
        ):
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()
        self.transport.run_dxl.assert_not_called()

    def test_delete_link_requires_one_exact_current_link_and_a_saved_receipt(self):
        self.publish("OK\tLINK_DELETED")
        self.client.delete_link("/P/A", 4, "/P/B", 8, "/P/L", confirm=True)
        self.assertIn("if (awc_matches != 1)", self.script)
        self.assertIn("canDelete(awc_selected)", self.script)
        self.assertIn("isBaseline(awc_target_version)", self.script)
        self.assertIn("targetAbsNo(awc_link) != 8", self.script)
        self.assertIn("MODULE_ALREADY_OPEN", self.script)
        self.assertLess(self.script.index("delete(awc_selected)"), self.script.index("flushDeletions"))
        self.assertLess(self.script.index("flushDeletions"), self.script.index("save("))
        self.publish("OK\tOBJECT_MOVED")
        with self.assertRaises(DoorsDxlError):
            self.client.delete_link("/P/A", 4, "/P/B", 8, "/P/L", confirm=True)

    def test_move_rejects_cycles_before_moving_the_subtree(self):
        for position, expression in (
            ("after", "awc_relative"), ("below", "below awc_relative"),
            ("below_last", "last below awc_relative"),
        ):
            self.publish("OK\tOBJECT_MOVED")
            self.client.move_object("/P/M", 2, position, 4, confirm=True)
            self.assertIn(f"move(awc_moving, {expression})", self.script)
            self.assertLess(self.script.index("parent(awc_ancestor)"), self.script.index("move(awc_moving"))
            self.assertIn("isEdit(awc_source_module)", self.script)
            self.assertIn("close(awc_source_module, false)", self.script)
            self.assertNotIn("delete(", self.script)
