# Project management and DDF assessment policy

## Set up a project catalog

Each installation stores its catalog in its own database. Fresh installations
start with zero projects. Repeating migrations or starting a worker does not
populate it. An active superuser outside the Dashboard User group manages
the catalog under **Administration → Projects** (`/app/projects`). A project role
alone does not grant these controls.

1. Add the first project manually or import a reviewed catalog. Choose a stable
   lowercase code, display name and at least one of `jira`, `compliance` or
   `organization`. A code cannot be edited after creation. Disable a project
   to keep its records and history while withdrawing normal access.
2. Set the display order, optional group and short label. The picker uses the
   project name when the short label is blank. Use the same group key and title
   for all members. A new project receives one protected `Unknown` status.
3. Use the **Proje** tab to select modules. Set the optional DOORS module
   path and independent Numaratör formats under **Entegrasyonlar**. JIRA and
   DCC options appear when the JIRA module is selected.
4. Assign user roles separately. Enabling a module never grants access by itself.
   Verify the project with a user who has the intended domain role.
5. Open the project again to review changes. If another administrator saved a newer
   version, reload it and review the differences before saving. The catalog is read
   from the database without restarting the web process or workers.

## Move project definitions between installations

Use **Projeler** to export a catalog, or obtain the separately delivered
`output/project-catalog/aw-center-projects.v1.json` starter file. It contains
27 projects (18 enabled, 9 disabled). Use the supplied SHA-256 digest to verify
the starter file. The application never imports it on startup.

Preview the UTF-8 JSON file (up to 2 MiB, 1–1,000 rows) and review the changes
by project code. Select only the new or changed rows to apply. Confirmation is
bound to the administrator, file and preview for ten minutes. If the file or
affected records change, generate another preview. A failed confirmation rolls
back the selection. A second preview of the same starter file immediately after
a full import should report 27 unchanged rows.

A minimal synthetic import looks like this.

```json
{
  "schema_version": 1,
  "projects": [
    {
      "slug": "demo_tc",
      "name": "Example certification",
      "enabled": true,
      "capabilities": ["compliance"],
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

- Verify private mappings after import. The starter file leaves unknown values
  for the operator to supply. Previous private mapping files are not read at
  runtime. Enter approved values in **Projeler** or use the versioned import
  format. Retain the original files privately until the results are verified.
- Use a unique `jira_component` and up to 20 `aliases`. Matching normalizes
  whitespace at the edges, case and Turkish dotted I. Select a supported
  `dcc_controller`, `dcc_label`, `dcc_template_name` and `mail_template_name`
  where required. DOCX templates must be plain filenames under `CUSTOM_TEMPLATE_DIR`.
  Install actual templates separately. Regenerate outstanding previews after changes.
- Enter `numarator_formats` as an array of authorized format codes. Configure at
  least one enabled project before turning on `NUMARATOR_BASE_URL`. Production
  checks report `E028` if the service is enabled without a format mapping.
- Upload a TC certificate PDF (up to 20 MiB) to its project. The system stores
  it privately, verifies size and SHA-256 on download and embeds only authorized
  PDFs in the [Windows dashboard](compliance-dashboard.md). Download a new
  executable after a certificate update.
- Configure approved `\\server\share` roots in shared settings. An empty list
  requires confirmation for new network locations. Configure all three shared
  cover-page values together (`match_text`, `match_label`, `default_label`).
  The first workbook row determines the label for the entire ZIP using a
  case-insensitive substring match.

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
