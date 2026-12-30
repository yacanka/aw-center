import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const componentUrl = new URL(
  '../../src/features/integrations/jira/pages/DCCCreator.vue',
  import.meta.url
)
const dccServiceUrl = new URL(
  '../../src/features/integrations/jira/api/dccJobs.ts',
  import.meta.url
)
const jiraStoreUrl = new URL('../../src/features/integrations/jira/stores/jira.ts', import.meta.url)
const dccRecordsUrl = new URL(
  '../../src/features/integrations/jira/api/jiraRecords.ts',
  import.meta.url
)
const jiraSessionUrl = new URL(
  '../../src/features/integrations/jira/api/jiraSession.ts',
  import.meta.url
)
const storageServiceUrl = new URL('../../src/shared/services/storage.ts', import.meta.url)
const routesUrl = new URL('../../src/app/router/routes.ts', import.meta.url)
const menuUrl = new URL('../../src/app/services/mainMenu.ts', import.meta.url)
const jobCenterUrl = new URL('../../src/features/jobs/pages/JobCenter.vue', import.meta.url)
const watcherUrl = new URL(
  '../../src/features/integrations/jira/pages/Watcher.vue',
  import.meta.url
)
const subtaskPageUrl = new URL(
  '../../src/features/integrations/jira/pages/SubtaskGenerator.vue',
  import.meta.url
)
const subtaskServiceUrl = new URL(
  '../../src/features/integrations/jira/api/jiraSubtasks.ts',
  import.meta.url
)
const sessionConsumerUrls = [
  '../../src/features/integrations/jira/pages/Jira.vue',
  '../../src/features/integrations/jira/pages/Watcher.vue',
  '../../src/features/integrations/jira/pages/DCCCreator.vue',
  '../../src/features/integrations/jira/pages/SubtaskGenerator.vue',
  '../../src/features/integrations/jira/pages/ExcelSubtaskGenerator.vue'
].map((path) => new URL(path, import.meta.url))
const jiraCredentialUrl = new URL(
  '../../src/features/integrations/jira/components/JiraConnection.vue',
  import.meta.url
)

test('DCC creator previews and confirms one durable snapshot without job secrets', async () => {
  const [component, service, monitor] = await Promise.all([
    readFile(componentUrl, 'utf8'),
    readFile(dccServiceUrl, 'utf8'),
    readFile(new URL('../../src/features/jobs/composables/usePageJob.ts', import.meta.url), 'utf8')
  ])

  assert.match(service, /integrations\/jira\/jobs\/create-document\/preview\//)
  assert.match(service, /integrations\/jira\/jobs\/create-document\/\$\{jobId\}\/confirm\//)
  assert.match(component, /previewDccDocumentJob/)
  assert.match(component, /confirmDccDocumentJob/)
  assert.match(component, /DccCreationPreview/)
  assert.match(component, /usePageJob\('dcc_job'\)/)
  assert.match(
    monitor,
    /readWithRetry\(\s*\(signal\) => fetchJob\(jobId, signal\),\s*this\.read\.signal\s*\)/
  )
  assert.match(monitor, /downloadJob\(currentJob, current\)/)
  assert.match(monitor, /cancelJob\(currentJob\.id\)/)
  assert.doesNotMatch(component, /EventSource|createAuthenticatedEventSource/)
  assert.doesNotMatch(component, /\batob\s*\(/)
  assert.doesNotMatch(component, /localStorage|sessionStorage/)
  assert.doesNotMatch(component, /type="password"|JSESSIONID/)
  assert.doesNotMatch(service, /['"]\/integrations\/jira\/jobs\/create-document\/['"]/)
  assert.doesNotMatch(service, /compdoc_project|compdoc_ids|compdoc-recommendations/)
  assert.doesNotMatch(component, /DccCompdoc|compdocSelection/)
})

test('DCC confirmation UI exposes readiness, warnings, and expiry', async () => {
  const preview = await readFile(
    new URL(
      '../../src/features/integrations/jira/components/DccCreationPreview.vue',
      import.meta.url
    ),
    'utf8'
  )

  assert.match(preview, /awaiting_confirmation/)
  assert.match(preview, /template successfully rendered/)
  assert.match(preview, /panel_count/)
  assert.match(preview, /readinessScore/)
  assert.match(preview, /readinessChecks/)
  assert.match(preview, /requiresAcknowledgement/)
  assert.match(preview, /warningsAcknowledged/)
  assert.match(preview, /confirmation_expires_at/)
  assert.match(preview, /recovery_hint/)
  assert.match(preview, /Confirm, generate and download/)

  const service = await readFile(dccServiceUrl, 'utf8')
  assert.match(service, /acknowledged_warning_codes: warningCodes/)
})

test('Job Center performs one action and links pending DCC previews back to review', async () => {
  const [jobCenter, drawer, listItem] = await Promise.all([
    readFile(jobCenterUrl, 'utf8'),
    readFile(
      new URL('../../src/features/jobs/components/JobDetailDrawer.vue', import.meta.url),
      'utf8'
    ),
    readFile(new URL('../../src/features/jobs/components/JobListItem.vue', import.meta.url), 'utf8')
  ])
  const actionBlock = jobCenter.match(/async function runAction[\s\S]*?\n}/)?.[0] || ''

  assert.equal(actionBlock.match(/await action\(\)/g)?.length, 1)
  assert.match(drawer, /dcc_preview/)
  assert.match(drawer, /dcc_job: job.id/)
  assert.match(drawer, /v-if="job.status === 'awaiting_confirmation'"/)
  assert.match(listItem, /job.status === 'awaiting_confirmation'/)
})

test('JIRA credential is exchanged once and all other consumers use opaque connection state', async () => {
  const [store, jiraSession, storage, ...consumers] = await Promise.all([
    readFile(jiraStoreUrl, 'utf8'),
    readFile(jiraSessionUrl, 'utf8'),
    readFile(storageServiceUrl, 'utf8'),
    ...sessionConsumerUrls.map((url) => readFile(url, 'utf8'))
  ])

  assert.doesNotMatch(storage, /jiraSession:/)
  assert.doesNotMatch(storage, /LEGACY_CREDENTIAL_KEYS|clearLegacyCredentialStorage/)
  assert.match(store, /jiraConnection: disconnectedJiraConnection/)
  assert.doesNotMatch(store, /readString|writeString|STORAGE_KEYS/)
  assert.match(jiraSession, /apiClient\.post<JiraConnection>/)
  assert.match(jiraSession, /JSESSIONID: credential/)
  assert.match(jiraSession, /apiClient\.get<JiraConnection>/)
  assert.match(jiraSession, /apiClient\.delete/)
  assert.doesNotMatch(
    `${store}\n${jiraSession}`,
    /jSessionId|getSessionId|setSessionId|importSessionId/
  )
  assert.doesNotMatch(consumers.slice(1).join('\n'), /JSESSIONID|getSessionId|sessionId/)
})

test('JIRA is the canonical navigation and route name', async () => {
  const [routes, menu] = await Promise.all([readFile(routesUrl, 'utf8'), readFile(menuUrl, 'utf8')])

  assert.match(menu, /item\(\s*'JIRA Tools',\s*'\/jira',/)
  assert.match(menu, /'\/jira\?jira_tab=jira'/)
  assert.doesNotMatch(menu, /'Workspace',\s*'\/jira'/)
  assert.match(routes, /path: '\/jira',[\s\S]*name: 'jira'/)
  assert.doesNotMatch(routes, /path: '\/dcc'/)
  assert.match(routes, /features\/integrations\/jira\/pages\/Jira\.vue/)
})

test('DCC records and JIRA browser links are owned by canonical backend responses', async () => {
  const [watcher, records] = await Promise.all([
    readFile(watcherUrl, 'utf8'),
    readFile(dccRecordsUrl, 'utf8')
  ])
  const sources = `${watcher}\n${records}`

  assert.doesNotMatch(sources, /VITE_JIRA_SERVER|jiraServer/)
  assert.match(watcher, /row\.jira_issue_url/)
  assert.match(
    records,
    /apiClient\.get<PaginatedResponse<IJiraTrackedIssue>>\(\s*'integrations\/jira\/records\/'/
  )
  assert.match(records, /integrations\/jira\/records\/\$\{record\.id\}\/reminder-draft\//)
  assert.match(records, /apiClient\.post<ReminderDraft>/)
  assert.doesNotMatch(records, /\/reminders\/|JiraReminderDelivery|Idempotency-Key/)
  assert.doesNotMatch(records, /JSESSIONID|getSessionId|sessionId/)
  assert.doesNotMatch(
    sources,
    /integrations\/jira\/(?:add|get_issue|create_issue|send_mail|upload|ecd_assessment|add_attachment|subtask_fields|create_queue)\//
  )
})

test('JIRA session fields cannot be populated as saved login passwords', async () => {
  const source = await readFile(jiraCredentialUrl, 'utf8')

  assert.match(source, /input-props/)
  assert.match(source, /autocomplete: 'one-time-code'/)
  assert.doesNotMatch(source, /autocomplete="off"/)
})

test('subtask creation uses credential-free durable jobs and explicit marker reconciliation', async () => {
  const [container, page, service] = await Promise.all([
    readFile(
      new URL('../../src/features/integrations/jira/pages/Jira.vue', import.meta.url),
      'utf8'
    ),
    readFile(subtaskPageUrl, 'utf8'),
    readFile(subtaskServiceUrl, 'utf8')
  ])

  assert.match(container, /SubtaskGenerator/)
  const progress = await readFile(
    new URL(
      '../../src/features/integrations/jira/composables/useSubtaskProgress.ts',
      import.meta.url
    ),
    'utf8'
  )
  assert.match(page, /useSubtaskProgress\('subtask_job'\)/)
  assert.match(page, /<subtask-list/)
  assert.match(page, /<n-progress/)
  assert.match(progress, /usePageJob\(queryKey\)/)
  assert.match(progress, /resumeSubtaskJob\(previous.id, key\)/)
  assert.match(progress, /Resume previous batch/)
  assert.doesNotMatch(page, /PageJobStatus/)
  assert.match(service, /integrations\/jira\/subtasks\/jobs\//)
  assert.match(service, /Idempotency-Key/)
  assert.match(service, /resumeSubtaskJob/)
  assert.match(service, /'Idempotency-Key': idempotencyKey/)
  assert.doesNotMatch(service, /crypto\.randomUUID/)
  assert.doesNotMatch(`${page}\n${service}`, /JSESSIONID|getSessionId|sessionId/)
  assert.doesNotMatch(page, /EventSource|localStorage|sessionStorage/)
})

test('ECR uses the reviewed durable workflow and keeps retired direct actions closed', async () => {
  const [container, ecrTask, ecrWorkflow, ecrService] = await Promise.all([
    readFile(
      new URL('../../src/features/integrations/jira/pages/Jira.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/integrations/jira/components/EcrTask.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL(
        '../../src/features/integrations/jira/composables/useEcrWorkflow.ts',
        import.meta.url
      ),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/integrations/jira/api/ecrWorkflows.ts', import.meta.url),
      'utf8'
    )
  ])

  assert.match(container, /SubtaskGenerator/)
  assert.match(container, /<n-radio-button value="subtask">List<\/n-radio-button>/)
  assert.match(container, /<n-radio-button value="excelSubtask">Excel<\/n-radio-button>/)
  assert.match(ecrTask, /api\/ecrWorkflows/)
  assert.match(ecrTask, /useEcrWorkflow\(\)/)
  assert.match(ecrWorkflow, /api\/ecrWorkflows/)
  assert.doesNotMatch(ecrWorkflow, /apiClient|JSESSIONID/)
  assert.match(ecrTask, /allowed_actions/)
  assert.match(ecrTask, /reconciliation_required/)
  assert.doesNotMatch(ecrTask, /apiClient|JSESSIONID/)
  assert.match(ecrService, /workflows\/ecr\//)
  assert.match(ecrService, /Idempotency-Key/)
  assert.doesNotMatch(
    [ecrTask, ecrWorkflow, ecrService].join('\n'),
    /JSESSIONID|integrations\/jira\/(?:create_issue|send_mail|add_attachment|subtask_fields|create_queue)\//
  )
})
