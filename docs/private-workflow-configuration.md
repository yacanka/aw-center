# Project management and DDF assessment policy

## Set up a project catalog

Each installation stores its catalog in its own database. Fresh installations
start with zero projects. Repeating migrations or starting a worker does not
populate it. An active superuser outside the Dashboard User group manages
the catalog under **Administration → Projects** (`/app/projects`). A project role
alone does not grant these controls.

1. Add the first project manually or import a reviewed catalog. Choose a stable
   lowercase code and display name. A code cannot be edited after creation. Disable a project
   to keep its records and history while withdrawing normal access.
2. Set the display order, optional group and short label. The picker uses the
   project name when the short label is blank. Use the same group key and title
   for all members. A new project receives one protected `Unknown` status.
3. Open **Proje özellikleri**. New forms select **Sertifikasyon** and **Office**.
   Clear both to save a project with no features. The enabled switch remains
   independent. Configure DOORS paths and JIRA mappings under their selections.
   Select **Numaratör** to show the format codes. Clearing it preserves the codes
   and stops using them. After saving **Sertifikasyon**, reopen the project to
   manage its TC certificate, choose a cover template and edit TC/STC targets
   for an active project. Existing projects open with all sections collapsed.
4. Assign roles separately. Certification enables documents and organization.
   The `compliance` and `organization` roles stay separate. Linked responsible
   contacts automatically receive document read access in that project.
   Enabling a feature never assigns a role.
5. Open the project again to review changes. If another administrator saved a newer
   version, reload it and review the differences before saving. The catalog is read
   from the database without restarting the web process or workers.

## Move project definitions between installations

Export `aw-center-projects.v2.json` from **Projeler**. The seven feature keys are
`certification`, `office`, `doors`, `jira`, `docproof`, `teamcenter` and `numarator`.
The database upgrade enables `numarator` for projects with certification and
existing format codes. When importing an older v2 file, include `numarator` in
`capabilities` for each project that should use its format codes.
An explicit empty `capabilities` array is allowed. Issue check sources are
derived from the features. Do not submit a separate `issue_check_providers` field.

Use a fresh database for this release. The migration stops on legacy document
or organization feature assignments or stored issue provider settings. Keep
the old database and private files intact. There is no import of v1 catalogs
or automatic conversion of assignments.

Preview the UTF-8 JSON file (up to 2 MiB, 1–1,000 rows) and review the changes
by project code. Select only the new or changed rows to apply. Confirmation is
bound to the administrator, file and preview for ten minutes. If the file or
affected records change, generate another preview. A failed confirmation rolls
back the selection. A second preview of the same file immediately after a
full import should report unchanged rows.

A minimal synthetic import looks like this.

```json
{
  "schema_version": 2,
  "projects": [
    {
      "slug": "demo_tc",
      "name": "Example certification",
      "enabled": true,
      "capabilities": ["certification", "office"],
      "order": 3,
      "label": "TC",
      "group": {"key": "demo", "label": "Example"}
    }
  ]
}
```

For existing projects, omitted fields keep their current values. Explicit empty
values can clear optional settings. Exported files may contain internal mapping
names. Restrict access and keep them out of source control. They exclude users,
roles, passwords, secrets, certificate PDFs, template files and shared settings.
Back up the database and private files together.

## Configure integrations and shared settings

- Verify private mappings after import. Previous private mapping files are not read at
  runtime. Enter approved values in **Projeler** or use the versioned import
  format. Retain the original files privately until the results are verified.
- Use a unique `jira_component`. The editor preserves existing aliases. The
  versioned import supports up to 20 `aliases`. Matching normalizes
  whitespace at the edges, case and Turkish dotted I. Select a supported
  `dcc_controller`, `dcc_label`, `dcc_template_name` and `mail_template_name`
  where required. DCC templates must be plain filenames under `CUSTOM_TEMPLATE_DIR`.
  Install actual templates separately. Regenerate outstanding previews after changes.
  Watcher reminders use a built-in layout and ignore the saved `mail_template_name`.
- Enable `numarator` and enter `numarator_formats` as an array of authorized format codes. Configure at
  least one enabled project before turning on `NUMARATOR_BASE_URL`. Production
  checks report `E028` if the service is enabled without a format mapping.
- Upload a TC certificate PDF (up to 20 MiB) to its project. The system stores
  it privately, verifies size and SHA-256 on download and embeds only authorized
  PDFs in the [Windows dashboard](compliance-dashboard.md). Download a new
  executable after a certificate update.
- Under **Sertifikasyon → Kapak sayfası şablonu**, drop or select a passive DOCX
  (up to 20 MiB). The upload immediately replaces the project's previous template.
  The private file stays on this installation and is excluded from catalog transfers.
  With Office enabled, right-click a saved document in Compliance Docs and choose
  **Create cover page**. The existing cover fields, such as `{{ cover_page_number }}`,
  are filled as plain text. Unknown placeholders remain visible. If the project
  has no template, the shared or built-in cover is used. An unreadable project
  template blocks generation until replaced. Excel batches use the shared settings.
- As a superuser, open **Document Tools → Cover Page → Kapak ayarları**.
  Set the search text, matching label and default label together. If the
  first data row's `Cover Page Number` contains the search text, ignoring case,
  the matching label applies to the entire ZIP. Otherwise the default label
  applies. Compliance Docs checks the selected document's cover number for
  individual covers. The label rule applies to all users.

## DDF policy file

Set `DDF_ASSESSMENT_POLICY_FILE` to the absolute path of the approved UTF-8 JSON
file outside the checkout and private artifact storage. The reader validates
resolved paths, schema version 1, the 64 KiB limit and duplicate keys. On POSIX
use the runtime owner, mode 0600 on the file and 0700 on its directory. On Windows
restrict and verify NTFS permissions on the file and parent directory.

## DDF policy schema

```json
{
  "schema_version": 1,
  "prompt_prefix": "Synthetic classification instructions.\nComments:\n        "
}
```

Provision the **original approved prefix**, including all whitespace, line breaks,
Unicode and the trailing indentation. The existing numbered comment list is
appended using its previous string representation. This is plain data, not an
executable template: no format expression, Jinja, arbitrary import or evaluation
is performed on file contents. The four existing classification labels, response
format, order and `comment_types` persistence remain unchanged.

DDF comment text is approved for the existing internal AI service and continues
to use `AI_API_*`. No additional record metadata or document file is sent by this
change. Missing/invalid policy returns sanitized `DDF_POLICY_UNAVAILABLE` before
an AI call or classification write. Existing DDF records remain intact.
AI is nondeterministic; an unchanged prompt and request contract do not guarantee
identical live classifications. Live provider and retention controls must be
verified on the actual integration host.

## Deployment and updates

Deploy the approved DDF policy to the backend. Replace it atomically and
restart the backend if its configured path changes. For the future Compose
profile, place `ddf-assessment-policy.json` in `DOCUMENT_TEMPLATE_DIRECTORY`
mounted read-only at `/app/document-templates`. Give runtime UID 10001 read
access with mode 0600. Job, notification and cleanup workers do not need this
DDF path. Keep the policy outside the writable artifact volume and image build
context.

After installation, run the existing checks, then use synthetic input to verify:
JIRA resolution and project role rejection, DCC preview/template selection,
reminder subject and recipients, custom/fallback DOCX cover-page text, and DDF
classification/persistence. No live institutional endpoint is needed for the
automated test suite: its test runner provisions synthetic private files, including
for spawned workers, and restores the previous settings afterwards.

### DDF assessment integrity

Assessment requires `ddf.change_ddf` and ownership of the existing record.
The request's comments must match the saved comments; a stale request returns
`409 DDF_ASSESSMENT_CONFLICT` before any AI transmission. Reload before retrying.
The AI response must contain exactly one of the four supported classifications
per comment. An invalid response returns `ASSESSMENT_RESPONSE_INVALID` without
changing the saved result. A conditional database write also rejects a result if
comments or classifications changed, or the record was deleted, during the AI
request. No database lock is held during the network call. Existing records are
not migrated or rewritten by deployment.
