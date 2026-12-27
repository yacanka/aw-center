"""Names and limits for the editable Compliance Documents workbook."""

from .status_catalog import display_status_label


REGISTER_SHEET = "Compliance Documents"
PANELS_SHEET = "Panel Atamaları"
METADATA_SHEET = "_AW Center Compliance"
FORMAT_TAG = "AW Center Compliance Documents"
FORMAT_VERSION = 2
MAX_PANEL_ROWS = 100_000

REGISTER_HEADERS = {
    "id": "AW Center Kimliği",
    "record_version": "Kayıt Sürümü",
    "document_name": "Belge Adı",
    "document_reference": "Belge Referansı",
    "signature_panel": "İmza Panelleri",
    "cover_page_no": "Kapak No",
    "cover_page_issue": "Kapak Revizyonu",
    "document_no": "Belge No",
    "document_issue": "Belge Revizyonu",
    "responsible": "Sorumlu",
    "cat": "CAT",
    "moc": "MOC",
    "mom_no": "MoM No",
    "requirements": "Gereksinimler",
    "status": "Durum",
    "effective_date": "Durum Tarihi",
    "target_date": "Hedef Tarih",
    "revised_target_date": "Revize Hedef Tarih",
    "release_date": "Yayın Tarihi",
    "notes": "Notlar",
    "company": "Company",
}
PANEL_HEADERS = (REGISTER_HEADERS["document_reference"], "Panel", "ATA")
IDENTITY_COLUMNS = frozenset({"id", "record_version"})
TEXT_COLUMNS = frozenset({
    "document_reference", "document_no", "document_issue", "cover_page_no", "cover_page_issue",
    "cat", "moc", "mom_no", "company", *IDENTITY_COLUMNS,
})


def workbook_status_label(value, labels):
    """Display the project label without the UI's calculated status suffixes."""
    label = labels.get(value)
    return display_status_label(value, label) if label else value.replace("_", " ").capitalize()
