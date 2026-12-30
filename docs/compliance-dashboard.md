# Compliance dashboard

The Compliance Docs home at `/app/compdocs/home` uses the authenticated,
project-role-protected `GET /api/projects/<slug>/compliance-documents/dashboard/`.
`compliance.dashboard` owns the read-only aggregation of canonical documents and
sequence-ordered `WorkflowEvent` records. Table pagination does not limit analytics.

## Dashboard User

Assign the built-in **Dashboard User** role from the Users screen to open a
dedicated Certification Dashboard workspace at sign-in. Assign each user's
Compliance project roles separately to control which projects and actions they
can access. The project picker opens the project dashboard or Compliance
Documents. The document row menu offers single-document cover generation.
The server enforces this scope even when the account has other AW Center roles.
For DOORS imports, a Dashboard User with Compliance edit access can use modules
already mapped to their projects. DocProof lookups use document numbers from
projects the user can read.

## Executive Summary

The web dashboard and read-only Windows viewer open on **Detailed Dashboard**.
Both views share the panel and ATA selector and the five linked document totals.
**Total documents** counts active documents in the current scope. **Actual**
includes documents with a release date through today. **Planned** counts current
targets through today, using the revised date when present. Schedule variance
is Actual minus Planned. A positive value means the project is ahead of schedule.

The detailed view contains the four charts and panel breakdown. In **Document CAT**, select **All**, **Actual** or **Not issued**. The percentages and document
links use the selected population, including uncategorized documents. **In design**
indicates an unissued document whose current target is today or later.

**Executive Summary** shows data quality, panel health and risk
level filters with paginated priorities. Panel health uses the unrounded share of delayed
documents in the panel. Green indicates zero delays, yellow covers positive
shares through 10%, and red indicates more than 10%. Empty panels have no rating.

The unissued MoC chart counts a document once in each of its known methods.
For example, a document with methods 4 and 6 counts in both bars and once in the
document total. Legacy `M` records with no method details have a separate category.

## Current holder

The document register and the dashboard show the team holding each status.
Design holds `to_be_issued`, `expected`, `delayed`, `to_be_updated` and
`to_be_re-submitted`. Airworthiness holds `missing_target`,
`airworthiness_review` and `unknown`. The authority holds `authority_review`.
Approval ends the handoff. A dash indicates an unmapped project status.
This display leaves responsible contacts and workflow history unchanged.
The delivery chart groups unissued documents by deadline. The register
shows the workflow stage of each document.

## Check Quality

In the web register, **Check Quality** beside **Check Issues** checks the project,
the filtered results across pages, or up to 10,000 selected documents. The check
is read-only. Open a result to inspect its document. The Excel report has
**Summary**, **Issues** and **Data** sheets.

The 14 rules cover publication evidence, timing, MoC codes, missing target,
panel, ATA and cover page, unknown status and workflow chronology. The report
counts each affected document once even if it has multiple findings. Legacy
`M` without methods and unclassified publication stages appear as unchecked
items and do not increase the finding count. See [status settings](compliance-statuses.md).

The project compliance API accepts POST requests to `quality/check/` and
`quality/export/` with a `scope` of `project`, `filtered` (with register
`filters`) or `selected` (with document `ids`). Both require a session,
project read access and CSRF protection.

## Generate Presentation

Choose sections, language and panels to download one PowerPoint file. The
project summary always covers the whole project when included. The panel
selection applies to panel summaries, burndown charts, delayed documents
and assignments. The application fetches a fresh report from
`dashboard/presentation/` and generates the file locally. Tables remain
editable in PowerPoint. Burndown charts are images.

The web report includes CVE names only with Organization read access. It
resolves assignments by ATA chapter, then panel, then project. The offline
viewer omits these names because it cannot verify current Organization roles.

## Download the charts

Use the download icon next to **Updated** in the detailed dashboard toolbar
to save **Document status**, **Document CAT**,
**Schedule and delivery burndown** and **Document release status** together as
`dashboard-charts.png`. Both applications render the current filters and labels
locally in two columns, including on narrow screens. Changing scope or leaving
the detailed view cancels the pending download.

Choose **Açık** (light) or **Koyu** (dark). Leave **Şeffaf arka plan** on to
place the graphic over a slide background. Choose a theme with enough text
contrast for that slide. Turn transparency off to include the card background.
These choices only affect the download.

**PNG indir · 3×** creates an image 3,720 pixels wide. Height follows the contents.
For unusually large images the dialog offers 2× when it fits the size limit.

## Importing ATA chapters

The Compliance Documents workbook import accepts an ATA chapter on its own or
within a description. For example, `12-34 ABC` and `Hydraulics (1234)` both
resolve to `12-34`, and `Chapter 12 general` resolves to `12-00`. Enter multiple
chapters on separate lines. A document can have several panels. When the
catalog and workbook evidence leave more than one possible panel, the
import stores the chapter on the document and reports an assignment warning.

### Proposed import corrections

Before confirming an Excel or DOORS import, review **Proposed corrections**.
A standalone three-digit ATA such as `190` becomes `0190` and is stored as
`01-90`. The preview identifies redundant blank lines by source row, field and
line number. Check the mapping before accepting the changes. If the remaining
names, numbers and issues cannot be matched safely, correct the source and
preview it again. Other validation and authorization checks still apply.

Confirming saves the reviewed values for accepted documents and records the
corrections with the import warnings. Cancelling leaves the register unchanged.
Neither operation edits the original workbook or the DOORS module.

## Document actions

Use **Export → Export Excel** for the complete active project register, including
documents outside the current table filters. It uses the same export as the
former Overview shortcut.

Right-click a row or use its actions menu to edit a document with edit access
or create its DOCX cover page. Save a cover number and issue first. The cover
uses saved values, the configured template and the project name when no cover
label rule is configured. AS and CVE names require Organization read access.

## Permanent deletion

A project Compliance Manager or an active Superuser can select **Delete** in
a document’s workspace. The dialog identifies the document and requires
confirmation. Deletion is permanent and applies to one document at a time.

`DELETE /api/projects/<slug>/compliance-documents/<uuid>/` requires the session,
CSRF protection and a JSON body with `version` and `confirm_document_id` matching
the selected document. Success returns `204`. An outdated version or unfinished
number allocation returns `409` and leaves the document intact.

Deletion removes the register entry, workflow events, panel and ATA links,
personal follows and their comparison results. Document history, the deletion
audit, cover pages and completed number allocations remain. The Windows viewer
is read-only and reflects deletions when refreshed from an updated source.

## Dashboard response

The response includes `project`, `total` and canonical
`status_counts`. Added fields include `chart_status_counts`, `timeline`,
`performance`, `pending_days`, `risk`, `data_quality`, `generated_at` and `panels`.
Each ATA row includes a stable `id`, owning `panel_id`, display `panel`, `ata` and
`analytics`. A document counts once in project totals, once for each named
panel membership, and once for each resolved ATA scope. `unassigned` identifies
documents without a panel.

The web dashboard and Windows viewer show one row per panel in both **Document Name**
and **Cover Page Number**. Each distinct name or number counts once within each
matching panel. Values match exactly after trimming whitespace. Blank values count
separately. These counts apply only to the breakdown table. Focusing a panel
shows all underlying documents in charts, risk priorities and document links.

Each group counts under its least advanced publication status. Unreleased documents
take precedence in the order delayed, missing target, expected. The remaining order
is In Design, unknown or custom, to be updated, AW review, to be re-submitted,
authority review, authority approved. Custom status ties use the status code.

**ATA based**
appears when an active document has a saved chapter. Chapters with no resolved
panel appear in `unassigned_ata_groups`. Selecting one matches that chapter
even if the document has other panels.

Double-clicking a breakdown row, or selecting it with Enter/Space, focuses all charts,
performance metrics, active counts, quality signals and risk priorities together.
The risk list and document links retain the selected scope. Repeating the
selection or clearing the panel selector restores project totals. Changing projects
or switching breakdowns resets the selection.
All analytics views share one response from the dashboard API.

Status, publication-status and CAT distributions show only positive categories in
both the chart arcs and the accompanying lists. Empty publication groups retain
their heading and empty message; an all-zero distribution shows the existing empty
state. Each scope exposes CAT counts for all documents in `cat_counts` and
for the two release groups in `publication.issued.cat_counts` and
`publication.not_issued.cat_counts`. The public snapshot schema remains unchanged.

On a project dashboard, open **Ayarlar** next to **Proje dokümanları** and turn
on **Pasta grafiklerde değerleri göster** to show counts and percentages on
Document status and Document CAT. The switch is off by default. Labels that
cannot fit a slice use leader lines above or below the ring. The card can grow
vertically while the chart keeps its diameter. Hover and document links still work.

**Remaining today** shows outstanding documents for the selected scope through
today's Istanbul calendar date. It compares the initial schedule, the revised
schedule when available, and actual releases. In **Ayarlar**, you can hide these
counts or either certification milestone independently. The burndown date axis
adapts automatically by default. Choosing 1, 2, 3, 6 or 12 months fixes the
spacing from the first month of the selected schedule. Narrow charts rotate
the dates and scroll horizontally when needed. A fixed-width PNG may show
fewer labels when the schedule has more than 20 dates on the axis.

Use the expand icon beside the burndown title to inspect the selected scope.
Zoom with the mouse wheel over the plot or the magnifying glass buttons.
Drag the zoomed chart horizontally to move through dates. With focus on the
chart, the left and right arrow keys move by half the visible period. The
reset icon restores the full schedule. Escape closes the dialog. Zoom applies only to this dialog
and leaves the dashboard, saved settings and chart download unchanged.

The browser stores chart preferences locally per project. The Windows viewer
saves its own per-project settings and a viewer-wide **Sistem**, **Açık** or
**Koyu** theme preference under `%LOCALAPPDATA%\AWCenter\CertificationDashboard\settings`.
The authenticated loopback session can update these files across viewer restarts
and port changes. The selected SQLite database stays read-only.

The **Accumulated pending days** card is temporarily hidden by
`SHOW_PENDING_DAYS` in `CompDocTimelineDashboard.vue` (issue #126). Preserve its
chart code, helpers, tests and backend `pending_days` aggregation/API for future
restoration. Burndown and Document release status remain visible.

## Certification targets

An active superuser outside the Dashboard User group can open
**Administration → Projects → Proje yönetimi → Düzenle → Sertifika → TC / STC**
for an enabled Compliance project to set or clear either date. Dates are saved
separately from the certificate PDF. The dashboard exposes the current dates under
`certification_targets`. Earlier SQLite snapshots without this table show no
milestones. These project milestones are independent of document deadlines.

The administrator uses GET and PUT at
`/api/projects/<slug>/compliance-documents/certification-targets/`.
Send both `tc_date` and `stc_date` as ISO dates or null and the current
`version` (initially zero). A change appends a revision with its editor and
timestamp. HTTP 409 indicates a stale version. Reload and reapply the edit.

## Metric definitions

- The status chart derives **Delayed** from an unissued document whose current target
  is before today and whose release date is missing or in the future. This leaves stored
  workflow status and the existing `status_counts` contract unchanged.
- Burndown lines count remaining documents against current target dates and actual
  release dates. Future delivery dates do not count as actual deliveries.
  Documents with no delivery evidence remain outstanding, including unknown status.
- The current target uses the revised target when present, otherwise the original
  target. Both stored target dates and the delivery date are independent fields;
  workflow transition dates are separate audit events.
- **Planned** measures the share with a current target on or before today.
  **Actual** counts deliveries through today. **Authority approved** uses current status.
- Pending days accumulate workflow intervals: updates belong to UBM, airworthiness
  review and re-submission to AW, and authority review to Authority. An unissued
  document's current overdue target contributes to UBM. Future time is excluded;
  backwards event intervals are reported and skipped without rewriting history.

## Risk policy v2 (issue #127)

The effective target is the revised target when present, otherwise the original.
A release date on or before today in Europe/Istanbul suppresses overdue and
approaching-target points. Future dates remain open and trigger a quality finding.

| Signal | Points |
| --- | --- |
| Unreleased, at least three calendar months overdue | 100 |
| Unreleased, overdue by less than three calendar months | 80 |
| Unreleased, target today or before today plus one calendar month | 30 |
| Each missing effective target, raw status, cover page number, panel or ATA | 20 |
| Authority Review, release at least one / two calendar months ago | 20 / 30 |
| Aw Review, release at least 15 days / one calendar month ago | 20 / 30 |

The approaching window includes today and excludes the exact one-month boundary.
Calendar-month thresholds add months to the starting date and clip at month end
(for example, 31.01.2027 plus one month is 28.02.2027). Review aging uses the
release date, never the workflow event date. It adds only the highest applicable
age tier; absent or future release dates add no review-age points. Blank and
`unknown` stored statuses count as missing, even if a chart displays a calculated
status. Custom nonblank statuses are present and have no implicit review semantics.

Independent signals add together and the final score is capped at 100; all reasons
remain visible even when their sum exceeds the cap. Workflow stage age remains
informational and a deterministic sorting tie-breaker. Long waits, re-submission
cycles and missing technical document numbers no longer add points.

| Level | Score | Color |
| --- | --- | --- |
| Very high (`very_high`) | 90–100 | Maroon |
| High (`high`) | 70–89 | Red |
| Medium (`medium`) | 30–69 | Orange |
| Low (`low`) | 0–29 | Blue |

All active documents enter level counts, including zero-score documents in Low.
`at_risk_count` and the bounded priority list include only positive scores. Each
scope retains its top 25, ordered by score descending, workflow stage age
descending, then name and document ID. Signal severity remains independently
`high`, `medium` or `low`. Policy metadata exposes version 2, `very_high_score=90`,
`high_score=70`, `medium_score=30`, `max_score=100` and `priority_limit=25`.
The removed `none`, `long_wait_days` and `authority_aging_days` fields are not
part of v2. Deploy the backend and frontend together. The initial schema includes
method details and publication stages for quality checks. Opening a priority uses its document ID. Private document bodies,
paths, recipients and actor details are not included.

The **Risky documents** card loads 25 rows at a time from the project-scoped
`dashboard/risks/` endpoint. Windows Viewer uses the same scoring and paging
against its selected read-only SQLite source. The level and current panel or
ATA scope filter the full set of positive scores before ranking and pagination.
Changing the filter or scope starts at page 1. The risk totals still describe
all active documents, and the dashboard summary continues to carry the bounded
priority preview used by report generation.

Workflow events are prefetched in batches of 500 documents, preventing queries per
document. Timeline size grows with distinct milestone dates and panel counts.

Regression coverage lives in `tests.compliance.test_dashboard`, `tests.compliance.test_risk`,
`compdocDashboard.test.ts` and `ComplianceDashboard.ui.test.ts`.

## Downloading a public dashboard snapshot

Under **Administration → Projects → Dashboard**, select a project and download
`certification-dashboard.json`. A single eligible project is selected automatically.
The export requires read access to the selected Certification project. Supply
exactly one `project` query parameter. The projects array contains only this
project, calculated using the Istanbul calendar date. Publishing the new file
replaces the previous public snapshot.

Schema version 1 contains the Panel and ATA breakdowns and the values used by
Delivery status, CAT, unissued MoC, Burndown and Document release status. Project,
panel, ATA, custom status, CAT and MoC identifiers use aliases scoped to the
snapshot. Aliases can change between exports. The file contains no individual
document rows, risk data, or source identifiers. Daily chart dates and aggregate
counts are preserved.

To update the [separate GitHub Pages dashboard][pages-repository], follow its
README to validate the approved file and commit it as
`mobil/public/data/certification-dashboard.json`. The site loads that file on open.
The published JSON and earlier versions in the repository history are public.

[pages-repository]: https://github.com/yacanka/certification-dashboard

## Downloading a private dashboard for Confluence

In **Administration → Projects → Dashboard**, choose **html indir** (**Download HTML**).
Upload `certification-dashboard.html` to the restricted Confluence HTML macro. The
macro must preserve the sandboxed iframe, its srcdoc and permission to run scripts.
The file also opens directly in a browser offline. It needs no AW Center session.

Each download includes every enabled Certification project the caller can read,
with real project names, artwork, milestones, panel/ATA, CAT and MoC charts.
The HTML embeds each selected project image once, even when several projects
share it. Group cards use the first selected image in display order. Open the
group to see each project's own cover. The project dropdown applies only to the
anonymous JSON for the mobile site.
Document records, certificate PDFs, risk priorities and document links are excluded.
**Anyone who receives the HTML can read all embedded data.** Never publish it on
GitHub Pages. Download and replace the file after data or access changes.

AW Center builds the standalone template from its shared Vue components during
`npm --prefix frontend run build`. Deploy the entire frontend dist directory.
The authenticated `GET /api/compliance/dashboard/html-export/` fills that template
in memory at download time using a single Istanbul report date. The internal
`web-export/` JSON endpoint remains available for existing integrations. Updating
data requires no separate build, export repository or local JSON file.

## Downloadable Windows viewer

Under **Administration → Projects → Dashboard**, select **Download executable**, enter the full
Windows path of an AW Center SQLite file, and select **EXE indir**. The server
checks the user's Compliance project access and embeds the path and available
TC certificate PDFs from the user's accessible projects in that download.
Anyone who receives the EXE can read the embedded path and PDFs. The SQLite
database is accessed separately.

Open the downloaded EXE on Windows x64. It opens the dashboard in the default
browser and keeps a small source-selection window open. If the embedded path is
unavailable, enter the new path or use **Gözat**. A successful replacement is
remembered for that source and Windows user. Closing the native window stops the
viewer and removes its temporary database copy.

A local database is opened read-only. For shared drives and UNC paths such as
`\\fileserver\reports\certification.sqlite3`, publish a **completed, standalone
SQLite backup** by atomically replacing the shared file after backup finishes.
**Yenile** in the viewer's document list copies and validates the published backup
before switching snapshots. You can also reopen the source from the native window.
The timestamp records the successful read. Date-dependent metrics use the current
Istanbul date. The local dashboard shows all enabled Certification projects
accessible in the selected file. Windows file and share permissions control
access to the full database, including content outside the viewer.

At startup the viewer opens the last successfully used path for this download
or the embedded path on first use. It connects to network paths using the
current Windows account without asking for confirmation. This also applies when
you choose another path. Only run executables from a trusted publisher. If the
file cannot be read, enter a different path or select a backup with **Gözat**.
Download a new EXE to update an older viewer.

The selected SQLite copy must include project groups, display settings and module
assignments. Use a new backup if the viewer rejects an older catalog schema.
The reader lists enabled projects with Certification. Presentation generation
requires Office in the same SQLite snapshot. Refresh to see new labels and
ordering. Replace the snapshot to reflect changes made on the server.
The offline viewer does not query live user roles. Limit access to the SQLite
copy accordingly.

Only TC certificates accessible to the downloader are embedded (20 MiB each,
64 MiB total). A certificate appears only when its project is visible in the
selected source. Without an embedded PDF the button stays hidden and the
dashboard remains available. The viewer never opens a local PDF from a path in
the database or environment. Download a new EXE to pick up certificate changes.

### Building the download template

Build from one checkout on Windows x64 with CPython 3.11, in an isolated
packaging environment. Use the repository's existing PyInstaller build pin.

```powershell
npm ci --prefix frontend
npm --prefix frontend run build:viewer
py -3.11 -m venv .cache/viewer-build-env
.cache/viewer-build-env/Scripts/python -m pip install -r packaging/manager-requirements.txt
.cache/viewer-build-env/Scripts/python scripts/build_certification_viewer.py
.cache/viewer-build-env/Scripts/python scripts/verify_certification_exe.py
```

The Certification Dashboard Windows workflow produces the same template. For a
source deployment, install the matching revision's template at
`packaging/dist/CertificationDashboard.exe` under the AW Center installation.
This is a private build artifact served by the authenticated download endpoint.
Publish only the original marked template. The current format produces
unsigned, personalized executables. Sites that require Authenticode signatures
on every executable need a signing stage **after** personalization.
