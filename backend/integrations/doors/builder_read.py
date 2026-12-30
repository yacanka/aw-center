"""Read-only DXL builders for the DOORS adapter."""

from collections.abc import Iterable

from django.conf import settings

from .builder_common import DATABASE_PATH_DXL, open_module, attribute_fragments
from .builder_objects import object_page
from .escape import dxl_quote

# Attribute discovery does not read object values or use the export column limit.
MAX_ATTRIBUTE_NAMES = 1000

ATTRIBUTES_TEMPLATE = r'''
noError
{open_statement}
string awc_open_error = lastError
if (!null awc_open_error || null module) {{
    awc_error("OPEN_MODULE", awc_open_error)
}} else {{
    AttrDef awc_attribute
    // Object Number is a pseudo attribute, absent from the AttrDef iterator.
    awc_emit("ATTRIBUTE\tObject Heading")
    awc_emit("ATTRIBUTE\tObject Number")
    awc_emit("ATTRIBUTE\tAbsolute Number")
    int awc_count = 3
    bool awc_truncated = false
    noError
    for awc_attribute in module do {{
        if (!awc_attribute.object) continue
        if (awc_attribute.name == "Object Heading" || awc_attribute.name == "Object Number" || awc_attribute.name == "Absolute Number") continue
        if (awc_count >= {limit}) {{
            awc_truncated = true
            break
        }}
        awc_emit("ATTRIBUTE\t" (awc_escape(awc_attribute.name)))
        awc_count++
    }}
    string awc_read_error = lastError
    if (awc_owns_module) close(module, false)
    if (!null awc_read_error) awc_error("READ_ATTRIBUTE", "Attribute definitions could not be read")
    else if (awc_truncated) awc_error("ATTRIBUTE_LIMIT", "Attribute discovery limit exceeded")
    else awc_ok("LIST_ATTRIBUTES_DONE")
}}
'''.strip()

CHECK_TEMPLATE = r'''
noError
{open_statement}
string awc_open_error = lastError
if (!null awc_open_error || null module) {{
    awc_error("OPEN_MODULE", awc_open_error)
}} else {{
    awc_ok("MODULE_OPENED")
    if (awc_owns_module) close(module, false)
}}
'''.strip()

GET_TEMPLATE = r'''
noError
{open_statement}
string awc_open_error = lastError
if (!null awc_open_error || null module) {{
    awc_error("OPEN_MODULE", awc_open_error)
}} else {{
    {declarations}
    Object object = object({absolute_number}, module)
    if (null object) {{
        awc_error("OBJECT_NOT_FOUND", "Object was not found")
    }} else {{
        awc_emit("OBJECT\t" (object."Absolute Number" "") "\t" (awc_escape(identifier(object))"") "\t" (level(object) "") {fields})
    }}
    if (awc_owns_module) close(module, false)
}}
'''.strip()

GET_ATTR = r'''
noError
{open_statement}
string awc_open_error = lastError
if (!null awc_open_error || null module) {{
    awc_error("OPEN_MODULE", awc_open_error)
}} else {{
    AttrDef awc_attribute
    int awc_offset, awc_length
    int awc_matches = 0
    string awc_name = ""
    for awc_attribute in module do {{
        if (!awc_attribute.object) continue
        if (findPlainText(awc_attribute.name, {search_text}, awc_offset, awc_length, {case_sensitive})) {{
            awc_name = awc_attribute.name
            awc_matches++
        }}
    }}
    if (awc_owns_module) close(module, false)
    if (awc_matches == 1) {{
        awc_emit("OBJECT\t" awc_escape(awc_name))
        awc_ok("ATTRIBUTE_FOUND")
    }} else if (awc_matches > 1) {{
        awc_error("ATTRIBUTE_AMBIGUOUS", "More than one object attribute matches")
    }} else {{
        awc_error("ATTRIBUTE_NOT_FOUND", "Object attribute was not found")
    }}
}}
'''

EXPORT_MODULE_TEMPLATE = r'''
string awc_export_value(Object awc_source, AttrDef awc_definition) {{
    string awc_name = awc_definition.name
    string awc_value = awc_source.awc_name ""
    if (null awc_value || awc_value == "") return awc_value
    AttrType awc_type = awc_definition.type
    if (null awc_type) return awc_value
    if (awc_type.type != attrDate) return awc_value

    // Read the typed value; localized display text is not an import format.
    Date awc_date = awc_source.awc_name
    if (null awc_date) return awc_value
    return stringOf(awc_date, "yyyy-MM-dd")
}}

noError
{open_statement}
string awc_open_error = lastError
if (!null awc_open_error || null module) {{
    awc_error("OPEN_MODULE", awc_open_error)
}} else {{
    AttrDef awc_attribute
    int awc_attribute_count = 0
    for awc_attribute in module do {{
        if (!awc_attribute.object) continue
        if (awc_attribute_count >= {attribute_limit}) {{
            awc_emit("ATTRIBUTES_TRUNCATED")
            break
        }}
        awc_emit("ATTRIBUTE\t" awc_escape(awc_attribute.name))
        awc_attribute_count++
    }}

    // Keep the built-in object property available for AttrDef.object below.
    Object awc_object
    int awc_count = 0
    for awc_object in module do {{
        if (awc_count >= {row_limit}) {{
            awc_emit("TRUNCATED")
            break
        }}
        Buffer awc_row = create
        awc_row += "OBJECT\t" (awc_object."Absolute Number" "") "\t" (awc_escape(identifier(awc_object))) "\t" (level(awc_object) "")
        awc_attribute_count = 0
        for awc_attribute in module do {{
            if (!awc_attribute.object) continue
            if (awc_attribute_count >= {attribute_limit}) break
            string awc_value = awc_export_value(awc_object, awc_attribute)
            awc_row += "\t" awc_escape(awc_value)
            awc_attribute_count++
        }}
        awc_emit(stringOf(awc_row))
        delete awc_row
        awc_count++
    }}
    if (awc_owns_module) close(module, false)
    awc_ok("EXPORT_MODULE_DONE")
}}
'''.strip()


def check_module(module_path: str, mode: str = "read") -> str:
    """Build DXL that checks whether a module can be opened."""
    return CHECK_TEMPLATE.format(open_statement=open_module(module_path, mode))


def verify_export_target(module_path: str) -> str:
    """Collect identity and the absolute path in the same read-only desktop call."""
    return DATABASE_PATH_DXL + rf'''
noError
{open_module(module_path, "read")}
string awc_open_error = lastError
if (!null awc_open_error || null module) {{
    awc_error("OPEN_MODULE", "")
}} else {{
    noError
    string awc_db = getDatabaseIdentifier()
    string awc_path = awc_database_path(name(module), getParentFolder(module))
    Item awc_item = item(awc_path)
    bool awc_valid = !null awc_item && !isDeleted(awc_item) && type(awc_item) == "Formal"
    if (awc_owns_module) {{
        bool awc_closed = close(module, false)
        if (!awc_closed) awc_valid = false
    }}
    if (!null lastError || !awc_valid || awc_path != {dxl_quote(module_path)} || null awc_db) {{
        awc_error("OPEN_MODULE", "")
    }} else {{
        awc_emit("TARGET\t" (awc_escape(awc_db)) "\t" (awc_escape(awc_path)))
        awc_ok("TARGET_VERIFIED")
    }}
}}
'''


def list_attributes(module_path: str) -> str:
    """Read only object attribute names; reject an incomplete discovery list."""
    return ATTRIBUTES_TEMPLATE.format(
        open_statement=open_module(module_path, "read"), limit=MAX_ATTRIBUTE_NAMES,
    )


def list_objects(module_path: str, attributes: Iterable[str], loop: str, limit: int, offset: int = 0) -> str:
    """List a bounded page, preserving the selected DOORS iterator."""
    return object_page(module_path, list(attributes), loop, limit, offset)


def get_object(module_path: str, absolute_number: int, attributes: Iterable[str]) -> str:
    """Build DXL that reads one object and selected attributes."""
    declarations, fields, _ = attribute_fragments(attributes)
    fields = "".join(f' "\\t" ({field}"")' for field in fields)
    return GET_TEMPLATE.format(
        open_statement=open_module(module_path, "read"),
        declarations=declarations,
        absolute_number=int(absolute_number),
        fields=fields,
    )


def get_attr(module_path: str, search_text: str, case_sensitive: bool = False) -> str:
    """Build bounded DXL that lists module objects."""
    return GET_ATTR.format(
        open_statement=open_module(module_path, "read"),
        search_text=dxl_quote(search_text),
        case_sensitive="true" if case_sensitive else "false"
    )


def export_module(module_path: str, row_limit: int, attribute_limit: int | None = None) -> str:
    """Build an export bounded by MAX_DOORS_COLUMNS or a smaller explicit limit."""

    if attribute_limit is None:
        attribute_limit = settings.MAX_DOORS_COLUMNS
    if not 1 <= int(attribute_limit) <= settings.MAX_DOORS_COLUMNS:
        raise ValueError("Unsupported DOORS attribute limit.")
    return EXPORT_MODULE_TEMPLATE.format(
        open_statement=open_module(module_path, "read"),
        row_limit=int(row_limit),
        attribute_limit=int(attribute_limit),
    )
