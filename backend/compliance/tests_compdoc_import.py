from unittest import TestCase

from compliance.compdoc_import import (
    HeaderMappingResult,
    build_alias_lookup,
    build_mapping_preview,
    choose_header_row,
    map_headers,
    normalize_header,
)


MODEL_FIELDS = {
    "id",
    "document_name",
    "panel",
    "ata",
    "responsible",
    "status",
    "cat",
    "moc",
    "cover_page_no",
    "cover_page_issue",
    "document_no",
    "document_issue",
    "signature_panel",
    "mom_no",
    "requirements",
    "effective_date",
    "target_date",
    "revised_target_date",
    "release_date",
    "notes",
}


class FakeExcelFile:
    """Minimal seek-compatible Excel file double for header selection tests."""

    def seek(self, position):
        """Accept seek calls made between header-row probes."""


class FakeDataFrame:
    """Minimal dataframe double exposing only columns."""

    def __init__(self, columns):
        """Store fake dataframe columns."""

        self.columns = columns


class FakePandas:
    """Minimal pandas double that returns per-header fake dataframes."""

    columns_by_header = {
        0: ["Exported by AW Center", None, None],
        1: [
            "Document Name",
            "Panel",
            "Owner",
            "State",
            "LOI",
            "Means of Compliance",
            "Cover Page Number",
            "Cover Page Issue",
            "Technical Document No",
            "Technical Document Issue",
        ],
    }

    @classmethod
    def read_excel(cls, excel_file, header=0, nrows=None, sheet_name=0):
        """Return a fake dataframe for the requested header row."""

        return FakeDataFrame(cls.columns_by_header[header])


class ComplianceDocumentImportMappingTests(TestCase):
    def test_recognizes_document_and_cover_page_headers_as_exact_aliases(self):
        lookup = build_alias_lookup(MODEL_FIELDS)
        for header, field in (
            ("uyum dokümanı", "document_name"),
            ("ad", "document_name"),
            ("doküman adı", "document_name"),
            ("statü", "status"),
            ("statü2", "status"),
            ("uyum kapagı no", "cover_page_no"),
            ("uyum kapağı no", "cover_page_no"),
            ("coverpage no", "cover_page_no"),
            ("cover page no", "cover_page_no"),
        ):
            with self.subTest(header=header):
                self.assertEqual(lookup.get(normalize_header(header)), field)

    def test_prefers_statu2_then_statu_over_other_status_headers(self):
        for columns, expected in (
            (["Durum", "Statü", "Statü2"], "Statü2"),
            (["Statü2", "Statü", "Durum"], "Statü2"),
            (["Durum", " STATÜ2 "], " STATÜ2 "),
            (["Durum", "Statü"], "Statü"),
            (["Status", "Statü"], "Statü"),
            (["Durum"], "Durum"),
            (["State", "Durum"], "State"),
        ):
            with self.subTest(columns=columns):
                self.assertEqual(map_headers(columns, MODEL_FIELDS), {expected: "status"})

    def test_maps_static_multilingual_aliases_to_model_fields(self):
        mapping = map_headers(
            ["İsim", "Document Name", "MOC", "Tech Document Number", "ATA Chaptre"],
            MODEL_FIELDS,
        )

        self.assertEqual(mapping["İsim"], "document_name")
        self.assertEqual(mapping["MOC"], "moc")
        self.assertEqual(mapping["Tech Document Number"], "document_no")
        self.assertEqual(mapping["ATA Chaptre"], "ata")

    def test_maps_fuzzy_header_typo_when_similarity_is_confident(self):
        mapping = map_headers(["Documnt Name", "Cover Page Numbr"], MODEL_FIELDS)

        self.assertEqual(mapping["Documnt Name"], "document_name")
        self.assertEqual(mapping["Cover Page Numbr"], "cover_page_no")

    def test_selects_second_row_when_it_contains_import_headers(self):
        header_result = choose_header_row(FakeExcelFile(), FakePandas, MODEL_FIELDS)

        self.assertEqual(header_result.header_row_index, 1)
        self.assertFalse(header_result.missing_fields)

    def test_builds_preview_with_mapped_and_unmapped_columns(self):
        header_result = choose_header_row(FakeExcelFile(), FakePandas, MODEL_FIELDS)
        preview = build_mapping_preview(FakePandas.columns_by_header[1] + ["Ignored"], header_result)

        self.assertEqual(preview["header_row"], 2)
        self.assertIn({"source": "Document Name", "target": "document_name"}, preview["mapped_columns"])
        self.assertEqual(preview["unmapped_columns"], ["Ignored"])

    def test_preview_includes_missing_columns_for_incomplete_mapping(self):
        header_result = HeaderMappingResult(0, {"Document Name": "document_name"}, ["panel"])
        preview = build_mapping_preview(["Document Name", "Unknown"], header_result)

        self.assertEqual(preview["missing_columns"], ["panel"])

    def test_exact_headers_take_precedence_over_earlier_fuzzy_matches(self):
        self.assertEqual(
            map_headers(["Documnt Name", "DOKÜMAN İSMİ", "Document Name", "Uyum Dokümanı No"], MODEL_FIELDS),
            {"DOKÜMAN İSMİ": "document_name", "Uyum Dokümanı No": "document_no"},
        )

    def test_supports_bilingual_headers_for_every_importable_field(self):
        lookup = build_alias_lookup(MODEL_FIELDS)
        for field, turkish, english in (
            ("id", "Kayıt Kimliği", "Record ID"),
            ("document_name", "Belge Adı", "Document Title"),
            ("document_no", "Teknik Doküman No", "Document Number"),
            ("document_issue", "Doküman Revizyonu", "Document Revision"),
            ("cover_page_no", "Kapak Numarası", "Cover Page Number"),
            ("cover_page_issue", "Kapak Revizyonu", "Cover Page Revision"),
            ("panel", "Panel Adı", "Panel Name"),
            ("signature_panel", "Onay Paneli", "Approval Panel"),
            ("ata", "ATA Bölümü", "ATA Chapter"),
            ("responsible", "Belge Sorumlusu", "Document Owner"),
            ("cat", "Sınıflandırma", "Classification"),
            ("moc", "Uyum Yöntemi", "Means of Compliance"),
            ("mom_no", "Toplantı Tutanağı No", "Meeting Minutes No"),
            ("requirements", "Gereksinim", "Requirement"),
            ("status", "Belge Durumu", "Document Status"),
            ("effective_date", "Geçerlilik Tarihi", "Status Effective Date"),
            ("target_date", "Planlanan Tarih", "Planned Date"),
            ("revised_target_date", "Güncellenen Hedef Tarih", "Revised Planned Date"),
            ("release_date", "Yayın Tarihi", "Delivery Date"),
            ("notes", "Notlar", "Comments"),
        ):
            with self.subTest(field=field):
                self.assertEqual(lookup.get(normalize_header(turkish)), field)
                self.assertEqual(lookup.get(normalize_header(english)), field)

    def test_ignored_path_headers_are_never_used_as_document_fields(self):
        columns = ["Path", "file path", "document path", "location", "Dosya Yolu",
                   "Belge Yolu", "Doküman Yolu", "Konum", "Document No"]
        self.assertEqual(map_headers(columns, MODEL_FIELDS), {"Document No": "document_no"})

    def test_maps_technical_document_columns_from_cover_page_workbooks(self):
        columns = ["Technical Document Name", "Technical Document Number", "Technical Document Issue"]
        self.assertEqual(map_headers(columns, MODEL_FIELDS), {
            "Technical Document Name": "document_name",
            "Technical Document Number": "document_no",
            "Technical Document Issue": "document_issue",
        })

    def test_canonical_secondary_document_headers_do_not_match_primary_fields(self):
        columns = ["Document No 2", "Document Number 2", "Document Issue 2", "Document Revision 2"]
        self.assertEqual(map_headers(columns, MODEL_FIELDS), {})
