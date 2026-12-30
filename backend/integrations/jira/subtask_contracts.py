"""Shared validation and JIRA inspection helpers for subtask workflows."""

from rest_framework.exceptions import ValidationError

from orgs.access_policy import require_project_features

from integrations.jira.create_contract import field_supported, value_supported
from integrations.jira.contracts import MAX_FIELD_TEXT_LENGTH
from integrations.jira.field_values import option_label, option_token
from integrations.jira.sessions import jira_connector_for

from .permissions import SUBTASKS
from .template_issue import template_issue_key
from .access_policy import require_project_scope
from .document_fields import field
from .document_snapshot import DccSnapshotError, resolve_enabled_projects, validate_parent_issue
from .services.project_resolver import DccProjectResolutionError, resolve_projects_from_jira_components

RESERVED_METADATA_FIELDS = frozenset({"project", "parent", "issuetype", "summary"})
BUILTIN_ITEM_FIELDS = {"summary": "summary", "description": "description", "assignee": "assignee", "duedate": "due_date"}
MAX_METADATA_FIELDS = 100
MAX_ALLOWED_VALUES = 100


def inspect_subtask_target(actor, issue_reference, *, include_summary=False):
    """Resolve one authorized parent issue and its bounded create metadata."""

    try:
        issue_key = template_issue_key(issue_reference)
    except ValidationError as error:
        raise DccSnapshotError(
            "Enter a valid task URL from the configured JIRA site or an issue key.", "DCC_ISSUE_INVALID"
        ) from error
    connector = jira_connector_for(actor)
    connector.set_issue(issue_key)
    issue = connector.get_issue()
    validate_parent_issue(issue)
    try:
        definitions = resolve_projects_from_jira_components(field(issue.fields, "components"))
    except DccProjectResolutionError as error:
        raise DccSnapshotError(
            "The JIRA task does not identify a supported DCC project.",
            "DCC_PROJECT_INVALID",
        ) from error
    projects = resolve_enabled_projects(definitions)
    require_project_scope(actor, projects, SUBTASKS)
    if include_summary:
        require_project_features(projects[0], "jira", "office")
    metadata = sanitize_subtask_fields(connector.get_subtask_fields(), include_summary=include_summary)
    return connector, issue_key, projects, metadata


def sanitize_subtask_fields(fields, *, include_summary=False):
    """Return only bounded metadata needed to render safe dynamic inputs."""

    sanitized = []
    for field in list(fields or ())[:MAX_METADATA_FIELDS]:
        identifier = str(field.get("id") or "")[:64]
        if (
            not identifier
            or (identifier in RESERVED_METADATA_FIELDS and not (include_summary and identifier == "summary"))
            or (not field_supported(field) and not field.get("required"))
        ):
            continue
        allowed_values = []
        for option in list(field.get("allowedValues") or ())[:MAX_ALLOWED_VALUES]:
            if not isinstance(option, dict) or option.get("disabled"):
                continue
            token = option_token(option)
            # Saved main-branch lists use option values; retain ID matching as well.
            value = option.get("value", token)
            if isinstance(value, str) and len(value) > MAX_FIELD_TEXT_LENGTH:
                continue
            label = option_label(option)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                exposed = {"value": value, "id": token, "label": str(label or value)[:255]}
                for reference_key in ("name", "key", "accountId"):
                    reference = option.get(reference_key)
                    if isinstance(reference, str) and len(reference) <= MAX_FIELD_TEXT_LENGTH:
                        exposed[reference_key] = reference
                if option.get("children"):
                    exposed["children"] = [
                        {"id": option_token(child), "value": child.get("value", option_token(child)),
                         "label": option_label(child)[:255]}
                        for child in option["children"][:MAX_ALLOWED_VALUES]
                        if isinstance(child, dict) and not child.get("disabled") and option_token(child)
                    ]
                allowed_values.append(exposed)
        schema = field.get("schema") if isinstance(field.get("schema"), dict) else {}
        sanitized.append(
            {
                "id": identifier,
                "name": str(field.get("name") or identifier)[:255],
                "required": bool(field.get("required")),
                "supported": field_supported(field),
                "hasDefaultValue": bool(field.get("hasDefaultValue")),
                "schema": {
                    key: str(schema[key])[:255]
                    for key in ("type", "items", "custom")
                    if schema.get(key) is not None
                },
                "allowedValues": allowed_values,
            }
        )
    return sanitized


def validate_item_field_contract(items, metadata, *, workbook=None):
    """Reject fields that were not advertised by the live JIRA create contract."""

    allowed = {field["id"]: field for field in metadata}
    unknown = sorted(
        {
            key
            for item in items
            for key in item.get("fields", {})
            if key not in allowed
        }
    )
    if unknown:
        from rest_framework.exceptions import ValidationError

        raise ValidationError(
            {"items": f"Reload JIRA fields; unsupported fields: {', '.join(unknown)}"}
        )
    unsupported = [field["name"] for field in metadata if not field_supported(field)
                   and field.get("required") and not field.get("hasDefaultValue")]
    if unsupported:
        from rest_framework.exceptions import ValidationError

        raise ValidationError({"items": "Unsupported required JIRA fields: " + ", ".join(unsupported)})
    required = {
        field["id"]
        for field in metadata
        if field.get("required") and not field.get("hasDefaultValue") and field["id"] != "labels"
    }
    incomplete = []
    invalid = []
    for index, item in enumerate(items, start=1):
        values = item_field_values(item, allowed)
        missing = sorted(key for key in required if values.get(key) in (None, "", []))
        if missing:
            incomplete.append(index)
            if workbook is not None:
                for key in missing:
                    workbook.add(index, key, "required")
        for key, value in values.items():
            if value not in (None, "", []) and not value_supported(value, allowed[key]):
                invalid.append(f"row {index}: {allowed[key]['name']} ({key})")
                if workbook is not None:
                    workbook.add(index, key, "invalid")
    if workbook is not None:
        workbook.check()
    if incomplete:
        from rest_framework.exceptions import ValidationError

        raise ValidationError(
            {"items": f"Required JIRA fields are missing in rows: {', '.join(map(str, incomplete[:20]))}"}
        )
    if invalid:
        from rest_framework.exceptions import ValidationError

        raise ValidationError({"items": "Invalid JIRA field values: " + "; ".join(invalid[:20])})


def item_field_values(item, metadata_by_id):
    """Validate dynamic built-ins against the same contract as custom columns."""

    values = dict(item.get("fields", {}))
    for field_id, item_key in BUILTIN_ITEM_FIELDS.items():
        if field_id in metadata_by_id:
            value = item.get(item_key)
            values[field_id] = value.isoformat() if hasattr(value, "isoformat") else value
    return values
