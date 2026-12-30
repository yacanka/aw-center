"""Versioned data-only catalog imports. No data is written by preview."""

from collections import Counter, defaultdict
from hashlib import sha256
import json

from django.core import signing
from django.db import transaction
from rest_framework.exceptions import ValidationError

from awcenter.file_security import UploadPolicy, validate_request_upload
from orgs.models import ProjectGroup

from .catalog import Conflict, component_keys, project_data, save_project, validate_data
from .configuration import catalog_queryset
from .constants import CATALOG_SCHEMA_VERSION


POLICY = UploadPolicy(frozenset({".json"}), "PROJECT_IMPORT_MAX_BYTES", 2 * 1024 * 1024)
SALT = "projects.catalog.import.v2"
MAX_ROWS = 1000


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _invalid_number(_):
    raise ValueError


def parse_json(data):
    try:
        return json.loads(data, object_pairs_hook=_unique, parse_constant=_invalid_number)
    except (ValueError, RecursionError, TypeError):
        raise ValidationError("Geçersiz JSON veya yinelenen anahtar.") from None


def load_file(request):
    file = validate_request_upload(request, "file", POLICY)
    raw = file.read(POLICY.maximum_bytes + 1)
    try:
        obj = parse_json(raw.decode("utf-8-sig"))
    except UnicodeError:
        raise ValidationError("UTF-8 kodlaması gerekli.") from None
    if (not isinstance(obj, dict) or set(obj) != {"schema_version", "projects"}
            or type(obj["schema_version"]) is not int or obj["schema_version"] != CATALOG_SCHEMA_VERSION
            or not isinstance(obj["projects"], list) or not 1 <= len(obj["projects"]) <= MAX_ROWS):
        raise ValidationError("Sürüm 2 ve 1–1000 proje gerekli.")
    return obj["projects"], sha256(raw).hexdigest()


def _messages(detail):
    if isinstance(detail, dict):
        return [f"{key}: {error}" for key, values in detail.items() for error in _messages(values)]
    if isinstance(detail, list):
        return [error for value in detail for error in _messages(value)]
    return [str(detail)]


def _slug(row):
    value = row.get("slug") if isinstance(row, dict) else None
    return value.strip() if isinstance(value, str) and value.isprintable() and len(value) <= 50 else ""


def build_plan(rows):
    projects = {project.slug: project for project in catalog_queryset()}
    existing = {code: project_data(project) for code, project in projects.items()}
    owners = {key: code for code, item in existing.items() for key in component_keys(item)}
    groups = dict(ProjectGroup.objects.values_list("key", "label"))
    counts = Counter(map(_slug, rows))
    candidates, errors = {}, defaultdict(list)
    keys, labels = defaultdict(set), defaultdict(set)
    for raw in rows:
        code = _slug(raw)
        if not code or counts[code] != 1:
            errors[code].append("Eksik veya yinelenen proje kodu.")
            continue
        try:
            values = validate_data({**existing.get(code, {}), **raw})
        except ValidationError as error:
            errors[code].extend(_messages(error.detail))
            continue
        group = values["group"]
        if group and groups.get(group["key"], group["label"]) != group["label"]:
            errors[code].append("Paylaşılan grup başlığını ayrı düzenleyin.")
            continue
        if any(owners.get(key, code) != code for key in component_keys(values)):
            errors[code].append("JIRA bileşeni başka bir projeye ait.")
            continue
        candidates[code] = values
        for key in component_keys(values):
            keys[key].add(code)
        if group := values["group"]:
            labels[group["key"]].add(group["label"])

    preview = []
    for raw in rows:
        code = _slug(raw)
        data = candidates.get(code, {})
        prior = existing.get(code, {})
        if data and any(len(keys[key]) > 1 for key in component_keys(data)):
            errors[code].append("JIRA bileşeni başka bir projeye ait.")
        if group := data.get("group"):
            key = group["key"]
            if len(labels[key]) > 1:
                errors[code].append("Paylaşılan grup başlığını ayrı düzenleyin.")
        changes = {field: {"before": prior.get(field), "after": value}
                   for field, value in data.items() if prior.get(field) != value}
        status = "new" if not prior else ("changed" if changes else "same")
        preview.append({"slug": code[:50], "status": "error" if errors[code] else status,
                        "errors": errors[code], "changes": changes})
    state = [(code, obj.version) for code, obj in projects.items() if code in counts]
    digest = sha256(json.dumps([state, preview], sort_keys=True).encode()).hexdigest()
    return preview, projects, candidates, digest


def preview_import(request):
    rows, checksum = load_file(request)
    preview, _, _, digest = build_plan(rows)
    token = signing.dumps([request.user.pk, checksum, digest], salt=SALT)
    return {"rows": preview, "confirmation_token": token}


def confirm_import(request):
    rows, checksum = load_file(request)
    selected = parse_json(request.data.get("selected"))
    if (not isinstance(selected, list) or not selected or not all(isinstance(s, str) for s in selected)
            or len(selected) != len(set(selected))):
        raise ValidationError("Geçerli projeleri seçin.")
    token = request.data.get("confirmation_token", "")
    if not isinstance(token, str) or len(token) > 1024:
        raise Conflict()
    try:
        expected = signing.loads(token, salt=SALT, max_age=600)
    except (signing.BadSignature, TypeError, ValueError):
        raise Conflict() from None
    with transaction.atomic():
        preview, existing, values, digest = build_plan(rows)
        if expected != [request.user.pk, checksum, digest]:
            raise Conflict()
        allowed = {p["slug"] for p in preview if p["status"] in ("new", "changed")}
        if set(selected) - allowed:
            raise ValidationError("Hatalı veya değişmemiş kayıt seçildi.")
        import_id = sha256(token.encode()).hexdigest()
        for code in sorted(selected):
            current = existing.get(code)
            save_project(values[code], request.user, current=current,
                         version=current.version if current else None, import_id=import_id)
    created = sum(code not in existing for code in selected)
    errors = sum(row["status"] == "error" for row in preview)
    return {"created": created, "updated": len(selected) - created,
            "skipped": len(rows) - len(selected) - errors, "errors": errors}
