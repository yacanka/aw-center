"""DOORS module sources adapted to the canonical compliance import pipeline."""

import hashlib
import json
import re
from dataclasses import dataclass, replace

from django.conf import settings
from django.core import signing
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from awcenter.private_files import PrivateFileIntegrityError, open_verified_private_file
from jobs.models import Job
from projects.configuration import doors_path_allowed

from .compdoc_import import get_missing_required_fields, map_headers
from .imports import (
    IMPORT_FIELDS,
    SHA256_PATTERN,
    confirmation_error,
    execute_source_plan,
    load_confirmation,
    normalize_import_cell,
    plan_fingerprint,
    prepare_tabular_plan,
)
from .models import DoorsImportMapping, ImportAudit


DOORS_CONFIRMATION_SALT = "awcenter.compliance-doors-import.v3"


def load_doors_source(job):
    """Read and validate one owner-scoped, integrity-checked DOORS export artifact."""

    if not job.output_file or not SHA256_PATTERN.fullmatch(str(job.output_sha256 or "")):
        raise ValidationError(
            {"job_id": "The DOORS export output is unavailable."},
            code="DOORS_IMPORT_SOURCE_UNAVAILABLE",
        )
    try:
        with open_verified_private_file(job.output_file, job.output_sha256) as output:
            payload = json.load(output)
    except PrivateFileIntegrityError as error:
        raise _invalid_source("The DOORS export failed integrity validation.") from error
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise _invalid_source("The saved DOORS export is incomplete or incorrectly formatted.") from error
    except FileNotFoundError as error:
        raise ValidationError({"job_id": "The saved DOORS export file is missing."},
                              code="DOORS_IMPORT_SOURCE_UNAVAILABLE") from error
    except PermissionError as error:
        raise ValidationError({"job_id": "AW Center lacks permission to read the stored DOORS export."},
                              code="DOORS_IMPORT_SOURCE_DENIED") from error
    except OSError as error:
        raise ValidationError({"job_id": "AW Center could not read the stored DOORS export."},
                              code="DOORS_IMPORT_SOURCE_UNAVAILABLE") from error

    if (
        not isinstance(payload, dict)
        or payload.get("type") != "doors_module_export"
        or payload.get("schema_version") != 1
    ):
        raise _invalid_source()
    module_path = payload.get("module_path")
    columns = payload.get("columns")
    results = payload.get("results")
    if payload.get("truncated") is True:
        raise ValidationError(
            {"job_id": "The DOORS module exceeds the configured import row limit."},
            code="IMPORT_ROW_LIMIT",
        )
    if payload.get("attributes_truncated") is True or (
        isinstance(columns, list) and len(columns) > settings.MAX_DOORS_COLUMNS
    ):
        raise ValidationError(
            {"job_id": f"The DOORS module exceeds the {settings.MAX_DOORS_COLUMNS}-field import limit."},
            code="DOORS_IMPORT_COLUMN_LIMIT",
        )
    if not isinstance(module_path, str) or not module_path.strip() or len(module_path) > 1024:
        raise _invalid_source("The DOORS export has a missing or invalid module path.")
    if not isinstance(columns, list) or not columns:
        raise _invalid_source("The DOORS export contains no attribute columns.")
    if any(
        not isinstance(column, str) or not column.strip() or len(column) > 256
        for column in columns
    ):
        raise _invalid_source("A DOORS attribute name is missing or exceeds 256 characters.")
    if len({column.casefold() for column in columns}) != len(columns):
        raise _invalid_source("Two or more DOORS attributes have the same column name.")
    row_limit = max(int(settings.AWCENTER_MAX_COMPDOC_IMPORT_ROWS), 1)
    if not isinstance(results, list):
        raise _invalid_source("The DOORS export does not contain an object list.")
    if payload.get("count") != len(results):
        raise _invalid_source("The number of exported DOORS objects does not match the recorded total.")
    if len(results) > row_limit:
        raise ValidationError(
            {"job_id": f"The DOORS export exceeds the {row_limit}-row import limit."},
            code="IMPORT_ROW_LIMIT",
        )

    rows = []
    objects = []
    column_names = set(columns)
    for position, result in enumerate(results, start=1):
        if not isinstance(result, dict) or not isinstance(result.get("attributes"), dict):
            raise _invalid_source(f"DOORS export row {position} has no readable object attributes.")
        attributes = result["attributes"]
        if not attributes.keys() <= column_names:
            raise _invalid_source(f"DOORS export row {position} contains an attribute missing from the column list.")
        if any(isinstance(value, (dict, list)) for value in attributes.values()):
            raise _invalid_source(f"DOORS export row {position} contains a nested attribute value.")
        rows.append({column: attributes.get(column) for column in columns})
        objects.append({
            "absolute_number": result.get("absolute_number"),
            "identifier": result.get("identifier"),
        })
    return {
        "module_path": module_path.strip(),
        "columns": columns,
        "rows": rows,
        "objects": objects,
    }


def describe_columns(source):
    """Summarize actual exported values, preserving exact attribute names."""
    summaries = {}
    for column in source["columns"]:
        populated = 0
        examples = []
        for row in source["rows"]:
            value = row[column]
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            populated += 1
            example = str(value).strip()[:160]
            if len(examples) < 3 and example not in examples:
                examples.append(example)
        summaries[column] = {"populated_count": populated, "examples": examples}
    return summaries


def default_mapping(project, source):
    """Return the last successful module mapping or safe first-use suggestions."""

    saved = DoorsImportMapping.objects.filter(
        project=project,
        module_path=source["module_path"],
    ).first()
    columns = source["columns"]
    candidate = saved.mapping if saved else map_headers(columns, IMPORT_FIELDS)
    mapping = sanitize_mapping(candidate, columns)
    # A new export can add Company to an older module. Keep deliberate omissions
    # and custom aliases from the last successful import.
    if saved and "company" not in mapping.values():
        new_columns = [name for name in columns if name not in saved.source_columns and name not in mapping]
        mapping.update(map_headers(new_columns, {"company"}))
    return mapping


def validate_mapping(mapping, columns):
    """Require a one-to-one mapping containing the canonical identity fields."""

    if not isinstance(mapping, dict) or not mapping:
        raise ValidationError({"mapping": "Map at least the required DOORS columns."})
    if any(
        not isinstance(source, str) or not isinstance(target, str)
        for source, target in mapping.items()
    ):
        raise ValidationError({"mapping": "DOORS field mappings must be text pairs."})
    if set(mapping) - set(columns):
        raise ValidationError(
            {"mapping": "A mapped DOORS column is not present in this export."}
        )
    if set(mapping.values()) - IMPORT_FIELDS:
        raise ValidationError({"mapping": "A mapped compliance field is unsupported."})
    if len(set(mapping.values())) != len(mapping):
        raise ValidationError(
            {"mapping": "Each compliance field can be linked only once."}
        )
    missing = get_missing_required_fields(mapping.values(), IMPORT_FIELDS)
    if missing:
        raise ValidationError(
            {"mapping": {field: "This field must be linked." for field in missing}}
        )
    return dict(mapping)


@dataclass(frozen=True, slots=True)
class MappedDoorsSource:
    """One request's verified export and validated column links."""

    job: Job
    module_path: str
    columns: list[str]
    mapping: dict[str, str]
    rows: tuple[tuple[int, dict], ...]
    objects: list[dict]


def load_mapped_source(job, mapping) -> MappedDoorsSource:
    """Read and map the owned artifact before acquiring the project write lock."""
    source = load_doors_source(job)
    mapping = validate_mapping(mapping, source["columns"])
    rows = tuple(
        (index, {target: normalize_import_cell(row[column], field=target) for column, target in mapping.items()})
        for index, row in enumerate(source["rows"], start=1)
    )
    return MappedDoorsSource(
        job=job, module_path=source["module_path"], columns=source["columns"],
        mapping=mapping, rows=rows, objects=source["objects"],
    )


def require_import_path(project, path):
    if not doors_path_allowed(project, path):
        raise PermissionDenied({"detail": "Use the default DOORS module for this project.",
                                "code": "COMPDOC_DOORS_PATH_LOCKED"})


def prepare_doors_plan(source: MappedDoorsSource, project, request, *, lock_existing=False):
    # Confirmations must also respect path changes made after the initial export.
    require_import_path(project, source.module_path)
    mapping = source.mapping
    preview_mapping = {
        "header_row": None,
        "mapped_columns": [
            {"source": source_column, "target": target}
            for source_column, target in mapping.items()
        ],
        "unmapped_columns": [
            column for column in source.columns if column not in mapping
        ],
        "missing_columns": get_missing_required_fields(mapping.values(), IMPORT_FIELDS),
    }
    plan = prepare_tabular_plan(
        source.rows,
        project,
        request,
        mapping=preview_mapping,
        doors=True,
        lock_existing=lock_existing,
    )

    def with_objects(item):
        rows = item.get("source_rows") or [item["row"]]
        return {**item, "doors_object": source.objects[item["row"] - 1],
                "doors_objects": [source.objects[row - 1] for row in rows]}

    return replace(plan, errors=tuple(map(with_objects, plan.errors)),
                   skipped=tuple(map(with_objects, plan.skipped)),
                   warnings=tuple(map(with_objects, plan.warnings)))


def create_doors_confirmation(source: MappedDoorsSource, user, project, plan):
    return signing.dumps(
        {
            "version": 2,
            "job_id": str(source.job.pk),
            "sha256": source.job.output_sha256,
            "mapping_sha256": mapping_fingerprint(source.mapping),
            "user_id": str(user.pk),
            "project": project.slug,
            "database_fingerprint": plan_fingerprint(plan),
        },
        salt=DOORS_CONFIRMATION_SALT,
        compress=True,
    )


def verify_doors_confirmation(token, source: MappedDoorsSource, user, project):
    payload = load_confirmation(token, salt=DOORS_CONFIRMATION_SALT)
    identity_matches = all(
        (
            payload.get("version") == 2,
            payload.get("job_id") == str(source.job.pk),
            payload.get("sha256") == source.job.output_sha256,
            payload.get("mapping_sha256") == mapping_fingerprint(source.mapping),
            payload.get("user_id") == str(user.pk),
            payload.get("project") == project.slug,
            SHA256_PATTERN.fullmatch(str(payload.get("database_fingerprint", ""))),
        )
    )
    if not identity_matches:
        raise confirmation_error(
            "COMPDOC_IMPORT_PREVIEW_MISMATCH", "DOORS source or mapping does not match the reviewed preview.",
        )
    return payload["database_fingerprint"]


def execute_doors_plan(source: MappedDoorsSource, project, request, expected_fingerprint):
    audit, plan = execute_source_plan(
        project,
        request,
        expected_fingerprint,
        prepare_locked=lambda: prepare_doors_plan(source, project, request, lock_existing=True),
        audit_values={
            "source_filename": _source_name(source.module_path),
            "source_size": max(int(source.job.output_file.size or 0), 0),
            "source_sha256": source.job.output_sha256,
        },
    )
    if audit.status == ImportAudit.Status.SUCCESS:
        DoorsImportMapping.objects.update_or_create(
            project=project,
            module_path=source.module_path,
            defaults={
                "mapping": source.mapping,
                "source_columns": source.columns,
                "updated_by": request.user,
                "successful_at": audit.completed_at or timezone.now(),
            },
        )
    return audit, plan


def mapping_fingerprint(mapping):
    encoded = json.dumps(mapping, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def sanitize_mapping(mapping, columns):
    result = {}
    used_targets = set()
    for source, target in mapping.items() if isinstance(mapping, dict) else ():
        if source not in columns or target not in IMPORT_FIELDS or target in used_targets:
            continue
        result[source] = target
        used_targets.add(target)
    return result


def _source_name(module_path):
    module_name = re.split(r"[/\\]", module_path)[-1] or "module"
    return f"DOORS - {module_name}"[:255]


def _invalid_source(detail="The selected export is not a supported DOORS module export."):
    return ValidationError(
        {"job_id": detail},
        code="DOORS_IMPORT_SOURCE_INVALID",
    )
