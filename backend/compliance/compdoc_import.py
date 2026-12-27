"""Helpers for tolerant compliance-document Excel imports."""

from dataclasses import dataclass
from difflib import SequenceMatcher
import re

REQUIRED_IMPORT_FIELDS = ("document_name",)

LIST_IMPORT_FIELDS = ("signature_panel", "requirements")
HEADER_SCAN_ROWS = 5
FUZZY_MATCH_THRESHOLD = 0.84
PREFERRED_STATUS_HEADERS = ("statü2", "statü")

TRACKING_HEADERS = {
    "ad": "document_name", "no": "document_no", "issue": "document_issue",
    "hedef tarih": "revised_target_date", "eski hedef": "target_date", "teslim tarihi": "release_date",
    "panel": "panel", "moc": "moc", "cat": "cat", "remarks aw": "notes",
}
TRACKING_SIGNATURE = {"ad", "no", "statü", "hedef tarih", "eski hedef", "teslim tarihi"}
TRACKING_HELPERS = {"", "arama filtreleme", "manual filtreleme", "teslim", "durum", "gecikme"}
STRUCTURED_PANELS_HEADER = "panel ata assignments"

FIELD_ALIASES = {
    "id": ("record id", "document id", "kayıt kimliği", "belge kimliği"),
    "document_name": (
        "name", "document name", "doc name", "document title", "title", "isim", "ad",
        "technical document name", "technical doc name", "tech document name", "tech doc name",
        "uyum dokümanı", "doküman adı", "belge adı", "doküman ismi",
    ),
    "document_no": (
        "number", "document number", "doc no", "tech doc no", "technical doc no",
        "technical document no", "technical document number", "technical doc number",
        "tech document number", "tech doc number", "td no", "belge no", "doküman numarası",
        "teknik doküman no", "uyum dokümanı no",
    ),
    "document_issue": (
        "issue", "document revision", "doc issue", "tech doc issue", "technical document issue",
        "technical doc issue", "tech document issue", "td issue", "belge revizyonu",
        "doküman revizyonu", "doküman sürümü",
    ),
    "company": ("şirket", "firma"),
    "panel": ("panel", "panel name", "discipline", "panel adı", "komite", "kurul"),
    "signature_panel": ("signature panel", "sign panel", "approval panel", "imza paneli", "onay paneli"),
    "ata": (
        "ata",
        "ata chapter",
        "ata chapter no",
        "ata chapter number",
        "ata no",
        "ata number",
        "chapter",
        "chapter no",
        "ata bölümü",
        "ata numarası",
    ),
    "responsible": ("responsible", "owner", "document owner", "assignee", "person in charge", "sorumlu", "belge sorumlusu"),
    "status": (*PREFERRED_STATUS_HEADERS, "status", "state", "document status", "durum", "belge durumu"),
    "cat": ("cat", "category", "loi", "classification", "kategori", "sınıflandırma"),
    "moc": ("moc", "means of compliance", "compliance method", "uyum yöntemi", "uyum gösterim yöntemi"),
    "mom_no": ("mom no", "mom number", "meeting minutes no", "minutes no", "toplantı tutanağı no", "tutanak numarası"),
    "cover_page_no": (
        "cover page no", "cover page number", "cover no", "cp no",
        "uyum kapagı no", "uyum kapağı no", "coverpage no", "kapak no", "kapak numarası",
    ),
    "cover_page_issue": (
        "cover page issue", "cover page revision", "cover issue", "cp issue",
        "kapak revizyonu", "kapak sürümü", "uyum kapağı revizyonu",
    ),
    "effective_date": ("status effective date", "geçerlilik tarihi", "durum tarihi"),
    "target_date": ("ubm target date", "target date", "planned date", "hedef tarih", "planlanan tarih"),
    "revised_target_date": (
        "ubm revised target date", "revised target date", "revised planned date",
        "revize hedef tarih", "güncellenen hedef tarih",
    ),
    "release_date": ("ubm delivery date", "delivery date", "delivered date", "teslim tarih", "teslim tarihi", "yayın tarihi"),
    "requirements": ("requirements", "requirement", "reqs", "gereksinim", "gereksinimler"),
    "status_flow": ("status flow", "workflow", "status history", "flow"),
    "notes": ("notes", "note", "comments", "remarks", "açıklama", "not", "notlar"),
}

# Removed references must never fuzzy-match the surviving primary reference.
REMOVED_FIELD_HEADERS = frozenset({
    "delivered tech doc issue", "delivered technical document issue",
    "delivered issue", "delivery issue", "delivered tech doc issue 2",
    "delivered technical document issue 2", "delivered issue 2", "delivery issue 2",
    "document no 2", "document number 2", "doc no 2",
    "tech doc no 2", "technical doc no 2", "technical document no 2", "td no 2",
    "tech doc number 2", "technical doc number 2", "tech document number 2", "technical document number 2",
    "document issue 2", "document revision 2", "doc issue 2",
    "tech doc issue 2", "technical doc issue 2", "tech document issue 2", "technical document issue 2", "td issue 2",
    "path", "file path", "document path", "reference path", "location",
    "dosya yolu", "belge yolu", "doküman yolu", "konum",
})


@dataclass(frozen=True)
class HeaderMappingResult:
    """Describe the selected Excel header row and model-field column mapping."""

    header_row_index: int
    column_mapping: dict[str, str]
    missing_fields: list[str]
    sheet_name: str | int = 0
    tracking_dashboard: bool = False

    @property
    def match_score(self) -> tuple[int, int]:
        """Prefer required matches; optional-only values must not displace headers."""
        fields = set(self.column_mapping.values())
        if "document_name" not in fields:
            return 0, int("cover_page_no" in fields)
        if "cover_page_no" in fields:
            return 4, 0
        if self.tracking_dashboard:
            return 3, 0
        return (2 if "document_no" in fields else 1), len(fields)


def normalize_header(value) -> str:
    """Normalize a model or spreadsheet header for deterministic matching."""

    text = "" if value is None else str(value)
    text = text.strip().casefold().replace("\u0307", "").replace("ı", "i").replace("_", " ")
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def model_field_to_header(field_name: str) -> str:
    """Convert a serializer/model field name into a normalized header label."""

    return normalize_header(field_name.replace("_", " "))


def build_alias_lookup(model_fields: set[str]) -> dict[str, str]:
    """Create a normalized alias-to-model-field lookup for importable fields."""

    lookup = {model_field_to_header(field): field for field in sorted(model_fields)}
    for field, aliases in FIELD_ALIASES.items():
        if field not in model_fields:
            continue
        lookup.update({normalize_header(alias): field for alias in aliases})
    return lookup


def find_fuzzy_field(normalized_header: str, alias_lookup: dict[str, str]) -> str | None:
    """Return the closest field when the header is confidently similar."""

    best_alias = ""
    best_score = 0.0
    for alias, field in alias_lookup.items():
        # A similar header such as "Company 2" must not change document identity.
        if field in {"record_version", "company"}:
            continue
        score = SequenceMatcher(None, normalized_header, alias).ratio()
        if score > best_score:
            best_alias, best_score = alias, score
    if best_score < FUZZY_MATCH_THRESHOLD:
        return None
    return alias_lookup[best_alias]


def map_headers(columns, model_fields: set[str]) -> dict[str, str]:
    """Reserve exact matches before assigning fuzzy matches to the remaining fields."""

    mapping = {}
    used_fields = set()
    alias_lookup = build_alias_lookup(model_fields)
    candidates = [(column, normalize_header(column)) for column in columns]
    headers = {normalized for _, normalized in candidates}
    preferred_status = next((name for name in PREFERRED_STATUS_HEADERS if name in headers), None)
    fuzzy_candidates = []
    for column, normalized in candidates:
        if not normalized or normalized in REMOVED_FIELD_HEADERS:
            continue
        if normalized == STRUCTURED_PANELS_HEADER and "panel_assignments" in model_fields:
            mapping[column] = "panel_assignments"
            used_fields.add("panel_assignments")
            continue
        if normalized not in alias_lookup:
            fuzzy_candidates.append((column, normalized))
            continue
        field = alias_lookup[normalized]
        if field == "status" and preferred_status and normalized != preferred_status:
            continue
        if field not in used_fields:
            mapping[column] = field
            used_fields.add(field)
    for column, normalized in fuzzy_candidates:
        field = find_fuzzy_field(normalized, alias_lookup)
        if field and field not in used_fields:
            mapping[column] = field
            used_fields.add(field)
    return {column: mapping[column] for column, _ in candidates if column in mapping}


def choose_header_row(excel_file, pandas_module, model_fields: set[str], *, sheet_name=0) -> HeaderMappingResult:
    """Find required headers in the first five rows of the requested sheet."""

    best_result = None
    for header_index in range(HEADER_SCAN_ROWS):
        dataframe = try_read_excel_header(excel_file, pandas_module, header_index, sheet_name=sheet_name)
        if dataframe is None:
            continue
        columns = dataframe.columns
        mapping = map_headers(columns, model_fields)
        normalized = {column: normalize_header(column) for column in columns}
        tracking_dashboard = TRACKING_SIGNATURE <= set(normalized.values())
        if tracking_dashboard:
            exact = {
                column: TRACKING_HEADERS[value]
                for column, value in normalized.items()
                if value in TRACKING_HEADERS and TRACKING_HEADERS[value] in model_fields
            }
            reserved = set(exact.values())
            mapping = {
                column: exact[column] if column in exact else mapping[column]
                for column, value in normalized.items()
                if column in exact or (
                    column in mapping and mapping[column] not in reserved and value not in TRACKING_HELPERS
                )
            }
        missing = get_missing_required_fields(mapping.values(), model_fields)
        result = HeaderMappingResult(header_index, mapping, missing, sheet_name, tracking_dashboard)
        if best_result is None or result.match_score > best_result.match_score:
            best_result = result
        if hasattr(excel_file, "seek"):
            excel_file.seek(0)
        if result.match_score[0] == 4:
            break
    return best_result or HeaderMappingResult(
        0, {}, get_missing_required_fields((), model_fields), sheet_name,
    )


def try_read_excel_header(excel_file, pandas_module, header_index: int, *, sheet_name=0):
    """Read one candidate Excel header row and tolerate missing rows."""

    try:
        return pandas_module.read_excel(excel_file, sheet_name=sheet_name, header=header_index, nrows=0)
    except ValueError:
        if hasattr(excel_file, "seek"):
            excel_file.seek(0)
        return None


def get_missing_required_fields(mapped_fields, model_fields: set[str]) -> list[str]:
    """Return required import fields that were not mapped from the spreadsheet."""

    required_fields = [field for field in REQUIRED_IMPORT_FIELDS if field in model_fields]
    mapped_field_set = set(mapped_fields)
    return [field for field in required_fields if field not in mapped_field_set]


def get_unmapped_columns(columns, column_mapping: dict[str, str]) -> list[str]:
    """Return spreadsheet columns that were not matched to model fields."""

    return [str(column) for column in columns if column not in column_mapping]


def build_mapping_preview(columns, header_result: HeaderMappingResult) -> dict:
    """Build a frontend-safe import mapping preview payload."""

    mapped_columns = [
        {"source": str(source), "target": target}
        for source, target in header_result.column_mapping.items()
    ]
    return {
        "header_row": header_result.header_row_index + 1,
        "mapped_columns": mapped_columns,
        "unmapped_columns": get_unmapped_columns(columns, header_result.column_mapping),
        "missing_columns": header_result.missing_fields,
    }


def read_mapped_excel(excel_file, pandas_module, header_result: HeaderMappingResult):
    """Read Excel data using the selected header row and normalized field names."""

    dataframe = pandas_module.read_excel(
        excel_file, sheet_name=header_result.sheet_name, header=header_result.header_row_index,
    )
    return dataframe.loc[:, list(header_result.column_mapping)].rename(
        columns=header_result.column_mapping
    )
