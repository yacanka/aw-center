"""High-level bounded DOORS client."""

import tempfile
from collections.abc import Iterable
from pathlib import Path
from uuid import uuid4

from . import baselines, builder_link, builder_metadata, builder_mutations, builder_read, builder_write
from . import checklist, read_results
from .builder_common import wrap_dxl
from .builder_objects import DEFAULT_ATTRIBUTES, object_page
from .config import RESULT_MODE_APPLICATION, RESULT_MODE_FILE, DoorsClientConfig
from .escape import decode_field
from .exceptions import DoorsDxlError, DoorsOperationError
from .models import DoorsObject, DoorsObjectPage, OperationResult
from .transport import DoorsOleTransport


def _selected_names(attributes):
    if not isinstance(attributes, Iterable) or isinstance(attributes, (str, bytes)):
        raise ValueError("Expected a sequence of DOORS attribute names.")
    return list(attributes)


class DoorsClient:
    """Expose bounded high-level IBM Rational DOORS operations."""

    def __init__(self, config: DoorsClientConfig, transport=None) -> None:
        self.config = config
        self.transport = transport or DoorsOleTransport(config)

    def connect(self) -> "DoorsClient":
        """Connect to the configured DOORS OLE client."""
        self.transport.connect()
        return self

    def run_dxl(
        self, body: str, result_mode: str | None = None, *, check_syntax: bool = False,
    ) -> OperationResult:
        """Execute generated DXL, optionally requiring a successful DOORS syntax check first."""
        mode = result_mode or self.config.result_mode
        result_file = self.create_result_file(mode)
        result_token = uuid4().hex if mode == RESULT_MODE_APPLICATION else ""
        try:
            script = wrap_dxl(body, result_file, mode, result_token)
            if self.config.debug_dxl:
                print(f"[DOORS run_dxl]\n{script}\n[/DOORS run_dxl]", flush=True)
            execution = self.transport.run_dxl(script, result_file, mode, result_token, check_syntax=check_syntax)
            if not execution.lines or not any(execution.lines):
                raise DoorsDxlError("DOORS returned an empty operation result.", reason="empty_result")
            errors = tuple(line for line in execution.lines if line.startswith("ERR\t"))
            return OperationResult(not errors, errors[0] if errors else "OK", execution.lines)
        finally:
            if result_file is not None:
                result_file.unlink(missing_ok=True)

    @staticmethod
    def create_result_file(result_mode: str) -> Path | None:
        """Create a unique file path only for file result mode."""
        if result_mode == RESULT_MODE_APPLICATION:
            return None
        if result_mode != RESULT_MODE_FILE:
            raise ValueError("Unsupported DOORS result mode.")
        return Path(tempfile.gettempdir()) / f"aw_doors_{uuid4().hex}.txt"

    def probe_application_result(self) -> OperationResult:
        """Verify a minimal oleSetResult to Application.Result round trip."""
        result = self.run_dxl('awc_ok("APPLICATION_RESULT_AVAILABLE")', RESULT_MODE_APPLICATION)
        self.raise_on_error(result)
        return result

    def check_module(self, module_path: str, mode: str = "read") -> OperationResult:
        """Check access to a DOORS module."""
        # A module check returns only one short status line. Keep it on the OLE
        # result channel so DOORS never retains a Windows file handle after an
        # open/close attempt and masks the real outcome during temp-file cleanup.
        result = self.run_dxl(
            builder_read.check_module(module_path, mode),
            RESULT_MODE_APPLICATION,
        )
        if result.raw_lines == ("OK\tMODULE_OPENED",):
            return result
        # A completed negative accessibility check is a result, not a failed
        # execution. OPEN_MODULE cannot distinguish absence from denied access.
        if len(result.raw_lines) == 1:
            fields = result.raw_lines[0].split("\t")
            if len(fields) == 3 and fields[:2] == ["ERR", "OPEN_MODULE"]:
                return result
        raise DoorsDxlError("DOORS returned an invalid module-check result.")

    def verify_export_target(self, module_path: str) -> str:
        result = self.run_dxl(builder_read.verify_export_target(module_path), RESULT_MODE_APPLICATION)
        self.raise_on_error(result)
        self.require_completion(result, "TARGET_VERIFIED")
        fields = result.raw_lines[0].split("\t")
        if len(result.raw_lines) != 2 or len(fields) != 3 or fields[0] != "TARGET":
            raise DoorsDxlError("DOORS returned an invalid verification result.")
        database_id = decode_field(fields[1])
        if (not database_id or database_id != database_id.strip() or not database_id.isprintable()
                or len(database_id) > 128 or decode_field(fields[2]) != module_path):
            raise DoorsDxlError("DOORS returned an invalid target identity.")
        return database_id

    def _read_rows(self, body: str, completion: str, *, limit=None) -> tuple[str, ...]:
        result = self.run_dxl(body)
        self.raise_on_error(result)
        self.require_completion(result, completion)
        if limit is not None and len(result.raw_lines) - 1 > limit:
            raise DoorsDxlError("DOORS returned more records than requested.")
        return result.raw_lines[:-1]

    def list_projects(self, limit=1000) -> list[dict]:
        """List readable, undeleted DOORS projects, including nested projects."""
        rows = self._read_rows(builder_metadata.list_projects(limit), "LIST_PROJECTS_DONE", limit=limit)
        return [read_results.catalog_item(row) for row in rows]

    def list_modules(self, project_path: str, limit=1000) -> list[dict]:
        """List formal, link and descriptive modules under an absolute project path."""
        body = builder_metadata.list_modules(project_path, limit)
        rows = self._read_rows(body, "LIST_MODULES_DONE", limit=limit)
        return [read_results.catalog_item(row, project_path) for row in rows]

    def get_object_history(self, module_path: str, absolute_number: int, limit=1000) -> list[dict]:
        """Read the current module's history for one object, excluding archived baselines."""
        body = builder_metadata.get_object_history(module_path, absolute_number, limit)
        rows = self._read_rows(body, "OBJECT_HISTORY_DONE", limit=limit)
        return [read_results.history_entry(row) for row in rows]

    def get_incoming_links(self, module_path: str, absolute_number: int, limit=1000) -> list[dict]:
        """Read incoming links from current source modules, loading sources as needed."""
        return self._object_links(module_path, absolute_number, limit, incoming=True)

    def get_outgoing_links(self, module_path: str, absolute_number: int, limit=1000) -> list[dict]:
        """Read current outgoing links without opening target modules."""
        return self._object_links(module_path, absolute_number, limit, incoming=False)

    def _object_links(self, module_path, absolute_number, limit, *, incoming):
        body = builder_metadata.object_links(module_path, absolute_number, limit, incoming=incoming)
        marker = "INCOMING_LINKS_DONE" if incoming else "OUTGOING_LINKS_DONE"
        return [
            read_results.object_link(row, module_path, absolute_number, incoming=incoming)
            for row in self._read_rows(body, marker, limit=limit)
        ]

    def list_objects(
        self, module_path: str, attributes, loop: str, limit: int, *, offset: int = 0,
    ) -> DoorsObjectPage:
        """Keep the list interface while exposing has_more and next_offset."""
        names = _selected_names(attributes)
        body = builder_read.list_objects(module_path, names, loop, limit, offset)
        lines = self._read_rows(body, "LIST_OBJECTS_DONE")
        return read_results.object_page(lines, limit, offset, lambda row: self.parse_object(row, names))

    def list_objects_paginated(
        self, module_path: str, attributes=DEFAULT_ATTRIBUTES, loop: str = "entire",
        limit: int = 250, offset: int = 0,
    ) -> dict:
        """Return one positional page. A mutable module may change between calls."""
        return self.list_objects(module_path, attributes, loop, limit, offset=offset).to_dict()

    def search_objects(
        self, module_path: str, query: str, attributes=DEFAULT_ATTRIBUTES,
        loop: str = "entire", limit: int = 250, offset: int = 0, case_sensitive: bool = False,
    ) -> dict:
        """Return a page of active objects matching a literal in any selected field."""
        if not isinstance(query, str):
            raise ValueError("Invalid DOORS search text.")
        names = _selected_names(attributes)
        body = object_page(
            module_path, names, loop, limit, offset, query=query, case_sensitive=case_sensitive,
        )
        lines = self._read_rows(body, "SEARCH_OBJECTS_DONE")
        return read_results.object_page(
            lines, limit, offset, lambda row: self.parse_object(row, names),
        ).to_dict()

    def list_baselines(self, module_path: str) -> list[dict]:
        """Return exact version designations and baseline metadata."""
        rows = self._read_rows(baselines.list_baselines(module_path), "LIST_BASELINES_DONE")
        return read_results.baseline_list(rows)

    def compare_baselines(
        self, module_path: str, from_baseline: str, to_baseline: str, attributes=DEFAULT_ATTRIBUTES,
    ) -> dict:
        """Diff active objects in two complete versions of the same module."""
        names = _selected_names(attributes)
        body = baselines.compare_baselines(module_path, from_baseline, to_baseline, names)
        rows = self._read_rows(body, "COMPARE_BASELINES_DONE")
        return baselines.comparison_result(
            rows, module_path, from_baseline, to_baseline, names,
            lambda row: self.parse_object(row, names),
        )

    def export_module(self, module_path: str, limit: int):
        """Return bounded module columns and rows without accepting arbitrary DXL."""

        result = self.run_dxl(builder_read.export_module(module_path, limit))
        self.raise_on_error(result)
        self.require_completion(result, "EXPORT_MODULE_DONE")
        columns = [
            decode_field(line.split("\t", 1)[1])
            for line in result.raw_lines
            if line.startswith("ATTRIBUTE\t")
        ]
        rows = [
            self.parse_object(line, columns).to_dict()
            for line in result.raw_lines
            if line.startswith("OBJECT\t")
        ]
        return {
            "columns": columns,
            "results": rows,
            "truncated": "TRUNCATED" in result.raw_lines,
            "attributes_truncated": "ATTRIBUTES_TRUNCATED" in result.raw_lines,
        }

    def list_attributes(self, module_path: str) -> list[str]:
        """Return a complete, bounded attribute-name list without object data."""
        result = self.run_dxl(builder_read.list_attributes(module_path))
        self.raise_on_error(result)
        self.require_completion(result, "LIST_ATTRIBUTES_DONE")
        lines = result.raw_lines[:-1]
        if len(lines) > builder_read.MAX_ATTRIBUTE_NAMES or any(
            not line.startswith("ATTRIBUTE\t") for line in lines
        ):
            raise DoorsDxlError("DOORS returned an invalid attribute list.")
        names = [self.parse_info(line) for line in lines]
        if len(names) != len(set(names)) or any(
            not name.strip() or len(name) > 256 or "\x00" in name for name in names
        ):
            raise DoorsDxlError("DOORS returned an invalid attribute list.")
        return sorted(names, key=str.casefold)

    def get_object(self, module_path: str, absolute_number: int, attributes):
        """Return one DOORS object by absolute number."""
        names = list(attributes)
        result = self.run_dxl(builder_read.get_object(module_path, absolute_number, names))
        self.raise_on_error(result)
        if len(result.raw_lines) != 1 or not result.raw_lines[0].startswith("OBJECT\t"):
            raise DoorsDxlError("DOORS returned an invalid object-detail result.")
        item = self.parse_object(result.raw_lines[0], names)
        if item.absolute_number != absolute_number:
            raise DoorsDxlError("DOORS returned a different object than requested.")
        return item

    def set_object_attributes(self, module_path: str, absolute_number: int, attributes):
        """Update scalar attributes on one DOORS object."""
        result = self.run_dxl(
            builder_write.set_object_attributes(module_path, absolute_number, attributes)
        )
        self.raise_on_error(result)
        if result.raw_lines != ("OK\tATTRIBUTES_SAVED",):
            raise DoorsDxlError("DOORS did not confirm saving the object attributes.")
        return result

    def _confirmed_write(self, body, marker) -> OperationResult:
        result = self.run_dxl(body)
        self.raise_on_error(result)
        if result.raw_lines != (f"OK\t{marker}",):
            raise DoorsDxlError("DOORS did not confirm saving the requested change.")
        return result

    def move_object(
        self, module_path: str, absolute_number: int, position: str,
        relative_absolute_number: int, *, confirm: bool = False,
    ) -> OperationResult:
        """Move a subtree in one exclusive module. Requires explicit confirmation."""
        body = builder_mutations.move_object(
            module_path, absolute_number, position, relative_absolute_number, confirm=confirm,
        )
        return self._confirmed_write(body, "OBJECT_MOVED")

    def delete_link(
        self, source_module_path: str, source_absolute_number: int, target_module_path: str,
        target_absolute_number: int, link_module_path: str, *, confirm: bool = False,
    ) -> OperationResult:
        """Delete exactly one confirmed link. Never retry an uncertain save automatically."""
        body = builder_mutations.delete_link(
            source_module_path, source_absolute_number, target_module_path, target_absolute_number,
            link_module_path, confirm=confirm,
        )
        return self._confirmed_write(body, "LINK_DELETED")

    def create_object(self, module_path: str, position: str, relative_number, attributes):
        """Create one DOORS object in a module."""
        body = builder_write.create_object(module_path, position, relative_number, attributes)
        result = self.run_dxl(body)
        self.raise_on_error(result)
        if (
            len(result.raw_lines) != 2
            or not result.raw_lines[0].startswith("CREATED\t")
            or result.raw_lines[1] != "OK\tOBJECT_CREATED"
        ):
            raise DoorsDxlError("DOORS did not confirm creating and saving the object.")
        return self.parse_created_object(result.raw_lines[0], attributes)

    def link_requirements(self, values):
        """Preview or create the fixed Requirement PoC links."""

        result = self.run_dxl(builder_link.link_requirements(**values))
        self.raise_on_error(result)
        self.require_completion(result, "REQUIREMENT_LINKER_DONE")
        groups: dict[str, list[str]] = {}
        matched = set()
        missing = set()
        summary = {}
        for line in result.raw_lines:
            if line.startswith("GROUP\t"):
                parts = line.split("\t")
                if len(parts) != 3:
                    raise DoorsDxlError("DOORS returned a malformed linker group.")
                _, key, requirement = parts
                groups.setdefault(decode_field(key) or "", []).append(
                    decode_field(requirement) or ""
                )
            elif line.startswith("TARGET\t"):
                matched.add(decode_field(line.split("\t", 1)[1]) or "")
            elif line.startswith("MISSING\t"):
                missing.add(decode_field(line.split("\t", 1)[1]) or "")
            elif line.startswith("SUMMARY\t"):
                summary = self.parse_link_summary(line)
        if not summary:
            raise DoorsDxlError("DOORS did not return the linker summary.")
        return {
            "type": "doors_requirement_linker",
            "schema_version": 1,
            "mode": "link" if values["activeness"] else "preview",
            "direction": values["direction"],
            "summary": summary,
            "groups": [
                {
                    "poc": key,
                    "requirements": requirements,
                    "target_found": key in matched,
                }
                for key, requirements in groups.items()
            ],
            "missing_targets": sorted(missing),
        }

    @staticmethod
    def parse_link_summary(line: str) -> dict[str, int]:
        """Parse the fixed bounded Linker summary row."""

        values = line.split("\t")[1:]
        if len(values) != 7:
            raise DoorsDxlError("DOORS returned a malformed linker summary.")
        try:
            counts = [int(value) for value in values]
            if any(value < 0 for value in counts):
                raise ValueError
        except ValueError as error:
            raise DoorsDxlError("DOORS returned a malformed linker summary.") from error
        return dict(
            zip(
                (
                    "reference_objects",
                    "groups",
                    "candidates",
                    "matched_targets",
                    "missing_targets",
                    "created_links",
                    "existing_links",
                ),
                counts,
            )
        )
    
    def get_attr(self, module_path: str, search_text: str):
        """Find one unambiguous object attribute by name fragment."""
        body = builder_read.get_attr(module_path, search_text)
        result = self.run_dxl(body)
        self.raise_on_error(result)
        self.require_completion(result, "ATTRIBUTE_FOUND")
        for line in result.raw_lines:
            if line.startswith("OBJECT\t"):
                return self.parse_info(line)
        raise DoorsOperationError("DOORS did not return the object.")

    
    def check_applicable_disciplines(self, module_path: str):
        """Return the bounded attributes used by the discipline check."""
        applicable_attr = self.get_attr(module_path, "Applicable")
        discipline_attr = self.get_attr(module_path, "Discipline")
        result = self.run_dxl(checklist.check_applicable_disciplines(
            module_path, applicable_attr, discipline_attr
        ))
        self.raise_on_error(result)
        self.require_completion(result, "DISCIPLINE_CHECK_DONE")
        return [
            self.parse_object(line, [applicable_attr, discipline_attr])
            for line in result.raw_lines if line.startswith("OBJECT\t")
        ]

    @staticmethod
    def require_completion(result: OperationResult, marker: str) -> None:
        """Reject partial rows or an unrelated OK response as an operation result."""
        if not result.raw_lines or result.raw_lines[-1] != f"OK\t{marker}":
            raise DoorsDxlError("DOORS did not confirm completion of the requested operation.", reason="incomplete_result")

    @staticmethod
    def parse_info(line: str) -> str:
        """Parse one line-oriented DOORS object result."""
        values = line.split("\t")
        if len(values) != 2 or not values[1] or decode_field(values[1]) is None:
            raise DoorsDxlError("DOORS returned a malformed attribute name.")
        return decode_field(values[1])

    @staticmethod
    def parse_object(line: str, attributes: Iterable[str]) -> DoorsObject:
        """Parse one line-oriented DOORS object result."""
        values = [decode_field(part) for part in line.split("\t")[1:]]
        names = list(attributes)
        if len(values) != 3 + len(names):
            raise DoorsDxlError("DOORS returned a malformed object row.")
        absolute_number, level = DoorsClient.parse_object_numbers(values)
        return DoorsObject(absolute_number, values[1] or "", level, dict(zip(names, values[3:])))

    @staticmethod
    def parse_created_object(line: str, attributes: dict) -> DoorsObject:
        """Parse one line-oriented created-object result."""
        values = [decode_field(part) for part in line.split("\t")[1:]]
        if len(values) != 3:
            raise DoorsDxlError("DOORS returned a malformed created-object row.")
        absolute_number, level = DoorsClient.parse_object_numbers(values)
        return DoorsObject(absolute_number, values[1] or "", level, attributes)

    @staticmethod
    def parse_object_numbers(values):
        """Reject corrupt object identities instead of publishing partial JSON."""
        absolute_number = read_results.integer(values[0], 1)
        level = read_results.integer(values[2]) if values[2] not in {None, ""} else None
        return absolute_number, level

    @staticmethod
    def raise_on_error(result: OperationResult) -> None:
        """Raise an operation error containing the DXL code and reason."""
        if result.ok:
            return
        _, code, detail = (result.message.split("\t", 2) + ["", ""])[:3]
        decoded_code = decode_field(code or "DXL_ERROR") or "DXL_ERROR"
        decoded_detail = decode_field(detail or "") or "No additional detail was returned."
        raise DoorsOperationError(
            f"DOORS operation failed ({decoded_code}): {decoded_detail}", code=decoded_code
        )
