"""DOORS worker callables using only artifact payloads and the OLE client."""

import json
from pathlib import Path

from automations.catalog import JSON_OPERATION_POLICY

from .serializers import (
    BaselineComparisonSerializer,
    ModuleSerializer,
    ModuleExportSerializer,
    ModuleListSerializer,
    ObjectCreateSerializer,
    ObjectDetailSerializer,
    ObjectListSerializer,
    ObjectMetadataSerializer,
    ObjectSearchSerializer,
    ObjectUpdateSerializer,
    ProjectListSerializer,
    RequirementLinkSerializer,
)
from .services import execute_with_client
from .exceptions import DoorsDxlError
from .results import operation_result

MAX_RESULT_BYTES = 10 * 1024 * 1024


def _object_list(client, values):
    if "offset" in values:
        return client.list_objects_paginated(**values)
    return client.list_objects(
        values["module_path"], values["attributes"], values["loop"], values["limit"],
    ).to_dict()


def _baseline_list(client, values):
    rows = client.list_baselines(values["module_path"])
    return {
        "type": "doors_baselines", "schema_version": 1, "module_path": values["module_path"],
        "count": len(rows), "results": rows,
    }


def _listed(rows):
    return {"count": len(rows), "results": rows}


# Every callable is fixed here. No input string is ever resolved as a client method.
READ_HANDLERS = {
    "list_projects": (ProjectListSerializer, lambda client, values: _listed(client.list_projects(**values))),
    "list_modules": (ModuleListSerializer, lambda client, values: _listed(client.list_modules(**values))),
    "get_object_history": (
        ObjectMetadataSerializer, lambda client, values: _listed(client.get_object_history(**values)),
    ),
    "get_incoming_links": (
        ObjectMetadataSerializer, lambda client, values: _listed(client.get_incoming_links(**values)),
    ),
    "get_outgoing_links": (
        ObjectMetadataSerializer, lambda client, values: _listed(client.get_outgoing_links(**values)),
    ),
    "list_objects": (ObjectListSerializer, _object_list),
    "list_objects_paginated": (ObjectListSerializer, lambda client, values: client.list_objects_paginated(**values)),
    "search_objects": (ObjectSearchSerializer, lambda client, values: client.search_objects(**values)),
    "list_baselines": (ModuleSerializer, _baseline_list),
    "compare_baselines": (BaselineComparisonSerializer, lambda client, values: client.compare_baselines(**values)),
}
READ_OPERATIONS = frozenset(
    {
        *READ_HANDLERS,
        "check_applicable_disciplines",
        "check_module",
        "verify_export_target",
        "get_object",
        "export_module",
        "list_attributes",
    }
)


class WorkerTaskPayloadError(ValueError):
    """Reject an invalid or unsupported DOORS worker artifact."""


def execute_dxl(input_path, output_path):
    """Execute one explicitly allowlisted read operation and write JSON output."""

    payload = load_payload(input_path)
    operation = payload.get("operation")
    if not isinstance(operation, str) or operation not in READ_OPERATIONS:
        raise WorkerTaskPayloadError("Unsupported DOORS read operation.")
    if operation == "check_module":
        values = validated(ModuleSerializer, payload)
        result = execute_with_client(
            lambda client: {
                "accessible": client.check_module(values["module_path"]).ok,
                "module_path": values["module_path"],
            }
        )
    elif operation == "verify_export_target":
        values = validated(ModuleSerializer, payload)
        path = values["module_path"]
        database_id = execute_with_client(lambda client: client.verify_export_target(path))
        result = {"type": "doors_export_target", "module_path": path, "database_id": database_id}
    elif operation == "list_attributes":
        values = validated(ModuleSerializer, payload)
        attributes = execute_with_client(
            lambda client: client.list_attributes(values["module_path"])
        )
        result = {
            "type": "doors_module_attributes",
            "schema_version": 1,
            "module_path": values["module_path"],
            "attributes": attributes,
        }
    elif operation == "export_module":
        values = validated(ModuleExportSerializer, payload)
        exported = execute_with_client(
            lambda client: client.export_module(values["module_path"], values["limit"])
        )
        result = {
            "type": "doors_module_export",
            "schema_version": 1,
            "module_path": values["module_path"],
            "columns": exported["columns"],
            "count": len(exported["results"]),
            "results": exported["results"],
            "truncated": exported["truncated"],
            "attributes_truncated": exported["attributes_truncated"],
        }
    elif operation == "check_applicable_disciplines":
        values = validated(ModuleSerializer, payload)
        objects = execute_with_client(
            lambda client: client.check_applicable_disciplines(values["module_path"])
        )
        result = {
            "count": len(objects),
            "results": [item.to_dict() for item in objects],
        }
    elif operation == "get_object":
        values = validated(ObjectDetailSerializer, payload)
        result = execute_with_client(
            lambda client: client.get_object(
                values["module_path"],
                values["absolute_number"],
                values["attributes"],
            ).to_dict()
        )
    else:
        serializer, handler = READ_HANDLERS[operation]
        values = validated(serializer, payload)
        result = execute_with_client(lambda client: handler(client, values))
    return write_result(output_path, operation_result(operation, values, result))


def update_object(input_path, output_path):
    """Execute one validated object update; arbitrary DXL is never accepted."""

    values = validated(ObjectUpdateSerializer, load_payload(input_path))
    execute_with_client(
        lambda client: client.set_object_attributes(
            values["module_path"], values["absolute_number"], values["attributes"]
        )
    )
    return write_result(
        output_path,
        operation_result("update_object", values, {
            "updated": True, "absolute_number": values["absolute_number"],
        }),
    )


def create_object(input_path, output_path):
    """Execute one validated object creation and emit its bounded representation."""

    values = validated(ObjectCreateSerializer, load_payload(input_path))
    created = execute_with_client(
        lambda client: client.create_object(
            values["module_path"],
            values["position"],
            values.get("relative_absolute_number"),
            values["attributes"],
        )
    )
    return write_result(output_path, operation_result("create_object", values, created.to_dict()))


def link_requirements(input_path, output_path):
    """Execute only the validated fixed-purpose Requirement PoC Linker."""

    values = validated(RequirementLinkSerializer, load_payload(input_path))
    result = execute_with_client(lambda client: client.link_requirements(dict(values)))
    return write_result(output_path, operation_result("link_requirements", values, result))


def check_module_quality(input_path, output_path, *, progress=None):
    """Run the fixed read-only ATA/panel check with optional fenced progress."""
    from .quality import analyze_module

    values = validated(ModuleSerializer, load_payload(input_path))
    report_progress = progress if progress is not None else lambda *_: None
    report_progress(10, "Step 1/5: Opening the module and reading object attributes.")
    exported = execute_with_client(
        lambda client: client.export_module(values["module_path"], 10000)
    )
    result = analyze_module(exported, report_progress)
    result["module_path"] = values["module_path"]
    return write_result(output_path, operation_result("check_module_quality", values, result))


def load_payload(input_path):
    """Load one bounded JSON object from the execution-scoped input artifact."""

    path = Path(input_path)
    try:
        size = path.stat().st_size
        if size < 2 or size > JSON_OPERATION_POLICY.maximum_bytes:
            raise WorkerTaskPayloadError("DOORS automation payload size is invalid.")
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise WorkerTaskPayloadError("DOORS automation payload is invalid.") from error
    if not isinstance(payload, dict):
        raise WorkerTaskPayloadError("DOORS automation payload must be an object.")
    return payload


def validated(serializer_class, payload):
    """Apply the existing operation-specific serializer contract to an artifact."""

    values = {key: value for key, value in payload.items() if key != "operation"}
    serializer = serializer_class(data=values)
    if set(values) - set(serializer.fields) or not serializer.is_valid():
        raise WorkerTaskPayloadError("DOORS automation payload failed validation.")
    return serializer.validated_data


def write_result(output_path, payload):
    """Write a deterministic JSON artifact and return content-free metadata."""

    path = Path(output_path)
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if not encoded or len(encoded) > MAX_RESULT_BYTES:
        raise DoorsDxlError("DOORS automation result exceeds the safety limit.", reason="result_too_large")
    path.write_bytes(encoded)
    return {
        "filename": "doors-result.json",
        "sha256_required": True,
        "bytes": len(encoded),
        "message": payload["operation_result"]["message"],
    }
