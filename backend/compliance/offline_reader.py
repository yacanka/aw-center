"""Read Certification Dashboard data from a locally selected AW Center SQLite file."""

from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta, timezone
from itertools import chain, groupby
from operator import itemgetter
from pathlib import Path
import json
import re
import sqlite3
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from orgs.project_catalog import ARTWORK_KEY

from .dashboard_analytics import (
    UNASSIGNED_PANEL_NAME, aggregate_dashboard, document_quality, paginate_dashboard_risks, publication_status,
    set_document_memberships,
)
from .risk import score_document
from .quality import released_on
from .presentation import presentation_snapshot


class DashboardReadError(ValueError):
    """The selected file is inaccessible, incompatible or contains invalid dashboard data."""


class ProjectNotFound(LookupError):
    """The requested project is unavailable for Certification Dashboard."""


_REQUIRED_COLUMNS = {
    "orgs_project": {"id", "slug", "name", "enabled", "label", "order", "artwork", "group_id"},
    "orgs_projectgroup": {"id", "key", "label"},
    "orgs_projectcapability": {"project_id", "domain"},
    "orgs_panel": {"id", "project_id", "name", "ata"},
    "compliance_coverpage": {"id", "project_id", "number", "issue"},
    "compliance_compliancedocument": {
        "id", "project_id", "panel_id", "cover_page_id", "status",
        "cat", "moc", "target_date", "revised_target_date", "release_date",
        "created_at",
    },
    "compliance_workflowevent": {"document_id", "sequence", "status", "effective_date"},
    "compliance_documentstatus": {"project_id", "value", "label"},
}
_MEMBERSHIP_COLUMNS = {
    "compliance_documentpanel": {"document_id", "panel_id"},
    "compliance_documentatachapter": {"document_id", "ata", "panel_chapter_id"},
    "orgs_panelatachapter": {"id", "panel_id", "project_id"},
}
# Only these fixed layouts may supply identifiers to the reader's SQL.
_DOCUMENT_COLUMN_LAYOUTS = (
    ("document_name", "document_no", "document_issue"),
    ("name", "number", "issue"),
)
_DOCUMENT_FIELDS = """
    d.id, d.{0} AS document_name, d.{1} AS document_no, d.{2} AS document_issue, {3} AS company,
    d.status, d.cat, d.moc, {4} AS moc_values, {5} AS publication_stage,
    panel.id AS panel_id, panel.name AS panel, panel.ata,
    cover.number AS cover_page_no, cover.issue AS cover_page_issue,
    d.target_date, d.revised_target_date, d.release_date
"""
_DOCUMENT_TABLES = """
    FROM compliance_compliancedocument AS d
    JOIN compliance_coverpage AS cover ON cover.id = d.cover_page_id AND cover.project_id = d.project_id
    LEFT JOIN orgs_panel AS panel ON panel.id = d.panel_id AND panel.project_id = d.project_id
"""
_PROJECT_DOCUMENTS = "WHERE d.project_id = ? ORDER BY d.created_at DESC, d.{0}, d.id"
_DATE_FIELDS = ("target_date", "revised_target_date", "release_date")
try:
    _ISTANBUL = ZoneInfo("Europe/Istanbul")
except ZoneInfoNotFoundError:
    # Windows may lack IANA data. Only today's Istanbul date uses this timezone.
    _ISTANBUL = timezone(timedelta(hours=3))


def _validate_schema(db):
    # Require ordinary tables and stored columns. A similarly named view or virtual table
    # must never redirect dashboard reads into unrelated database content.
    document_columns = set()
    stage = "''"
    names = {row["name"] for row in db.execute("PRAGMA main.table_list")}
    has_memberships = bool(names.intersection(_MEMBERSHIP_COLUMNS))
    tables = _REQUIRED_COLUMNS | (_MEMBERSHIP_COLUMNS if has_memberships else {})
    if "compliance_certificationtargetrevision" in names:
        tables["compliance_certificationtargetrevision"] = {"project_id", "version", "tc_date", "stc_date"}
    for table, required in tables.items():
        table_info = db.execute(f"PRAGMA main.table_list('{table}')").fetchone()
        if table_info is None or table_info["type"] != "table":
            raise DashboardReadError("The selected file does not have a supported AW Center schema.")
        columns = db.execute(f"PRAGMA main.table_xinfo('{table}')")
        stored = {column["name"] for column in columns if column["hidden"] == 0}
        if not required.issubset(stored):
            raise DashboardReadError("The selected file does not have a supported AW Center schema.")
        if table == "compliance_compliancedocument":
            document_columns = stored
        if table == "compliance_documentstatus" and "publication_stage" in stored:
            stage = ("(SELECT s.publication_stage FROM compliance_documentstatus AS s "
                     "WHERE s.project_id = d.project_id AND s.value = d.status)")
    for layout in _DOCUMENT_COLUMN_LAYOUTS:
        if document_columns.issuperset(layout):
            # Older snapshots have no publisher. Never use an identifier supplied by the file.
            company = "d.company" if "company" in document_columns else "''"
            methods = "d.moc_values" if "moc_values" in document_columns else "'[]'"
            return (*layout, company, methods, stage), tables
    raise DashboardReadError("The selected file does not have a supported AW Center schema.")


def _visible_projects(db):
    rows = db.execute("""
        SELECT p.id, p.slug, p.name, p.label, p."order", p.artwork, g.key AS group_key, g.label AS group_label,
               EXISTS(SELECT 1 FROM orgs_projectcapability AS f
                      WHERE f.project_id = p.id AND f.domain = 'office') AS office
        FROM orgs_project AS p
        JOIN orgs_projectcapability AS c ON c.project_id = p.id AND c.domain = 'certification'
        LEFT JOIN orgs_projectgroup AS g ON g.id = p.group_id
        WHERE p.enabled = 1
        ORDER BY p."order", p.name, p.id
    """)
    projects = {}
    for row in rows:
        slug = row["slug"]
        if slug in projects or not _valid_project(row):
            raise DashboardReadError("The selected file contains an invalid project.")
        projects[slug] = row
    return projects


def _valid_project(row):
    """The selected SQLite file may not have been created by AW Center."""
    def valid_code(value):
        return isinstance(value, str) and len(value) <= 50 and re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", value)

    def valid_text(value):
        return isinstance(value, str) and len(value) <= 255 and value.isprintable()

    if row["group_key"] is not None and not (valid_code(row["group_key"]) and valid_text(row["group_label"])):
        return False
    return (
        valid_code(row["slug"]) and valid_text(row["name"]) and valid_text(row["label"])
        and isinstance(row["order"], int) and 0 <= row["order"] <= 2147483647
        and isinstance(row["artwork"], str)
    )


def _selection(row):
    group = {"key": row["group_key"], "label": row["group_label"]} if row["group_key"] else None
    selection = {"order": row["order"], "label": row["label"] or row["name"], "group": group}
    if ARTWORK_KEY.fullmatch(row["artwork"]):
        selection["artwork"] = row["artwork"]
    return selection


def _project_id(db, slug, *, require_office=False):
    row = _visible_projects(db).get(slug)
    if row is not None and (not require_office or row["office"]):
        return row["id"]
    raise ProjectNotFound("This Certification Dashboard project is unavailable.")


def _certification_targets(db, project_id, tables):
    # Databases created before the targets migration have no milestone records.
    if "compliance_certificationtargetrevision" in tables:
        row = db.execute("""
            SELECT version, tc_date, stc_date FROM compliance_certificationtargetrevision
            WHERE project_id = ? ORDER BY version DESC LIMIT 1
        """, (project_id,)).fetchone()
        if row:
            return {
                "version": int(row["version"]),
                **{key: date.fromisoformat(row[key]).isoformat() if row[key] is not None else None
                   for key in ("tc_date", "stc_date")},
            }
    return {"version": 0, "tc_date": None, "stc_date": None}


def _read_document(row):
    result = dict(row)
    result["id"] = str(UUID(result["id"]))
    raw = result["moc_values"]
    if not isinstance(raw, str) or len(raw) > 128:
        raise DashboardReadError("Invalid MoC list.")
    methods = json.loads(raw)
    if not isinstance(methods, list) or not all(isinstance(m, str) and re.fullmatch("[0-9]", m) for m in methods):
        raise DashboardReadError("Invalid MoC method.")
    result["moc_values"] = sorted(set(methods))
    if not isinstance(result["company"], str) or len(result["company"]) > 128:
        raise DashboardReadError("The selected file contains an invalid document company.")
    for field in _DATE_FIELDS:
        if result[field] is not None:
            result[field] = date.fromisoformat(result[field])
    return result


def _membership_rows(db, project_id):
    panels, chapters = {}, {}
    for row in db.execute("""
        SELECT link.document_id, p.id, p.name
        FROM compliance_documentpanel AS link
        JOIN compliance_compliancedocument AS d ON d.id = link.document_id
        JOIN orgs_panel AS p ON p.id = link.panel_id AND p.project_id = d.project_id
        WHERE d.project_id = ?
    """, (project_id,)):
        panels.setdefault(row["document_id"], []).append((row["id"], row["name"]))
    for row in db.execute("""
        SELECT link.document_id, link.ata, c.panel_id
        FROM compliance_documentatachapter AS link
        JOIN compliance_compliancedocument AS d ON d.id = link.document_id
        LEFT JOIN orgs_panelatachapter AS c ON c.id = link.panel_chapter_id AND c.project_id = d.project_id
        WHERE d.project_id = ?
    """, (project_id,)):
        chapters.setdefault(row["document_id"], []).append((row["ata"], row["panel_id"]))
    return panels, chapters


def _analytics_records(db, project_id, schema):
    layout, tables = schema
    has_memberships = "compliance_documentpanel" in tables
    panels, chapters = _membership_rows(db, project_id) if has_memberships else ({}, {})
    rows = db.execute(
        f"""SELECT {_DOCUMENT_FIELDS.format(*layout)}, event.status AS event_status, event.effective_date AS event_date
            {_DOCUMENT_TABLES}
            LEFT JOIN compliance_workflowevent AS event ON event.document_id = d.id
            {_PROJECT_DOCUMENTS.format(*layout)}, event.sequence""",
        (project_id,),
    )
    for pk, group in groupby(rows, key=itemgetter("id")):
        first = next(group)
        document = _read_document(first)
        document.pop("event_status", None)
        document.pop("event_date", None)
        set_document_memberships(document, panels.pop(pk, ()), chapters.pop(pk, ()))
        entries = [
            (row["event_status"], date.fromisoformat(row["event_date"]))
            for row in chain((first,), group) if row["event_date"] is not None
        ]
        yield document, entries


def _public_document(document, entries, today):
    document["risk_level"] = score_document(document, today)[1]
    document["quality_issues"] = [key for key, n in document_quality(document, entries, today).items() if n]
    document.pop("publication_stage")
    methods = document.pop("moc_values")
    if methods:
        document["moc"] = ", ".join(methods)
    bucket = publication_status(document, today)
    document["delivery_bucket"] = f"issued:{bucket}" if released_on(document["release_date"], today) else bucket
    document["trimmed_cat"] = (document["cat"] or "").strip()
    if document["panel_id"] is None:
        document["panel_id"] = "unassigned"
        document["panel"] = UNASSIGNED_PANEL_NAME
    else:
        document["panel_id"] = str(document["panel_id"])
    document["ata"] = document["ata"] or ""
    for field in _DATE_FIELDS:
        if document[field] is not None:
            document[field] = document[field].isoformat()
    return document


class DashboardReader:
    """Read a local live database or an immutable, privately owned backup copy.

    Live WAL databases use SQLite's shared-memory coordination to see committed
    frames. Immutable mode is exclusively for a finalized standalone snapshot.
    """

    def __init__(self, path: Path, *, immutable=False):
        self.path = Path(path)
        self.immutable = immutable

    @contextmanager
    def _snapshot(self):
        try:
            path = self.path.resolve(strict=True)
            if not path.is_file():
                raise DashboardReadError("Select an AW Center SQLite file.")
            uri = f"{path.as_uri()}?mode=ro" + ("&immutable=1" if self.immutable else "")
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA trusted_schema = OFF")
                db.execute("PRAGMA query_only = ON")
                db.execute("BEGIN")
                layout = _validate_schema(db)
                yield db, layout
        except DashboardReadError:
            raise
        except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError, OverflowError) as exc:
            raise DashboardReadError("The selected AW Center database could not be read.") from exc

    def projects(self):
        """Validate the source and return enabled projects with the Certification feature."""
        with self._snapshot() as (db, schema):
            if self.immutable:
                # Verify the copied register pages before replacing the last good backup.
                for table in schema[1]:
                    result = db.execute(f"PRAGMA main.quick_check('{table}')").fetchone()
                    if result is None or result[0] != "ok":
                        raise DashboardReadError("The selected AW Center backup is damaged.")
            return [
                {
                    "slug": slug,
                    "name": row["name"],
                    "selection": _selection(row),
                    "office": bool(row["office"]),
                }
                for slug, row in _visible_projects(db).items()
            ]

    def dashboard(self, slug):
        """Return the same analytics contract as the project-scoped web dashboard."""
        with self._snapshot() as (db, layout):
            project_id = _project_id(db, slug)
            now = datetime.now(timezone.utc)
            statuses = db.execute(
                "SELECT value, label FROM compliance_documentstatus WHERE project_id = ? ORDER BY label, value",
                (project_id,),
            )
            summary = aggregate_dashboard(
                slug, _analytics_records(db, project_id, layout), [dict(row) for row in statuses],
                now.astimezone(_ISTANBUL).date(), now,
            )
            summary["certification_targets"] = _certification_targets(db, project_id, layout[1])
            return summary

    def presentation(self, slug):
        # This offline reader cannot verify live Organization grants for personal names.
        with self._snapshot() as (db, layout):
            project_id = _project_id(db, slug, require_office=True)
            now = datetime.now(timezone.utc)
            statuses = db.execute(
                "SELECT value, label FROM compliance_documentstatus WHERE project_id = ? ORDER BY label, value",
                (project_id,),
            )
            return presentation_snapshot(
                slug, _analytics_records(db, project_id, layout), [dict(row) for row in statuses],
                now.astimezone(_ISTANBUL).date(), now, _certification_targets(db, project_id, layout[1]),
            )

    def risks(self, slug, *, query):
        with self._snapshot() as (db, layout):
            project_id = _project_id(db, slug)
            records = _analytics_records(db, project_id, layout)
            return paginate_dashboard_risks(records, datetime.now(_ISTANBUL).date(), query)

    def documents(self, slug):
        """Return safe document fields and canonical delivery/CAT slices for drill-down."""
        with self._snapshot() as (db, layout):
            project_id = _project_id(db, slug)
            today = datetime.now(_ISTANBUL).date()
            return [
                _public_document(document, entries, today)
                for document, entries in _analytics_records(db, project_id, layout)
            ]
