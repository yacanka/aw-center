"""Private integration metadata; technical capabilities stay in the code catalog."""

from collections import Counter
import re

from django.conf import settings
from rest_framework.exceptions import APIException

from awcenter.private_configuration import private_path_allowed
from awcenter.private_json import PrivateConfigurationError, PrivateJsonSnapshot

from .tc_certificates import configured_tc_certificates


_snapshot = PrivateJsonSnapshot()


class ProjectConfigurationError(APIException):
    status_code = 503
    default_code = "PROJECT_CONFIGURATION_UNAVAILABLE"
    default_detail = "Private project configuration is unavailable or invalid."

    def __init__(self, detail=None, code=None, *, reason=None):
        self.reason = reason
        super().__init__(detail, code)


def normalize_component(value):
    return value.strip().casefold().replace("\u0307", "")


def load_project_configuration(expected_slugs):
    value = _read_configuration()
    projects = {
        slug: fields for slug, record in value["projects"].items()
        if slug in expected_slugs and (fields := _project_fields(record))
    }
    return {"schema_version": value["schema_version"], "projects": projects, "cover_pages": dict(value["cover_pages"])}


def numarator_project_formats():
    """Read project-specific number format codes without exposing them via the registry."""
    try:
        records = _read_configuration()["projects"]
    except ProjectConfigurationError:
        return {}
    result = {}
    for slug, record in records.items():
        if not isinstance(record, dict) or "numarator_formats" not in record:
            continue
        codes = record["numarator_formats"]
        if isinstance(codes, str):
            codes = [codes]
        if isinstance(codes, list) and codes and all(
            isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,100}", code) for code in codes
        ):
            result[slug] = list(dict.fromkeys(codes))
    return result


def dashboard_shares():
    """An absent or malformed list must never bypass the reader confirmation."""
    try:
        shares = _read_configuration().get("dashboard_shares", [])
    except ProjectConfigurationError:
        return ()
    if not isinstance(shares, list) or not all(
        _valid_text(root) and root.startswith("\\\\") for root in shares
    ):
        return ()
    return tuple(shares)


def load_tc_certificate_configuration():
    try:
        return configured_tc_certificates(_read_snapshot())
    except PrivateConfigurationError:
        return {}


def _read_snapshot(*, refresh=False):
    return _snapshot.read(settings.PROJECT_CONFIGURATION_FILE, path_allowed=private_path_allowed, refresh=refresh)


def _read_configuration(*, refresh=False):
    try:
        value = _read_snapshot(refresh=refresh)
        if set(value) - {"dashboard_shares"} != {"schema_version", "projects", "cover_pages"}:
            raise ValueError
        if not isinstance(value["projects"], dict):
            raise ValueError
        covers = value["cover_pages"]
        if not isinstance(covers, dict) or set(covers) != {"match_text", "match_label", "default_label"}:
            raise ValueError
        if any(not _valid_text(text) for text in covers.values()):
            raise ValueError
        return value
    except PrivateConfigurationError as error:
        raise ProjectConfigurationError(reason=error.reason) from None
    except ValueError:
        raise ProjectConfigurationError(reason="invalid_project_schema") from None


def _project_fields(record):
    """Keep only usable integration metadata for this project."""
    if not isinstance(record, dict):
        return {}
    fields = {}
    component = record.get("jira_component")
    if _valid_text(component) and normalize_component(component):
        fields["jira_component"] = component
    aliases = record.get("aliases")
    if isinstance(aliases, list) and len(aliases) <= 20:
        names = [name for name in aliases if _valid_text(name) and normalize_component(name)]
        if names:
            fields["aliases"] = names
    label = record.get("dcc_label")
    if _valid_text(label):
        fields["dcc_label"] = label
    template = record.get("dcc_template_name")
    if _valid_text(template) and template.endswith(".docx") and not any(c in template for c in "/\\:"):
        fields["dcc_template_name"] = template
    mail = record.get("mail_template_name")
    if _valid_text(mail) and re.fullmatch(r"[A-Za-z0-9_-]+", mail):
        fields["mail_template_name"] = mail
    return fields


def _valid_text(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 255 and value.isprintable()

PROJECT_FIELDS = ("jira_component", "aliases", "dcc_label", "dcc_template_name", "mail_template_name")


def inspect_project_fields(slugs, *, include_values, refresh=False):
    """Return the field states from one private snapshot and a safe failure code."""
    try:
        records = _read_configuration(refresh=refresh)["projects"]
    except ProjectConfigurationError as error:
        unavailable = {slug: {key: {"status": "unavailable"} for key in PROJECT_FIELDS} for slug in slugs}
        return unavailable, error.reason

    valid = {slug: _project_fields(records.get(slug)) for slug in slugs}
    owners = Counter()
    for fields in valid.values():
        names = [fields.get("jira_component", ""), *fields.get("aliases", [])]
        owners.update({normalize_component(name) for name in names if name})

    result = {}
    for slug, fields in valid.items():
        raw = records.get(slug, {})
        details = {}
        for key in PROJECT_FIELDS:
            value = fields.get(key)
            details[key] = {"status": _field_status(key, value, raw, owners)}
            if include_values and value is not None:
                details[key]["value"] = value
        result[slug] = details
    return result, None


def _field_status(key, value, raw, owners):
    if value is None:
        if not isinstance(raw, dict):
            return "invalid"
        if key not in raw or (key == "aliases" and raw[key] == []):
            return "missing"
        return "invalid"
    if key in ("jira_component", "aliases"):
        names = value if key == "aliases" else [value]
        if any(owners[normalize_component(name)] > 1 for name in names):
            return "ambiguous"
    if key == "aliases" and value != raw[key]:
        return "partial"
    return "configured"
