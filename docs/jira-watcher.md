# JIRA Watcher

Restored from the historical implementation at `6daa1c6`. Backend workflows
were removed in `60c0974`; the minimal frontend register was introduced in
`cbaec72`. The implementation uses the current session, project role and mail
outbox contracts instead of restoring retired routes.

- **Add JIRA issue:** enter a key or a browse URL on the configured JIRA host.
  The server resolves the title and exactly one enabled JIRA project, checks access,
  rejects subtasks, and prevents duplicate watches for the same owner.
- **Check status / Sync:** fetch live task and subtask states. **Sync this page**
  groups up to 25 tracked records per request and updates stored titles and
  components from JIRA. Single-record checks still use the individual status route.
  A missing or changed record has its own error. **Sync this page**
  appears only when all rows belong to one project. On a mixed page, check
  individual rows.
  Parent issue status and subtask completion have separate columns. Failed checks show an error
  instead of retaining a stale completion badge. Open Details for
  subtask links and selected JIRA details; an unchecked issue is loaded automatically. Jira's done category determines completion;
  workflows without categories fall back to Closed/Done/Resolved.
- **Filter / Remove:** column filters update while typing before server pagination;
  Clear restores the unfiltered list. Double-click a desktop row to open details.
  Titles are read-only and refreshed from JIRA; active/passive tracking is retired.
  Remove the local watch with optimistic version checks. Removing a watch
  does not delete the JIRA issue.
- **Remind** opens the reminder form. Enter the CCB number and the deadline for closing all open subtasks.
  **Kopyala ve Outlook’u aç** replaces the clipboard with the formatted reminder and a plain text version.
  The default mail application receives the subject and one visible To list with each valid open-subtask
  assignee address once. Paste above your Outlook signature with Ctrl+V. Choose Keep Source Formatting
  if necessary. Check the sending account and recipients before sending.
  Use HTTPS or localhost. If copying fails or the mail link exceeds 2,000 characters, the form
  shows an error without opening a partial draft. You can retry immediately. The browser cannot
  confirm that Outlook opened. Watcher does not enqueue or send new reminders.
- **Display settings:** Settings → JIRA Watcher loads available field names from
  an authorized tracked issue. It discovers unknown components in batches grouped
  by project and reuses the results while the dialog is open.
  Field IDs are saved per user/project in the existing
  preferences store. Empty selections hide the detail fields.
  Missing fields are omitted. Unknown object data is never rendered.
  Outstanding only is saved for the current user and survives reloads.
- **Assessment:** choose one project and select or drag an ECR PDF. The bounded canonical
  ECR parser supplies document data to the configured AI service for the nine
  historical panels. Results are plain-text draft advice for specialist review.
  The browser allows up to 390 seconds for parsing, connecting and assessment.
- **Create from ECR:** opens the current reviewed ECR publication workflow.
  Confirmed publication automatically creates a Watcher record atomically.

JIRA credentials remain in the existing server-side integration session. AI
uses `AI_API_URL`, `AI_API_ALLOWED_HOSTS`,
`AI_API_MODEL_ID` and the requester's personal AI Chat connection; mail uses
the existing notification worker and SMTP configuration. Browser-provided filesystem paths and legacy raw credential
endpoints remain retired by the current architecture.

The batch endpoint `POST /api/integrations/jira/records/status/` accepts
`record_ids` for one project. The server checks record access before and after
the remote read, builds JQL from stored keys, and returns one status or error
per ID in request order. The browser cannot submit JQL, user lookups, attachment
URLs or vendor mutations. DCC uses the same ordered search for up to 200 panels
in groups of 50 and stops preview creation if any panel is missing.

### Connector reads and writes

Watcher groups page refreshes and missing component discovery by project, up to
25 tracked records per request. Single-record refresh keeps the existing read
path. The [Data Center search API](https://developer.atlassian.com/server/jira/platform/rest/v10006/api-group-search/)
may return fewer rows per page than requested. The connector follows the
reported total, reconstructs the requested key order and rejects duplicate
results. The four-search example for 200 DCC panels assumes pages of 50.

| Python methods | Current use or proposed application |
| --- | --- |
| `search_issues`, `get_issues_bulk` | DCC panel snapshots, Watcher refresh and component discovery use ordered bulk reads. |
| `get_transitions`, `transition_issue` | A future action on a tracked task can offer only the workflow transitions returned for the current user. |
| `get_comments`, `get_changelog`, `add_comment` | A detail view could load discussion and changes on demand and offer a reviewed reply. |
| `search_users`, `assign_issue`, `update_issue` | A future edit form can select an exact assignee and submit explicitly reviewed fields. |
| `create_issue_link`, `download_attachment` | ECR and DCC tasks can be related by explicit key. A caller can fetch one attachment by ID, with a 16 MiB content limit. |

New write operations are internal connector methods. A future UI action needs
its own project authorization, confirmation and recovery flow. A lost write
response must be reconciled before retrying. See the [Data Center REST reference](https://docs.atlassian.com/software/jira/docs/api/REST/9.12.0/).

Tests use controlled Jira/AI responses and a local SMTP test server, not live
external services. Verify production credentials and connectivity in the normal
release environment. Development, CI and production use CPython 3.11.x;
run the same checks in that environment before deployment.

Restoration validation (2026-10-05): 339 backend tests passed; frontend `test:ci`
passed (232 source unit tests, 28 import tests and the script suites); all four
Watcher Chromium scenarios passed. Typecheck, format check, production build,
Django system check, static collection and artifact verification passed.
Changed backend modules also passed CPython 3.11 syntax compilation.

UI refinement: desktop rows and compact-screen cards share the same actions.
Details opens a drawer with refresh, document metadata and an outstanding-only
subtask filter. Reminder is a direct action; status checks and removal
are grouped in the accessible More actions menu. Filter reset, empty-result
guidance and retry actions are available without leaving the page. Assessment
results can be copied and are cleared when the selected input changes.

UI verification: seven Chromium scenarios passed, covering light/dark themes at
375px and 1440px, landscape with reduced motion, keyboard interaction, retry,
viewer permissions and in-flight dialog protection. Frontend tests, typecheck,
format check and production build passed.

Issue refinements (2026-10-12): supported ECR table layouts validate their row
structure before parsing; both ECR upload screens support drag/drop and selection.
JIRA menu uses a vector icon. Quick command resides in a normal-flow toolbar
above content, preserving its keyboard shortcut. The retired `active` database
column remains only for schema/history compatibility and is not exposed or used
for filtering, syncing or reminders. No data migration is required.

Issue validation (2026-10-12): 200 backend tests across DCC, automations, users
and the JIRA status adapter passed. Frontend `test:ci` passed (314 source tests,
28 import tests and all script suites), alongside 23 Chromium Watcher/settings/
command-navigation scenarios. Typecheck, formatting, production build, Django
system checks, migration drift check, static collection and artifact verification
passed. Python 3.11 syntax compatibility was checked; runtime tests used the
existing Python 3.14 virtualenv. The reported PDF and live external services were
unavailable; parser regressions use generated PDFs for both supported layouts.

## Preference ve kullanıcı içeriği sınırı

Watcher görünüm tercihleri JIRA preference servisi ile yönetilir. Kayıtlı JIRA listeleri ayrı JiraUserContent modelinde ve `/api/integrations/jira/subtasks/saved-lists/` GET/PUT yüzeyinde saklanır. PUT `{lists, version}` gerektirir; stale version 409 verir. Görünüm reseti kayıtlı listeleri ve analiz sorularını silmez.

## Private DCC signatories and CA configuration

Mandatory Gokbey reviewers are loaded from an external private JSON file rather
than source code. See [private DCC policy setup](dcc-private-policy.md) for the
schema, permissions, deployment transition and DocProof CA behavior. JIRA
snapshots and the existing dynamic reminder recipient rules remain unchanged.

Superusers manage JIRA components, aliases, document labels and template names
in [project management](private-workflow-configuration.md). The server checks the
project's enabled modules and the user's role on each request.
