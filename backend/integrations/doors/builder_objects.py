"""Bounded object traversal shared by pages, literal search and baseline reads."""

from .builder_common import checked_module_read
from .escape import dxl_quote

DEFAULT_ATTRIBUTES = ("Object Heading", "Object Text")
MAX_PAGE_SIZE = 1000
MAX_ABSOLUTE_NUMBER = 2_147_483_647


def validate_attributes(attributes):
    if isinstance(attributes, str) or not 1 <= len(attributes) <= 50:
        raise ValueError("Expected between 1 and 50 DOORS attributes.")
    if any(
        not isinstance(name, str) or not name.strip() or len(name) > 256 or "\x00" in name
        for name in attributes
    ):
        raise ValueError("Invalid DOORS attribute name.")
    if len({name.casefold() for name in attributes}) != len(attributes):
        raise ValueError("DOORS attribute names must be unique.")


def validate_page(limit: int, offset: int):
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError("Invalid DOORS page size.")
    if type(offset) is not int or not 0 <= offset <= MAX_ABSOLUTE_NUMBER:
        raise ValueError("Invalid DOORS page offset.")


def validate_absolute_number(number: int):
    if type(number) is not int or not 1 <= number <= MAX_ABSOLUTE_NUMBER:
        raise ValueError("Invalid DOORS absolute number.")


def object_helpers(attributes, query=None, case_sensitive=False):
    """Validate definitions even when there are no objects to read."""
    validate_attributes(attributes)
    columns = ", ".join(dxl_quote(name) for name in attributes)
    match = ""
    if query is not None:
        if not isinstance(query, str) or not query.strip() or len(query) > 1024 or "\x00" in query:
            raise ValueError("Invalid DOORS search text.")
        if not isinstance(case_sensitive, bool):
            raise ValueError("Invalid DOORS search options.")
        match = f'''int awc_start, awc_length
        if (findPlainText(awc_value, {dxl_quote(query)}, awc_start, awc_length, {str(case_sensitive).lower()})) awc_match = true'''
    return rf'''
string awc_columns[] = {{{columns}}}

bool awc_valid_columns(Module awc_source) {{
    int awc_i
    for (awc_i = 0; awc_i < {len(attributes)}; awc_i++) {{
        string awc_name = awc_columns[awc_i]
        if (awc_name == "Object Number" || awc_name == "Absolute Number") continue
        AttrDef awc_def = find(awc_source, awc_name)
        if (null awc_def || !awc_def.object) return false
    }}
    return true
}}

bool awc_read_row(Object awc_object, Buffer awc_row, bool &awc_match) {{
    if (!canRead(awc_object)) return false
    awc_row += "OBJECT\t" (awc_object."Absolute Number" "") "\t" (awc_escape(identifier(awc_object))) "\t" (level(awc_object) "")
    int awc_i
    for (awc_i = 0; awc_i < {len(attributes)}; awc_i++) {{
        string awc_name = awc_columns[awc_i]
        string awc_value = ""
        if (awc_name == "Object Number") {{
            awc_value = number(awc_object)
        }} else {{
            if (!canRead(awc_object.awc_name)) return false
            awc_value = awc_object.awc_name ""
        }}
        {match}
        awc_row += "\t" awc_escape(awc_value)
    }}
    return true
}}'''


def object_page(module_path, attributes, loop, limit, offset, *, query=None, case_sensitive=False):
    """Count eligible objects in iterator order, stopping on the first extra match."""
    validate_page(limit, offset)
    if loop not in {"module", "entire", "all", "document"}:
        raise ValueError("Unsupported DOORS object loop.")
    iterable = "module" if loop == "module" else f"{loop}(module)"
    searching = query is not None
    # Listing skips prior positions without reading their attributes. Search
    # offsets count only matching rows, and exclude tombstones even in entire().
    advance = f'''awc_seen++
            if (awc_seen <= {offset}) continue
            if (awc_count >= {limit}) break'''
    body = f'''if (!awc_valid_columns(module)) {{
        awc_issue = "ATTRIBUTE_NOT_FOUND"
    }} else {{
        Object awc_object
        int awc_count = 0
        int awc_seen = 0
        Buffer awc_row = create
        for awc_object in {iterable} do {{
            {"if (isDeleted(awc_object)) continue" if searching else advance}
            awc_row = ""
            bool awc_match = {"false" if searching else "true"}
            if (!awc_read_row(awc_object, awc_row, awc_match)) {{
                awc_issue = "READ_ATTRIBUTE"
                break
            }}
            if (!awc_match) continue
            {advance if searching else ""}
            awc_emit(stringOf(awc_row))
            awc_count++
        }}
        delete awc_row
        if (awc_seen - {offset} > awc_count) awc_emit("TRUNCATED")
    }}'''
    return checked_module_read(
        module_path, body, "SEARCH_OBJECTS_DONE" if searching else "LIST_OBJECTS_DONE",
        object_helpers(attributes, query, case_sensitive),
    )
