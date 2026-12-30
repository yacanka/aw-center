"""Read-only DXL for hierarchy, current object history and traceability."""

from .builder_common import DATABASE_PATH_DXL, checked_module_read
from .builder_objects import validate_absolute_number, validate_page
from .escape import dxl_quote

MAX_SOURCE_MODULES = 64


def validate_database_path(path: str):
    """Require a concrete database-root path when matching an external identity."""
    if (
        not isinstance(path, str) or len(path) > 1024 or not path.startswith("/")
        or not path.isprintable() or "*" in path or "\\" in path
        or any(not part.strip() or part in {".", ".."} for part in path[1:].split("/"))
    ):
        raise ValueError("Provide an absolute DOORS path without wildcards.")


def list_projects(limit):
    validate_page(limit, 0)
    return DATABASE_PATH_DXL + rf'''
Project awc_project
int awc_count = 0
noError
for awc_project in database do {{
    awc_count++
    if (awc_count > {limit}) break
    string awc_path = awc_database_path(name(awc_project), getParentFolder(awc_project))
    awc_emit("PROJECT\t" (awc_escape(awc_path)))
}}
if (!null lastError) awc_error("READ_CATALOG", "")
else if (awc_count > {limit}) awc_error("READ_LIMIT", "")
else awc_ok("LIST_PROJECTS_DONE")'''


def list_modules(project_path, limit):
    validate_database_path(project_path)
    validate_page(limit, 0)
    return DATABASE_PATH_DXL + rf'''
noError
Project awc_project = project({dxl_quote(project_path)})
int awc_count = 0
if (!null awc_project && !isDeleted(awc_project)) {{
    Item awc_item
    for awc_item in awc_project do {{
        string awc_type = type(awc_item)
        if (awc_type != "Formal" && awc_type != "Link" && awc_type != "Descriptive") continue
        awc_count++
        if (awc_count > {limit}) break
        string awc_path = awc_database_path(name(awc_item), getParentFolder(awc_item))
        awc_emit("MODULE\t" (awc_escape(awc_path)) "\t" (awc_escape(awc_type)))
    }}
}}
if (!null lastError || null awc_project || isDeleted(awc_project)) awc_error("READ_CATALOG", "")
else if (awc_count > {limit}) awc_error("READ_LIMIT", "")
else awc_ok("LIST_MODULES_DONE")'''


def _object_read(module_path, absolute_number, body, marker, helpers=""):
    validate_absolute_number(absolute_number)
    lookup = f'''Object awc_focus = object({absolute_number}, module)
    if (null awc_focus || isDeleted(awc_focus) || !canRead(awc_focus)) {{
        awc_issue = "OBJECT_NOT_FOUND"
    }} else {{
        {body}
    }}'''
    return checked_module_read(module_path, lookup, marker, helpers)


def get_object_history(module_path, absolute_number, limit):
    validate_page(limit, 0)
    body = rf'''History awc_record
        int awc_count = 0
        for awc_record in awc_focus do {{
            if (awc_count >= {limit}) {{
                awc_issue = "READ_LIMIT"
                break
            }}
            HistoryType awc_kind = awc_record.type
            Date awc_date = awc_record.date
            string awc_name = null
            string awc_old = null
            string awc_new = null
            if (awc_kind == modifyObject) {{
                awc_name = awc_record.attrName
                if (!canRead(awc_focus.awc_name)) {{
                    awc_issue = "READ_ATTRIBUTE"
                    break
                }}
                awc_old = awc_record.plainOldValue
                awc_new = awc_record.plainNewValue
            }}
            awc_emit("HISTORY\t" (awc_escape(stringOf(awc_kind))) "\t" (intOf(awc_date) "") "\t" //-
                (awc_escape(awc_record.author)) "\t" (awc_escape(awc_name)) "\t" //-
                (awc_escape(awc_old)) "\t" (awc_escape(awc_new)))
            awc_count++
        }}'''
    return _object_read(module_path, absolute_number, body, "OBJECT_HISTORY_DONE")


# A Link iterator alone cannot see an incoming link from an unloaded source.
# ModName_ iteration sees those sources without changing their open modes.
PRELOAD_SOURCES = rf'''
        Skip awc_owned = create
        int awc_opened = 0
        ModName_ awc_source_ref
        for awc_source_ref in (awc_focus <- "*") do {{
            if (null awc_source_ref || isDeleted(awc_source_ref)) {{
                awc_issue = "READ_LINK"
                break
            }}
            ModuleVersion awc_source_version = moduleVersion(awc_source_ref)
            if (!null data(awc_source_version)) continue
            if (awc_opened >= {MAX_SOURCE_MODULES}) {{
                awc_issue = "READ_LIMIT"
                break
            }}
            Module awc_source = load(awc_source_version, false)
            if (null awc_source) {{
                awc_issue = "READ_LINK"
                break
            }}
            put(awc_owned, awc_opened, awc_source)
            awc_opened++
        }}'''

CLOSE_SOURCES = '''
        Module awc_loaded
        for awc_loaded in awc_owned do {
            if (!close(awc_loaded, false)) awc_issue = "CLOSE_MODULE"
        }
        delete awc_owned'''

LINK_HELPERS = DATABASE_PATH_DXL + r'''
bool awc_read_link(Link awc_link) {
    ModName_ awc_source = source(awc_link)
    ModName_ awc_target = target(awc_link)
    Module awc_relation = module(awc_link)
    if (null awc_source || null awc_target || null awc_relation) return false
    if (isDeleted(awc_source) || isDeleted(awc_target)) return false
    string awc_from = awc_database_path(name(awc_source), getParentFolder(awc_source))
    string awc_to = awc_database_path(name(awc_target), getParentFolder(awc_target))
    string awc_via = awc_database_path(name(awc_relation), getParentFolder(awc_relation))
    awc_emit("LINK\t" (awc_escape(awc_via)) "\t" (awc_escape(awc_from)) "\t" //-
        (sourceAbsNo(awc_link) "") "\t" (awc_escape(awc_to)) "\t" (targetAbsNo(awc_link) ""))
    return true
}'''


def object_links(module_path, absolute_number, limit, *, incoming):
    """Fetch current-version links only. Fail rather than skip unloaded sources."""
    validate_database_path(module_path)
    validate_page(limit, 0)
    body = f'''{PRELOAD_SOURCES if incoming else ""}
        if (null awc_issue) {{
            Link awc_link
            int awc_count = 0
            for awc_link in awc_focus {"<-" if incoming else "->"} "*" do {{
                if (awc_count >= {limit}) {{
                    awc_issue = "READ_LIMIT"
                    break
                }}
                if (!awc_read_link(awc_link)) {{
                    awc_issue = "READ_LINK"
                    break
                }}
                awc_count++
            }}
        }}
        {CLOSE_SOURCES if incoming else ""}'''
    marker = "INCOMING_LINKS_DONE" if incoming else "OUTGOING_LINKS_DONE"
    return _object_read(module_path, absolute_number, body, marker, LINK_HELPERS)
