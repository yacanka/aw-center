# Compliance document statuses

Status options belong to a project and are shared by that project's users. A document has one current status; table filters accept multiple statuses. The previous global list is no longer an assignment allowlist.

## Import and editing

Excel and DOORS imports discover status options from valid rows. Preview shows proposed new options and rows using Unknown without writing the catalog. Confirmation creates options in the same transaction as the documents. Failed rows and rolled-back imports do not leave options behind.

New documents without a status start as `unknown`. When updating an existing document, an omitted status column preserves its current status; a mapped but blank status cell explicitly changes it to Unknown. A status change appends a workflow event without rewriting history. An explicit effective date must not precede the latest workflow event. When no effective date is supplied, import keeps the event chronology valid even for legacy records whose events used a future target date.

The original target (`target_date`), revised target (`revised_target_date`) and release (`release_date`) dates are independent document fields. Their order does not constrain imports or workflow event dates. The revised target takes precedence for current due and risk calculations while the original target remains available for reference.

Status names are single-line strings of at most 128 characters. Codes retain the legacy import normalization: trim whitespace, case-fold, remove periods, replace whitespace with underscores. The normalized code is also limited to 128 characters. Equivalent codes reuse the project's existing option and label. `unknown` is the protected default; `delayed` remains a calculated display state and cannot be assigned.

## Settings and permissions

The compliance settings page separates shared status options from browser-local table preferences. Viewers can read the catalog. Managers can add options and delete unused options; editors can introduce options through imports.

Any current use prevents deletion. Historical use alone does not prevent deletion, and historical text remains intact. Unused options remain until a manager deletes them; options are never automatically garbage-collected. Development test-data reset clears non-default options alongside documents.

## API and migration

Under `/api/projects/<slug>/compliance-documents/`:

- `GET statuses/` returns `{id, value, label, usage_count, can_delete, publication_stage, stage_locked}` entries.
- `POST statuses/` accepts `{label}` and returns the created entry; equivalent existing codes return 409.
- `PATCH statuses/<uuid>/` accepts `{previous_stage, publication_stage}` for a manager editing a custom status. Stages are `pre`, `post` and `unknown`. A stale previous stage returns 409. Fixed stages reject changes.
- `DELETE statuses/<uuid>/` returns 204, or 409 for protected/in-use options.

Document responses add `status_label`; the existing `status` string is unchanged. Field metadata and dashboard vocabulary are project-specific. Session authentication, CSRF, project roles, document versions and signed import confirmation remain enforced.

A fresh installation has no projects. Creating a project manually or importing it
through [project management](private-workflow-configuration.md) adds exactly one
protected Unknown status through the project creation signal. Repeating a catalog
import preserves custom statuses and document history.
This baseline does not upgrade earlier development databases; see the
[local reset runbook](local-database-reset.md).

Publication stage controls the quality checks for expected release evidence.
A pre-publication status with a release date and a post-publication status
without a release date both generate findings. Custom statuses start unclassified.
Changing their stage leaves workflow history, delivery counts and approval rules
unchanged. Delivery requires a release date on or before today in Europe/Istanbul.

## Document field contract (issue #139)

The document API and Excel export use `document_name`, `document_no` and
`document_issue`. Cover pages use the nested `cover_page.number` and
`cover_page.issue` fields. Field metadata schema version 5 migrates saved version 4
browser layouts to the new keys and removes the `path` column.

Excel and DOORS imports accept Turkish and English headers, including earlier
workbook headings such as `Name`, `Number`, `Issue` and `Tech Doc No`. Exact
matches take priority over fuzzy matches. The required targets are `document_name`
and `cover_page_no`. Path headers and retired secondary reference headers are
excluded from automatic mapping. Preview the import again if its confirmation
token was issued before the upgrade.

The initial schema in `compliance/0001_baseline_20261225` creates the current document and
history columns and enforces project-scoped document identity. Use an empty database
for the first installation. See the [deployment runbook](deployment.md).

## Status presentation (issue #124)

Tables, workflow forms, document details and dashboard charts share one semantic
color catalog. Aw Review uses `#c2410c`; Authority Review uses `#e8cd67`. Status
tags blend that color with the inherited Naive UI card surface and adjust text
brightness to maintain at least 4.5:1 contrast in light and dark themes. Custom
status codes use the native themed tag fallback.
