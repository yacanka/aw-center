"""Render the allowlisted DXL used by the Compliance export adapter."""

from .escape import dxl_quote


TARGET_HELPERS = r'''
void awc_export_error(string code) {
    if (awc_effect_possible && (code == "EXPORT_TARGET_UNAVAILABLE" || code == "EXPORT_WRITE_DENIED")) {
        // A new module can already exist even when its schema or access
        // check fails. The job must not report such a failure as pre-write.
        code = "EXPORT_OBJECT_WRITE_FAILED"
    }
    awc_error(code, "")
}

string awc_database_path(string item_name, Folder ancestor) {
    // fullName starts at the nearest project. Walk parent folders to make
    // comparisons and receipts unambiguous across nested projects.
    if (null ancestor) {
        return "/"
    }
    string absolute_path = "/" item_name
    while (!null ancestor) {
        Folder next_ancestor = getParentFolder(ancestor)
        if (null next_ancestor) {
            break
        }
        absolute_path = "/" (name(ancestor)) absolute_path
        ancestor = next_ancestor
    }
    return absolute_path
}

bool awc_find_target(Item &folder_item, Item &target_item) {
    noError
    folder_item = item(awc_parent_path)
    if (!null folder_item) {
        target_item = item(awc_target_path)
    }
    if (!null lastError || null folder_item || isDeleted(folder_item) || !canRead(folder_item) ||
            awc_database_path(name(folder_item), getParentFolder(folder_item)) != awc_parent_path) {
        awc_export_error("EXPORT_TARGET_UNAVAILABLE")
        return false
    }
    string folder_type = type(folder_item)
    if (folder_type != "Folder" && folder_type != "Project") {
        awc_export_error("EXPORT_TARGET_UNAVAILABLE")
        return false
    }
    if (null target_item) {
        // The ordinary item lookup does not distinguish a hidden item from an
        // absent one. Recognize visible deleted entries and let DOORS reject
        // any inaccessible name collision on create. Never open on create failure.
        noError
        Folder parent_folder = folder(awc_parent_path)
        if (!null lastError || null parent_folder || !canCreate(folder_item)) {
            awc_export_error("EXPORT_TARGET_UNAVAILABLE")
            return false
        }
        Item candidate
        for candidate in all parent_folder do {
            if (name(candidate) == awc_target_name) {
                awc_export_error("EXPORT_TARGET_UNAVAILABLE")
                return false
            }
        }
        return true
    }
    if (isDeleted(target_item) || !canRead(target_item) ||
            awc_database_path(name(target_item), getParentFolder(target_item)) != awc_target_path) {
        awc_export_error("EXPORT_TARGET_UNAVAILABLE")
        return false
    }
    if (type(target_item) != "Formal") {
        awc_export_error("EXPORT_TARGET_INCOMPATIBLE")
        return false
    }
    return true
}

bool awc_close_export(Module target) {
    noError
    bool closed = close(target, false)
    if (!null lastError || !closed) {
        awc_export_error("EXPORT_CLOSE_FAILED")
        return false
    }
    return true
}

string awc_field_kind(AttrDef definition) {
    if (null definition) {
        return "missing"
    }
    if (!definition.object || !definition.useraccess || definition.dxl) {
        return "incompatible"
    }
    AttrType attribute_type = definition.type
    if (null attribute_type) {
        return "incompatible"
    }
    if (attribute_type.type == attrText) {
        return "text"
    }
    if (attribute_type.type == attrString) {
        return "string"
    }
    if (attribute_type.type == attrInteger) {
        return "integer"
    }
    if (attribute_type.type == attrDate) {
        return "date"
    }
    return "incompatible"
}

bool awc_load_schema(Module target, bool emit_schema) {
    int field_no
    for (field_no = 0; field_no < awc_field_count; field_no++) {
        noError
        AttrDef definition = find(target, awc_field_names[field_no])
        string actual = awc_field_kind(definition)
        if (!null definition && definition.name != awc_field_names[field_no]) {
            actual = "incompatible"
        }
        if (!null lastError) {
            awc_export_error("EXPORT_TARGET_UNAVAILABLE")
            return false
        }
        awc_actual_kinds[field_no] = actual
        if (emit_schema && actual != "missing") {
            awc_emit("FIELD\t" awc_field_keys[field_no] "\t" actual)
        }
    }
    return true
}

string awc_read_value(Object target_object, int field_no) {
    string attribute_name = awc_field_names[field_no]
    if (awc_field_kinds[field_no] == "string" || awc_field_kinds[field_no] == "text") {
        return getBoundedAttr(target_object.attribute_name, awc_value_limit + 1)
    }
    string value = target_object.attribute_name ""
    if (null value || value == "") {
        return ""
    }
    if (awc_field_kinds[field_no] == "date") {
        Date day = target_object.attribute_name
        return stringOf(day, "yyyy-MM-dd")
    }
    return value
}

bool awc_pack_row(Object target_object, string &packed) {
    if (!canRead(target_object)) {
        return false
    }
    Buffer values = create
    int field_no
    for (field_no = 0; field_no < awc_field_count; field_no++) {
        values += "\t"
        if (awc_actual_kinds[field_no] != awc_field_kinds[field_no]) {
            // Include the original Responsible String value in the read snapshot.
            // Writes still require an exact match to the reviewed schema.
            if (awc_field_keys[field_no] != "responsible" || awc_actual_kinds[field_no] != "string" || awc_field_kinds[field_no] != "text") {
                continue
            }
        }
        noError
        string attribute_name = awc_field_names[field_no]
        bool readable = canRead(target_object.attribute_name)
        string value = ""
        if (readable) {
            value = awc_read_value(target_object, field_no)
        }
        if (!null lastError || !readable) {
            delete values
            return false
        }
        if (length(value) > awc_value_limit) {
            awc_check_limit_reached = true
            delete values
            return false
        }
        if (!null value && value != "") {
            values += awc_escape(value)
        }
    }
    packed = stringOf(values)
    delete values
    return true
}

bool awc_can_soft_delete(Object target_object, bool check_delete_access) {
    // Refuse hierarchical or linked objects, even when all their visible
    // children are managed. Include incoming refs to unloaded source modules.
    // The Object canDelete permission check requires exclusive edit access.
    if (check_delete_access) {
        bool delete_access = canDelete(target_object)
        if (!delete_access) {
            return false
        }
    }
    if (!leaf(target_object)) {
        return false
    }
    LinkRef incoming
    for incoming in target_object <- "*" do {
        return false
    }
    Link outgoing
    for outgoing in target_object -> "*" do {
        return false
    }
    ExternalLink external_link
    for external_link in target_object <- "" do {
        return false
    }
    for external_link in target_object -> "" do {
        return false
    }
    return true
}

bool awc_scan_target(Module target, bool emit_rows, Skip expected_rows, int expected_count, Object &tail) {
    Object target_object
    int row_count = 0
    int scanned = 0
    int output_size = 0
    for target_object in entire(target) do {
        scanned++
        if (scanned > awc_scan_limit) {
            awc_export_error("EXPORT_TARGET_LIMIT")
            return false
        }
        if (isDeleted(target_object)) {
            continue
        }
        if (level(target_object) == 1) {
            tail = target_object
        }
        if (table(target_object) || row(target_object) || cell(target_object)) {
            continue
        }
        row_count++
        if (row_count > awc_row_limit) {
            awc_export_error("EXPORT_TARGET_LIMIT")
            return false
        }
        string packed = ""
        if (!awc_pack_row(target_object, packed)) {
            if (awc_check_limit_reached) {
                awc_export_error("EXPORT_TARGET_LIMIT")
            } else {
                awc_export_error("EXPORT_TARGET_UNAVAILABLE")
            }
            return false
        }
        int number = target_object."Absolute Number"
        if (emit_rows) {
            output_size += length(packed) + 32
            if (output_size > awc_output_limit) {
                awc_export_error("EXPORT_TARGET_LIMIT")
                return false
            }
            noError
            bool allowed = awc_can_soft_delete(target_object, false)
            if (!null lastError) {
                allowed = false
            }
            string delete_flag = "0"
            if (allowed) {
                delete_flag = "1"
            }
            awc_emit("ROW\t" number "\t" delete_flag packed)
        } else {
            string before = ""
            if (!find(expected_rows, number, before) || packed != before) {
                awc_export_error("EXPORT_TARGET_STALE")
                return false
            }
        }
    }
    if (!emit_rows && expected_count != row_count) {
        awc_export_error("EXPORT_TARGET_STALE")
        return false
    }
    return true
}
'''.strip()


READ_OPERATION = r'''
void awc_read_target() {
    if (awc_database == "" || !awc_database_allowed()) {
        awc_export_error("EXPORT_TARGET_UNAVAILABLE")
        return
    }
    Item folder_item = null
    Item target_item = null
    if (!awc_find_target(folder_item, target_item)) {
        return
    }
    string parent_id = qualifiedUniqueID(folder_item)
    if (null target_item) {
        awc_emit("TARGET\tABSENT\t" (awc_escape(awc_database)) "\t" (awc_escape(parent_id))
            "\t\t" (awc_escape(awc_target_path)))
        awc_ok("COMPLIANCE_TARGET_READ")
        return
    }
    ModName_ reference = module(awc_target_path)
    if (null reference) {
        awc_export_error("EXPORT_TARGET_UNAVAILABLE")
        return
    }
    bool owns_target = !open(reference)
    Module target = null
    noError
    if (owns_target) {
        target = read(awc_target_path, false, true)
    } else {
        target = data(moduleVersion(reference))
    }
    string open_error = lastError
    if (!null open_error || null target) {
        awc_export_error("EXPORT_TARGET_UNAVAILABLE")
        return
    }
    bool complete = false
    string module_path = awc_database_path(name(target), getParentFolder(target))
    if (module_path != awc_target_path || qualifiedUniqueID(target) != qualifiedUniqueID(target_item)) {
        awc_export_error("EXPORT_TARGET_STALE")
    } else if (unsaved(target)) {
        awc_export_error("EXPORT_TARGET_OPEN")
    } else {
        awc_emit("TARGET\tEXISTS\t" (awc_escape(awc_database)) "\t" (awc_escape(parent_id))
            "\t" (awc_escape(qualifiedUniqueID(target))) "\t" (awc_escape(module_path)))
        if (awc_load_schema(target, true)) {
            Object tail = null
            Skip unused = create
            complete = awc_scan_target(target, true, unused, 0, tail)
            delete unused
        }
    }
    if (owns_target && !awc_close_export(target)) {
        return
    }
    if (complete) {
        awc_ok("COMPLIANCE_TARGET_READ")
    }
}
awc_read_target()
'''.strip()


WRITE_HELPERS = r'''
bool awc_schema_matches() {
    int field_no
    for (field_no = 0; field_no < awc_field_count; field_no++) {
        string actual = awc_actual_kinds[field_no]
        if (actual != awc_expected_kinds[field_no]) {
            awc_export_error("EXPORT_TARGET_STALE")
            return false
        }
        if (actual != "missing" && actual != awc_field_kinds[field_no]) {
            awc_export_error("EXPORT_TARGET_INCOMPATIBLE")
            return false
        }
    }
    return true
}

bool awc_create_missing_fields(Module target) {
    current = target
    int field_no
    for (field_no = 0; field_no < awc_field_count; field_no++) {
        if (awc_actual_kinds[field_no] != "missing") {
            continue
        }
        string attribute_name = awc_field_names[field_no]
        string type_name = awc_type_names[field_no]
        noError
        AttrDef definition = create object type type_name attribute attribute_name
        string create_error = lastError
        if (!null create_error || null definition || awc_field_kind(definition) != awc_field_kinds[field_no]) {
            awc_export_error("EXPORT_SCHEMA_WRITE_FAILED")
            return false
        }
        awc_actual_kinds[field_no] = awc_field_kinds[field_no]
    }
    return true
}

bool awc_update_access(Object target_object, string attribute_name, string value, int field_no) {
    if (awc_actual_kinds[field_no] == "missing") {
        return true
    }
    noError
    AttrDef definition = find(module(target_object), attribute_name)
    bool writable = canWrite(target_object.attribute_name)
    bool valid_value = true
    if (value != "" && awc_field_kinds[field_no] == "date") {
        Date parsed = date(value, "yyyy-MM-dd")
        valid_value = !null parsed && stringOf(parsed, "yyyy-MM-dd") == value
        AttrType date_type = definition.type
        if (valid_value && date_type.minValue) {
            Date minimum = date_type.minValue
            valid_value = parsed >= minimum
        }
        if (valid_value && date_type.maxValue) {
            Date maximum = date_type.maxValue
            valid_value = parsed <= maximum
        }
    } else if (value != "") {
        valid_value = attributeValue(definition, value)
    }
    return null lastError && writable && valid_value
}

bool awc_delete_access(Object target_object) {
    noError
    bool allowed = !null target_object && awc_can_soft_delete(target_object, true)
    return null lastError && allowed
}

bool awc_write_values(Object target_object, int indices[], string values[], int size) {
    int index
    for (index = 0; index < size; index++) {
        int field_no = indices[index]
        string attribute_name = awc_field_names[field_no]
        string value = values[index]
        if (!awc_update_access(target_object, attribute_name, value, field_no)) {
            awc_export_error("EXPORT_OBJECT_WRITE_FAILED")
            return false
        }
        noError
        if (awc_field_kinds[field_no] == "date" && value != "") {
            Date parsed = date(value, "yyyy-MM-dd")
            string parse_error = lastError
            if (!null parse_error || null parsed || stringOf(parsed, "yyyy-MM-dd") != value) {
                awc_export_error("EXPORT_OBJECT_WRITE_FAILED")
                return false
            }
            noError
            target_object.attribute_name = parsed
        } else {
            target_object.attribute_name = value
        }
        string write_error = lastError
        if (!null write_error) {
            awc_export_error("EXPORT_OBJECT_WRITE_FAILED")
            return false
        }
    }
    return true
}

Object awc_append_row(Module target, Object tail) {
    noError
    Object created = null
    if (null tail) {
        created = create(target)
    } else {
        created = create after tail
    }
    if (!null lastError || null created) {
        awc_export_error("EXPORT_OBJECT_WRITE_FAILED")
        return null
    }
    return created
}

bool awc_remove_row(Object target_object) {
    if (!awc_delete_access(target_object)) {
        awc_export_error("EXPORT_OBJECT_WRITE_FAILED")
        return false
    }
    noError
    softDelete(target_object, true)
    if (!null lastError) {
        awc_export_error("EXPORT_OBJECT_WRITE_FAILED")
        return false
    }
    return true
}

bool awc_check_rows(Module target, Skip written_rows, Skip deleted_rows, string failure_code) {
    string expected_value
    for expected_value in written_rows do {
        int number = (int key written_rows)
        Object changed = object(number, target)
        string actual = ""
        if (null changed || isDeleted(changed) || !awc_pack_row(changed, actual) || actual != expected_value) {
            awc_export_error(failure_code)
            return false
        }
    }
    int ignored
    for ignored in deleted_rows do {
        int number = (int key deleted_rows)
        Object removed = object(number, target)
        if (!null removed && !isDeleted(removed)) {
            awc_export_error(failure_code)
            return false
        }
    }
    return true
}
'''.strip()


APPLY_OPERATION = r'''
void awc_apply_target() {
    if (awc_database == "" || awc_database != awc_expected_database) {
        awc_export_error("EXPORT_TARGET_STALE")
        return
    }
    Item folder_item = null
    Item target_item = null
    if (!awc_find_target(folder_item, target_item)) {
        return
    }
    if (qualifiedUniqueID(folder_item) != awc_expected_parent || awc_expected_exists == (null target_item)) {
        awc_export_error("EXPORT_TARGET_STALE")
        return
    }
    Module previous = current Module
    Module target = null
    if (awc_expected_exists) {
        if (qualifiedUniqueID(target_item) != awc_expected_module) {
            awc_export_error("EXPORT_TARGET_STALE")
            return
        }
        ModName_ reference = module(awc_target_path)
        if (null reference) {
            awc_export_error("EXPORT_TARGET_UNAVAILABLE")
            return
        }
        if (open(reference)) {
            awc_export_error("EXPORT_TARGET_OPEN")
            return
        }
        noError
        target = edit(awc_target_path, false, true, true)
        string open_error = lastError
        if (!null open_error || null target || !isEdit(target)) {
            if (!null target && !awc_close_export(target)) {
                return
            }
            awc_export_error("EXPORT_WRITE_DENIED")
            return
        }
    } else {
        Folder parent_folder = folder(folder_item)
        if (null parent_folder) {
            awc_export_error("EXPORT_TARGET_UNAVAILABLE")
            return
        }
        // The DXL current folder holds its ancestry stable during creation.
        Folder previous_folder = current Folder
        current = parent_folder
        if (awc_database_path(name(folder_item), getParentFolder(folder_item)) != awc_parent_path ||
                qualifiedUniqueID(folder_item) != awc_expected_parent) {
            current = previous_folder
            awc_export_error("EXPORT_TARGET_STALE")
            return
        }
        awc_effect_possible = true
        noError
        target = create(awc_target_path, "AW Center Compliance Documents", "", 1, false)
        string create_error = lastError
        current = previous_folder
        if (!null create_error || null target || !isEdit(target) ||
                awc_database_path(name(target), getParentFolder(target)) != awc_target_path) {
            if (!null target && !awc_close_export(target)) {
                return
            }
            awc_export_error("EXPORT_MODULE_CREATE_FAILED")
            return
        }
    }

    Object tail = null
    Skip expected_rows = create
    awc_load_expected_rows(expected_rows)
    bool ready = awc_load_schema(target, false)
    if (ready && awc_expected_exists) {
        if (qualifiedUniqueID(target) != awc_expected_module ||
                awc_database_path(name(target), getParentFolder(target)) != awc_target_path) {
            awc_export_error("EXPORT_TARGET_STALE")
            ready = false
        } else {
            ready = awc_schema_matches() && awc_scan_target(target, false, expected_rows, awc_expected_count, tail)
        }
    }
    delete expected_rows
    if (ready) {
        ready = awc_check_access(target)
    }
    string module_id = qualifiedUniqueID(target)
    if (ready && !awc_requires_write) {
        bool closed = awc_close_export(target)
        if (!null previous) {
            current = previous
        }
        if (closed) {
            awc_emit("APPLIED\t" (awc_escape(awc_database)) "\t" (awc_escape(module_id)))
            awc_ok("COMPLIANCE_TARGET_APPLIED")
        }
        return
    }
    Skip written_rows = create
    Skip deleted_rows = create
    // Validate the entire existing target under its edit lock before changing
    // attributes or objects. Any known failure before save discards edits.
    if (ready) {
        awc_effect_possible = true
        ready = awc_create_missing_fields(target) && awc_write_rows(target, tail, written_rows, deleted_rows)
    }
    if (ready) {
        noError
        flushDeletions()
        if (!null lastError) {
            awc_export_error("EXPORT_OBJECT_WRITE_FAILED")
            ready = false
        } else {
            ready = awc_check_rows(target, written_rows, deleted_rows, "EXPORT_OBJECT_WRITE_FAILED")
        }
    }
    if (ready) {
        noError
        save(target)
        string save_error = lastError
        if (!null save_error || unsaved(target)) {
            awc_export_error("EXPORT_SAVE_FAILED")
            ready = false
        } else {
            ready = awc_check_rows(target, written_rows, deleted_rows, "EXPORT_VERIFY_FAILED")
        }
    }
    delete written_rows
    delete deleted_rows
    bool closed = awc_close_export(target)
    if (!null previous) {
        current = previous
    }
    if (ready && closed) {
        awc_emit("APPLIED\t" (awc_escape(awc_database)) "\t" (awc_escape(module_id)))
        awc_ok("COMPLIANCE_TARGET_APPLIED")
    }
}
awc_apply_target()
'''.strip()


def build_read(path, fields, row_limit, allowed_database_ids):
    allowed = " || ".join(f"awc_database == {dxl_quote(identity)}" for identity in allowed_database_ids) or "true"
    return "\n\n".join((
        _declarations(path, fields, row_limit),
        TARGET_HELPERS,
        f"bool awc_database_allowed() {{ return {allowed} }}",
        READ_OPERATION,
    ))


def build_apply(path, fields, expected, creates, updates, deletes, row_limit):
    expected_kinds = _array(dxl_quote(expected.attributes.get(item.key, "missing")) for item in fields)
    expected_rows = "\n".join(
        f"    put(rows, {row.absolute_number}, {dxl_quote(_pack(fields, row.values))})"
        for row in expected.rows
    )
    requires_write = bool(creates or updates or deletes or len(expected.attributes) != len(fields) or not expected.exists)
    expected_details = f'''string awc_expected_kinds[] = {expected_kinds}
string awc_expected_database = {dxl_quote(expected.database_id)}
string awc_expected_parent = {dxl_quote(expected.parent_id)}
string awc_expected_module = {dxl_quote(expected.module_id)}
bool awc_expected_exists = {str(expected.exists).lower()}
bool awc_requires_write = {str(requires_write).lower()}
int awc_expected_count = {len(expected.rows)}

void awc_load_expected_rows(Skip rows) {{
{expected_rows}
}}'''
    return "\n\n".join((
        _declarations(path, fields, row_limit),
        expected_details,
        TARGET_HELPERS,
        WRITE_HELPERS,
        _build_check_access(fields, creates, updates, deletes),
        _build_write_rows(fields, expected, creates, updates, deletes),
        APPLY_OPERATION,
    ))


def _declarations(path, fields, row_limit):
    keys = _array(dxl_quote(item.key) for item in fields)
    names = _array(dxl_quote(item.name) for item in fields)
    kinds = _array(dxl_quote(item.kind) for item in fields)
    type_names = _array(dxl_quote(item.kind.title()) for item in fields)
    parent_path, target_name = path.rsplit("/", 1)
    return f'''string awc_database = getDatabaseIdentifier()
string awc_target_path = {dxl_quote(path)}
string awc_parent_path = {dxl_quote(parent_path or "/")}
string awc_target_name = {dxl_quote(target_name)}
bool awc_effect_possible = false
bool awc_check_limit_reached = false
int awc_row_limit = {row_limit}
int awc_scan_limit = {max(1000, row_limit * 5)}
int awc_value_limit = 32767
int awc_output_limit = 2000000
int awc_field_count = {len(fields)}
string awc_field_keys[] = {keys}
string awc_field_names[] = {names}
string awc_field_kinds[] = {kinds}
string awc_type_names[] = {type_names}
string awc_actual_kinds[{len(fields)}]'''


def _build_check_access(fields, creates, updates, deletes):
    checks = []
    if creates:
        checks.append('''    if (!canCreate(target)) {
        awc_export_error("EXPORT_WRITE_DENIED")
        return false
    }''')
    for update in updates:
        checks.append(f'''    {{
        Object destination = object({update.absolute_number}, target)
        if (null destination || isDeleted(destination)) {{
            awc_export_error("EXPORT_TARGET_STALE")
            return false
        }}''')
        for index, item in enumerate(fields):
            if item.key in update.values:
                value = dxl_quote(update.values[item.key])
                checks.append(f'''        if (!awc_update_access(destination, awc_field_names[{index}], {value}, {index})) {{
            awc_export_error("EXPORT_WRITE_DENIED")
            return false
        }}''')
        checks.append("    }")
    for number in deletes:
        checks.append(f'''    if (!awc_delete_access(object({number}, target))) {{
        awc_export_error("EXPORT_DELETE_BLOCKED")
        return false
    }}''')
    return "\n".join(("bool awc_check_access(Module target) {", *checks, "    return true", "}"))


def _build_write_rows(fields, expected, creates, updates, deletes):
    original = {row.absolute_number: row.values for row in expected.rows}
    writes = []
    for values in creates:
        writes.append(_row_write(fields, "awc_append_row(target, tail)", values, values, "CREATED"))
    for update in updates:
        writes.append(_row_write(
            fields, f"object({update.absolute_number}, target)", update.values,
            original[update.absolute_number] | update.values, "UPDATED",
        ))
    for number in deletes:
        writes.append(f'''    if (!awc_remove_row(object({number}, target))) {{
        return false
    }}
    put(deleted_rows, {number}, 1)
    awc_emit("DELETED\\t{number}")''')
    return "\n".join((
        "bool awc_write_rows(Module target, Object tail, Skip written_rows, Skip deleted_rows) {",
        *writes, "    return true", "}",
    ))


def _row_write(fields, destination, values, final_values, receipt):
    indices = [index for index, item in enumerate(fields) if item.key in values]
    submitted = _array(dxl_quote(values[fields[index].key]) for index in indices)
    packed = dxl_quote(_pack(fields, final_values))
    set_tail = "        tail = destination\n" if receipt == "CREATED" else ""
    return f'''    {{
        Object destination = {destination}
        if (null destination) {{
            return false
        }}
        int indices[] = {_array(str(index) for index in indices)}
        string submitted[] = {submitted}
        if (!awc_write_values(destination, indices, submitted, {len(indices)})) {{
            return false
        }}
        int number = destination."Absolute Number"
        put(written_rows, number, {packed})
        awc_emit("{receipt}\\t" number)
{set_tail}    }}'''


def _array(literals):
    return "{" + ", ".join(literals) + "}"


def _pack(fields, values):
    return "".join("\t" + _escape_wire(values.get(item.key, "")) for item in fields)


def _escape_wire(value):
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
