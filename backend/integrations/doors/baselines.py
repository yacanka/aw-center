"""Read two immutable DOORS versions and compare only complete snapshots."""

import re

from .builder_common import checked_module_read
from .builder_objects import object_helpers
from .escape import decode_field, dxl_quote
from .exceptions import DoorsDxlError

MAX_BASELINES = 1000
MAX_SNAPSHOT_OBJECTS = 10_000
VERSION = re.compile(r"[0-9]{1,10}\.[0-9]{1,10}(?:\([^\x00-\x1f\x7f]+\))?")


def validate_versions(from_baseline, to_baseline):
    for version in (from_baseline, to_baseline):
        if not isinstance(version, str) or len(version) > 256 or not VERSION.fullmatch(version):
            raise ValueError("Use the exact version returned by list_baselines.")
    if from_baseline == to_baseline:
        raise ValueError("Select two different DOORS baselines.")


def list_baselines(module_path):
    """Extract metadata inside the Baseline iterator, where DOORS exposes it."""
    body = rf'''Baseline awc_baseline
    int awc_count = 0
    for awc_baseline in module do {{
        if (awc_count >= {MAX_BASELINES}) {{
            awc_issue = "BASELINE_LIMIT"
            break
        }}
        ModuleVersion awc_version = moduleVersion(awc_ref_module, awc_baseline)
        if (null awc_version || !baselineExists(awc_version)) {{
            awc_issue = "BASELINE_NOT_FOUND"
            break
        }}
        awc_emit("BASELINE\t" (awc_escape(versionString(awc_version))) "\t" //-
            (major(awc_baseline) "") "\t" (minor(awc_baseline) "") "\t" //-
            (awc_escape(suffix(awc_baseline))) "\t" (awc_escape(user(awc_baseline))) "\t" //-
            (intOf(dateOf(awc_baseline)) "") "\t" (awc_escape(annotation(awc_baseline))))
        awc_count++
    }}'''
    return checked_module_read(module_path, body, "LIST_BASELINES_DONE")


SNAPSHOT_HELPERS = rf'''
string awc_read_snapshot(Module awc_snapshot, string awc_expected) {{
    if (!isBaseline(awc_snapshot)) return "BASELINE_NOT_FOUND"
    if (versionString(moduleVersion(awc_snapshot)) != awc_expected) return "BASELINE_NOT_FOUND"
    if (!awc_valid_columns(awc_snapshot)) return "ATTRIBUTE_NOT_FOUND"
    Object awc_object
    int awc_count = 0
    Buffer awc_row = create
    string awc_problem = null
    for awc_object in entire(awc_snapshot) do {{
        if (isDeleted(awc_object)) continue
        if (awc_count >= {MAX_SNAPSHOT_OBJECTS}) {{
            awc_problem = "SNAPSHOT_LIMIT"
            break
        }}
        bool awc_match = true
        awc_row = ""
        if (!awc_read_row(awc_object, awc_row, awc_match)) {{
            awc_problem = "READ_ATTRIBUTE"
            break
        }}
        awc_emit(stringOf(awc_row))
        awc_count++
    }}
    delete awc_row
    if (null awc_problem) awc_emit("SNAPSHOT\t" (awc_escape(awc_expected)) "\t" (awc_count ""))
    return awc_problem
}}

string awc_snapshot_version(Module awc_current, ModName_ awc_ref, string awc_expected) {{
    ModuleVersion awc_version = null
    Baseline awc_baseline
    for awc_baseline in awc_current do {{
        ModuleVersion awc_candidate = moduleVersion(awc_ref, awc_baseline)
        if (null awc_candidate) return "BASELINE_NOT_FOUND"
        if (versionString(awc_candidate) != awc_expected) continue
        if (!null awc_version) return "BASELINE_AMBIGUOUS"
        awc_version = awc_candidate
    }}
    if (null awc_version || !baselineExists(awc_version)) return "BASELINE_NOT_FOUND"
    Module awc_snapshot = data(awc_version)
    bool awc_owned = null awc_snapshot
    if (awc_owned) awc_snapshot = load(awc_version, false)
    if (null awc_snapshot) return "BASELINE_NOT_FOUND"
    string awc_problem = awc_read_snapshot(awc_snapshot, awc_expected)
    if (awc_owned && !close(awc_snapshot, false)) return "CLOSE_MODULE"
    return awc_problem
}}'''


def compare_baselines(module_path, from_baseline, to_baseline, attributes):
    """Read both snapshots in one desktop call, never substituting a live module."""
    validate_versions(from_baseline, to_baseline)
    body = f'''awc_issue = awc_snapshot_version(module, awc_ref_module, {dxl_quote(from_baseline)})
    if (null awc_issue) awc_issue = awc_snapshot_version(module, awc_ref_module, {dxl_quote(to_baseline)})'''
    return checked_module_read(
        module_path, body, "COMPARE_BASELINES_DONE", object_helpers(attributes) + SNAPSHOT_HELPERS,
    )


def _read_snapshot(lines, version, parse_object):
    """Require a unique positive identity per row and a matching terminal count."""
    rows = {}
    for line in lines:
        if line.startswith("SNAPSHOT\t"):
            fields = line.split("\t")
            if len(fields) == 3 and decode_field(fields[1]) == version and fields[2] == str(len(rows)):
                return rows
            break
        if not line.startswith("OBJECT\t") or len(rows) >= MAX_SNAPSHOT_OBJECTS:
            break
        item = parse_object(line)
        if item.absolute_number in rows:
            break
        rows[item.absolute_number] = item
    raise DoorsDxlError("DOORS returned an incomplete or inconsistent baseline snapshot.")


def comparison_result(lines, module_path, from_baseline, to_baseline, attributes, parse_object):
    """Compare active object values by absolute number, independent of display order."""
    stream = iter(lines)
    before = _read_snapshot(stream, from_baseline, parse_object)
    after = _read_snapshot(stream, to_baseline, parse_object)
    if next(stream, None) is not None:
        raise DoorsDxlError("Unexpected data after the second snapshot.")
    added = [after[key].to_dict() for key in sorted(after.keys() - before.keys())]
    deleted = [before[key].to_dict() for key in sorted(before.keys() - after.keys())]
    changed = []
    common = before.keys() & after.keys()
    for key in sorted(common):
        old, new = before[key].attributes, after[key].attributes
        fields = {
            name: {"before": old[name], "after": new[name]}
            for name in attributes if old[name] != new[name]
        }
        if fields:
            changed.append({"absolute_number": key, "fields": fields})
    return {
        "type": "doors_baseline_comparison",
        "schema_version": 1,
        "module_path": module_path,
        "from_baseline": from_baseline,
        "to_baseline": to_baseline,
        "attributes": list(attributes),
        "complete": True,
        "summary": {
            "before": len(before), "after": len(after), "added": len(added),
            "deleted": len(deleted), "changed": len(changed), "unchanged": len(common) - len(changed),
        },
        "added": added,
        "deleted": deleted,
        "changed": changed,
    }
