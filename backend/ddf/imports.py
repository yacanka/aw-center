"""Read the supported DDF table layout without collapsing independent cells."""

from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError


class DDFImportError(Exception):
    """A safe explanation of an unreadable Word package or unsupported DDF layout."""

    def __init__(self, detail, *, row=None, cell=None):
        super().__init__(detail)
        # Coordinates use the same one-based, merged-cell-aware layout as the public detail.
        self.location = {key: value for key, value in (("row", row), ("cell", cell)) if value is not None}


def read_ddf(uploaded_file):
    try:
        document = Document(uploaded_file)
        if document._element.body is None:
            raise DDFImportError("The Word document has no body containing the DDF table.")
        rows = [cell_texts(row) for table in document.tables for row in table.rows]
    except (BadZipFile, PackageNotFoundError, KeyError) as error:
        raise DDFImportError("The Word file is missing a required document component or is incomplete.") from error
    except (XMLSyntaxError, IndexError, ValueError) as error:
        raise DDFImportError("The Word document contains damaged or unsupported document data.") from error

    _validate_layout(rows)
    return {
        "project": rows[0][1],
        "doc_name": rows[1][1],
        "doc_no": rows[2][1],
        "doc_issue": rows[2][3],
        "date": rows[2][5],
        "commentor": rows[3][1],
        "comments": rows[5:],
    }


def _validate_layout(rows):
    if not rows:
        raise DDFImportError("The Word document contains no table rows for a DDF.")
    if len(rows) < 5:
        raise DDFImportError("The DDF needs four rows of document details followed by a comment header row.")
    # Metadata has label/value pairs; comments have at least number, authority,
    # and text. Do not assume label language or remove repeated field values.
    fields = (("project",), ("document name",), ("number", "issue", "date"), ("reviewer",))
    for number, labels in enumerate(fields, start=1):
        if len(rows[number - 1]) < 2 * len(labels):
            raise DDFImportError(
                f"DDF row {number} needs separate label and value cells for {', '.join(labels)}.",
                row=number,
            )
    for number, labels in enumerate(fields, start=1):
        for index, label in enumerate(labels):
            if not rows[number - 1][2 * index]:
                raise DDFImportError(
                    f"The {label} label is missing in DDF row {number}, cell {2 * index + 1}.",
                    row=number, cell=2 * index + 1,
                )
    for number, row in enumerate(rows[4:], start=5):
        if len(row) < 3:
            raise DDFImportError(
                f"DDF row {number} needs at least three cells for the comment number, authority and review text.",
                row=number,
            )


def cell_texts(row):
    # python-docx repeats the same XML cell for spanned grid positions. Only
    # those repeats are merged; equal text in distinct cells remains intact.
    seen, values = set(), []
    for cell in row.cells:
        if cell._tc not in seen:
            seen.add(cell._tc)
            values.append(cell.text.strip().replace("\n", " "))
    return values
