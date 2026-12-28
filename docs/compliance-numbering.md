# Bulk cover page numbering

**Name** is required for manual creation and Excel/DOORS imports. Technical document
numbers are unique within each project, company and exact set of panels. Panel order
and ATA chapters do not affect matching. Unnumbered documents use
their name instead. A blank company matches only a blank company. A cover may be
shared across companies. In an exported workbook, keep the UUID and version to
edit the same document, including its company or panels.

Single-document Numarator creation assigns a number before persisting the document.
Unnumbered records have their own cover record and remain eligible for ordinary
edits and **Assign missing numbers**.

Editors can open **Assign missing numbers** beside **New** in the Compliance
Documents table. The preview uses only the active, unnumbered documents on the currently displayed
table page, after search and filters. It never fetches other pages. Users can deselect documents and choose one of the project's allowed
Numarator formats before submitting. Each selected format exposes its dynamic
context fields with required flags, default hints and maximum lengths. Supplied
Manual values apply to all selected documents and are frozen with each allocation request.
The exact, case-sensitive keywords `ata` and `moc` use the document's values.
Choose an assigned ATA when a document has multiple chapters. A single chapter
is selected automatically. The format receives the chapter without hyphens
while preserving leading zeros (`05-10` becomes `0510`).
`moc` sends the selected digit (including `0`) or `M` for multiple methods. The
allocation snapshot retains the individual digits for the document. Missing
required values or values longer than the format allows prevent submission.
Other keyword names, including `ATA` and `ata_chapter`, remain manual.

Select individual methods together in **MoC**. A row showing `4, 6` matches
either digit in the table filter and exports as `4, 6` to Excel and DOORS.
The filter option `M` includes both known combinations and old records with
unknown details. Clear a legacy `M` before selecting its individual methods.

The document API returns the numbering token in `moc` and the sorted, distinct
digits in `moc_values` (for example, `["4", "6"]`). Sending only `moc_values`
derives the token. An empty list clears the methods. Sending both `"moc": "M"`
and `"moc_values": []` records unknown details. A scalar-only `M` from a legacy
client or workbook preserves any existing combination. Repeating the query
parameter (`?moc=4&moc=6`) selects documents matching any listed method.

Requests are submitted sequentially through the existing document allocation API.
Each document retains its own operation ID and versioned snapshot for retries.
Existing allocations are recovered first and keep their original format. Failed
rows do not prevent other selected rows from being queued. The panel polls results
while open and applies completed documents to the table. Queued work continues
when the panel closes; leaving the project stops submitting remaining rows.

**Retry unfinished** reuses existing allocations rather than generating replacement
numbers. After leaving the page, reopen the document editor to recover an unfinished
allocation, including a number already bound locally but awaiting Numarator's
mark-used confirmation. Version conflicts and shared unnumbered
cover pages retain the existing allocation API's validation and audit behavior.

The list API accepts `missing_cover_page=true|false` in addition to its existing
project scope, ordering and pagination. An unfinished allocation blocks permanent
deletion of the document. Completed allocations retain the number and cover page
after document deletion. The read-only
`compliance.describe_numbering_format` job reads the selected format through the
existing local worker and publishes an owner-scoped, verified JSON artifact.
The web process never receives the Numarator API key. Numarator configuration and a running allocation worker
are required to complete numbering.

Single-document numbering uses the same field component and validation. Optional
blank inputs use the defaults declared by Numarator; required fields prevent
submission. Format lookup errors block new allocations instead of silently
assuming a format has no custom fields. Legacy API callers that omit
`context_data` retain the implicit project context; explicit context objects are
forwarded as supplied except for `ata` and `moc` keys, which the backend resolves
from the validated document input (or existing document for omitted fields).
Only keys present in the context request trigger this mapping; no keywords are
added to unrelated formats. Resolved values are persisted when the allocation is
created and reused on retries. Empty document values are omitted, allowing optional
Numarator defaults while required-field validation still blocks number generation.
Project authorization remains tied to the route and model.
