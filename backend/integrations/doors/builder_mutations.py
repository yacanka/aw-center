"""Explicit internal writes. Never register these builders as read jobs."""

from .builder_common import DATABASE_PATH_DXL, open_named_module
from .builder_metadata import validate_database_path
from .builder_objects import validate_absolute_number
from .escape import dxl_quote


def _confirmed_write(module_path, confirm, prepare, mutate, marker):
    """Reject borrowed sessions and separate preflight errors from the one write."""
    if confirm is not True:
        raise ValueError("Explicit DOORS write confirmation is required.")
    validate_database_path(module_path)
    path = dxl_quote(module_path)
    return DATABASE_PATH_DXL + f'''
noError
{open_named_module(path, "edit", "awc_source_module")}
string awc_open_error = lastError
if (!null awc_open_error || null awc_source_module) {{
    if (awc_owns_awc_source_module && !null awc_source_module) close(awc_source_module, false)
    awc_error("OPEN_MODULE_EDIT", "")
}} else {{
    noError
    string awc_path = awc_database_path(name(awc_source_module), getParentFolder(awc_source_module))
    bool awc_ready = isEdit(awc_source_module) && !isBaseline(awc_source_module) &&
        type(awc_source_module) == "Formal" && awc_path == {path}
    string awc_check_error = lastError
    string awc_issue = null
    if (!null awc_check_error || !awc_ready) {{
        awc_issue = "OPEN_MODULE_EDIT"
    }} else {{
        noError
        {prepare}
        string awc_lookup_error = lastError
        if (!null awc_lookup_error) awc_issue = "PREFLIGHT_FAILED"
        if (null awc_issue) {{
            noError
            {mutate}
            if (!null lastError) awc_issue = "WRITE_FAILED"
        }}
        if (null awc_issue) {{
            noError
            save(awc_source_module)
            if (!null lastError) awc_issue = "SAVE_MODULE"
        }}
    }}
    noError
    bool awc_closed = close(awc_source_module, false)
    if (!null lastError || !awc_closed) awc_error("CLOSE_MODULE", "")
    else if (!null awc_issue) awc_error(awc_issue, "")
    else awc_ok("{marker}")
}}'''


def move_object(module_path, absolute_number, position, relative_absolute_number, *, confirm=False):
    """Move one subtree to a supported relative position in the current module."""
    validate_absolute_number(absolute_number)
    validate_absolute_number(relative_absolute_number)
    positions = {
        "after": "awc_relative",
        "below": "below awc_relative",
        "below_last": "last below awc_relative",
    }
    if position not in positions or absolute_number == relative_absolute_number:
        raise ValueError("Invalid DOORS move position or relative object.")
    prepare = f'''Object awc_moving = object({absolute_number}, awc_source_module)
        Object awc_relative = object({relative_absolute_number}, awc_source_module)
        if (null awc_moving || null awc_relative || isDeleted(awc_moving) || isDeleted(awc_relative)) {{
            awc_issue = "OBJECT_NOT_FOUND"
        }} else if (!canRead(awc_moving) || !canRead(awc_relative) || !canModify(awc_moving)) {{
            awc_issue = "MOVE_ACCESS"
        }} else if (table(awc_moving) || row(awc_moving) || cell(awc_moving) ||
                   table(awc_relative) || row(awc_relative) || cell(awc_relative)) {{
            awc_issue = "MOVE_TABLE"
        }} else {{
            Object awc_ancestor = awc_relative
            while (!null awc_ancestor) {{
                if (awc_ancestor == awc_moving) {{
                    awc_issue = "MOVE_CYCLE"
                    break
                }}
                awc_ancestor = parent(awc_ancestor)
            }}
        }}'''
    return _confirmed_write(
        module_path, confirm, prepare, f"move(awc_moving, {positions[position]})", "OBJECT_MOVED",
    )


def delete_link(
    source_module_path, source_absolute_number, target_module_path, target_absolute_number,
    link_module_path, *, confirm=False,
):
    """Match one current link by both endpoints and the concrete link module."""
    validate_database_path(target_module_path)
    validate_database_path(link_module_path)
    validate_absolute_number(source_absolute_number)
    validate_absolute_number(target_absolute_number)
    prepare = f'''Object awc_focus = object({source_absolute_number}, awc_source_module)
        Link awc_selected = null
        if (null awc_focus || isDeleted(awc_focus) || !canRead(awc_focus) || !canModify(awc_focus)) {{
            awc_issue = "OBJECT_NOT_FOUND"
        }} else {{
            int awc_matches = 0
            Link awc_link
            for awc_link in awc_focus -> {dxl_quote(link_module_path)} do {{
                if (targetAbsNo(awc_link) != {target_absolute_number}) continue
                ModuleVersion awc_target_version = targetVersion(awc_link)
                if (null awc_target_version || isBaseline(awc_target_version)) {{
                    awc_issue = "LINK_TARGET_INVALID"
                    break
                }}
                ModName_ awc_target = module(awc_target_version)
                Module awc_via = module(awc_link)
                if (null awc_target || isDeleted(awc_target) || null awc_via) {{
                    awc_issue = "LINK_TARGET_INVALID"
                    break
                }}
                if (awc_database_path(name(awc_target), getParentFolder(awc_target)) != {dxl_quote(target_module_path)}) continue
                if (awc_database_path(name(awc_via), getParentFolder(awc_via)) != {dxl_quote(link_module_path)}) continue
                awc_selected = awc_link
                awc_matches++
            }}
            if (awc_matches != 1) awc_issue = "LINK_NOT_UNIQUE"
            else if (!canDelete(awc_selected)) awc_issue = "LINK_ACCESS"
        }}'''
    # DOORS defers link deletion until script end. Flush outside the iterator
    # before saving the source, then require a clean close and exact receipt.
    return _confirmed_write(
        source_module_path, confirm, prepare, "delete(awc_selected)\n            flushDeletions", "LINK_DELETED",
    )
