import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'vitest'
import { apiClient as axios } from '../../src/shared/api/http.ts'

const { confirmCompdocImport, previewCompdocImport } =
  await import('../../src/features/compliance/api/compdocImports.ts')
const { shouldLoadCompdocHistory } =
  await import('../../src/features/compliance/api/compdocHistory.ts')
const { buildCompdocCreatePayload, buildCompdocUpdatePayload } =
  await import('../../src/features/compliance/api/compdocPayload.ts')
const { normalizeCompdoc, normalizeCompdocFields } =
  await import('../../src/features/compliance/api/compdocContract.ts')
const { fetchCompdocDashboard } =
  await import('../../src/features/compliance/api/compdocDashboard.ts')
const { dashboardSummary } = await import('../fixtures/compdocDashboard.fixtures.ts')
const { fetchCompdocActivity } =
  await import('../../src/features/compliance/api/compdocLifecycle.ts')
const { fetchCompdocOptions } = await import('../../src/features/compliance/api/compdocOptions.ts')
const { getCompdocReference, humanizeCompdocStatus, joinCompdocValues } =
  await import('../../src/features/compliance/api/compdocWorkspace.ts')
const { fetchFollowing, setFollowing } =
  await import('../../src/features/compliance/api/compdocFollows.ts')
const [tableSource, workspaceSource, workspaceController, overridesSource, issueColumnsSource] =
  await Promise.all([
    readFile(
      new URL('../../src/features/compliance/pages/CompDocTable.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/components/CompDocWorkspace.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/composables/workspace.ts', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/composables/columnOverrides.ts', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/composables/issueColumns.ts', import.meta.url),
      'utf8'
    )
  ])
const identityFieldsSource = await readFile(
  new URL('../../src/features/compliance/components/CompDocIdentityFields.vue', import.meta.url),
  'utf8'
)
const workflowFieldsSource = await readFile(
  new URL('../../src/features/compliance/components/CompDocWorkflowFields.vue', import.meta.url),
  'utf8'
)
const overviewSource = await readFile(
  new URL('../../src/features/compliance/components/CompDocOverview.vue', import.meta.url),
  'utf8'
)
const popupSource = await readFile(
  new URL('../../src/features/compliance/components/CompDocPopup.vue', import.meta.url),
  'utf8'
)
const trackingPanelSource = await readFile(
  new URL('../../src/features/compliance/components/CompDocTrackingPanel.vue', import.meta.url),
  'utf8'
)
const documentPanelSource = await readFile(
  new URL('../../src/features/compliance/composables/useDocumentPanel.ts', import.meta.url),
  'utf8'
)
const optionalReasonSources = await Promise.all(
  [
    '../../src/features/compliance/composables/editor.ts',
    '../../src/features/compliance/composables/workspace.ts',
    '../../src/features/compliance/components/CompDocActivity.vue',
    '../../src/features/compliance/components/CompDocTransitionPanel.vue',
    '../../src/features/compliance/components/CompDocNotesFields.vue'
  ].map((path) => readFile(new URL(path, import.meta.url), 'utf8'))
)
const activitySource = optionalReasonSources[2]
const transitionSource = optionalReasonSources[3]

test('builds safe operator-facing compliance document labels', () => {
  assert.equal(humanizeCompdocStatus('authority_approved'), 'Authority approved')
  assert.equal(humanizeCompdocStatus('to_be_re-submitted'), 'To be re submitted')
  assert.equal(getCompdocReference({ document_no: 'TD-42', cover_page_no: 'CP-7' }), 'TD-42')
  assert.equal(getCompdocReference({ document_no: '', cover_page_no: 'CP-7' }), 'CP-7')
  assert.equal(joinCompdocValues(['Panel A', '', 'Panel B']), 'Panel A, Panel B')
  assert.equal(joinCompdocValues(['CP-1', null, undefined]), 'CP-1')
  assert.equal(joinCompdocValues([]), 'Not assigned')
})

test('opens workspaces from the name, keyboard, double-click and row menu', () => {
  assert.match(tableSource, /:row-props="rowProps"/)
  assert.match(workspaceController, /onDblclick: \(\) => openWorkspace\(document\)/)
  assert.doesNotMatch(workspaceController, /onClick: \(\) => openWorkspace\(document\)/)
  assert.match(tableSource, /Select a document name/)
  assert.match(tableSource, /key: 'actions'.*render: renderRowMenu/)
  assert.match(tableSource, /key === 'open'\) workspace\.openWorkspace\(row\)/)
  assert.match(overridesSource, /RouterLink/)
  assert.match(workspaceController, /event\.key === 'Enter'/)
  assert.match(tableSource, /<CompDocWorkspace/)
  assert.match(workspaceSource, /Quick actions/)
  assert.match(overviewSource, /v-if="canEdit"/)
  assert.match(workspaceSource, /v-if="canDelete"/)
  assert.doesNotMatch(overviewSource, /Tracking & alerts/)
  assert.doesNotMatch(tableSource, /CompDocTrackingDrawer|trackingVisible|openTracking/)
  assert.doesNotMatch(overridesSource, /key: 'actions'/)
  assert.match(issueColumnsSource, /event\.stopPropagation\(\)/)
})

test('keeps the CompDoc filter header mounted for empty results', () => {
  assert.match(tableSource, /max-height="max\(320px, calc\(100dvh - 425px\)\)"/)
  assert.match(tableSource, /:filter-icon-popover-props="table\.filterIconPopover"/)
})

test('separates the transition form from the always-visible Activity module', () => {
  assert.match(activitySource, /<n-timeline/)
  assert.doesNotMatch(activitySource, /n-collapse|Record transition|transitionCompdoc/)
  assert.match(workspaceSource, /Record transition/)
  assert.match(transitionSource, /transitionCompdoc/)
  assert.match(transitionSource, /Save transition/)
})

test('groups the wider document workspace into task-focused tabs', () => {
  assert.match(workspaceSource, /width="min\(720px, 96vw\)"/)
  assert.match(workspaceSource, /name="overview" tab="Overview"/)
  assert.match(workspaceSource, /name="tracking"\s+tab="Tracking & Alerts"/)
  assert.doesNotMatch(workspaceSource, /name="ownership"|name="reviews"/)
  assert.match(workspaceSource, /v-if="canFollow"/)
  assert.match(workspaceSource, /name="transition"/)
  assert.match(workspaceSource, /tab="Transition"/)
  assert.match(workspaceSource, /name="activity" tab="Activity"/)
  assert.match(workspaceSource, /display-directive="show:lazy"/)
  assert.match(workspaceSource, /:show="show && activeTab === 'transition'"/)
  assert.match(workspaceSource, /:show="show && activeTab === 'tracking'"/)
  assert.match(workspaceSource, /:show="show && activeTab === 'activity'"/)
  assert.match(workspaceSource, /v-if="canEdit"[\s\S]*name="transition"/)
  assert.match(workspaceSource, /CompDocTrackingPanel/)
  assert.match(workspaceSource, /Tracking & alerts/)
  assert.doesNotMatch(trackingPanelSource, /<n-drawer/)
  assert.match(trackingPanelSource, /useDocumentPanel\(props,/)
  assert.match(documentPanelSource, /\{ immediate: true \}/)
})

test('full details closes from its mask while retaining editor close guards', () => {
  assert.match(popupSource, /:mask-closable="true"/)
  assert.match(popupSource, /@update:show="handleVisibilityChange"/)
})

test('consolidates tab and section guidance into one contextual help control', async () => {
  const contextHelp = await readFile(
    new URL('../../src/features/compliance/components/CompDocContextHelp.vue', import.meta.url),
    'utf8'
  )

  assert.equal(workspaceSource.match(/<CompDocContextHelp/g)?.length, 4)
  assert.equal(workspaceSource.match(/class="workspace-pane-heading"/g)?.length, 4)
  assert.match(workspaceSource, /<n-text strong>Tracking & alerts<\/n-text>/)
  assert.match(workspaceSource, /tab="overview"/)
  assert.match(workspaceSource, /tab="tracking"/)
  assert.match(workspaceSource, /:active="show && activeTab === 'tracking'"/)
  assert.doesNotMatch(workspaceSource, /CompDocTabLabel|CompDocHelpButton/)
  assert.match(contextHelp, /QuestionCircle20Regular/)
  assert.match(contextHelp, /:show="show"/)
  assert.match(contextHelp, /@update:show="show = \$event"/)
  assert.match(contextHelp, /aria-label="Help for current workspace tab"/)
  assert.match(contextHelp, /HELP_BY_TAB\[props\.tab\]/)
  assert.match(contextHelp, /if \(!active\) show\.value = false/)
  assert.match(contextHelp, /\{ flush: 'sync' \}/)
  assert.match(contextHelp, /overview:[\s\S]*tracking:[\s\S]*transition:[\s\S]*activity:/)
  assert.match(contextHelp, /Document identity/)
  assert.match(contextHelp, /Revision checks/)
  assert.match(contextHelp, /Late delivery/)
  assert.match(contextHelp, /Timeline/)
})

test('CompDoc Panel and ATA controls remain separate from organization administration', () => {
  assert.match(identityFieldsSource, /:options="panelOptions"/)
  assert.match(identityFieldsSource, /:options="ataOptions\(assignment\)"/)
  assert.match(identityFieldsSource, /@update:value="selectPanels"/)
  assert.match(identityFieldsSource, /@update:value="selectChapters\(assignment, \$event\)"/)
  assert.doesNotMatch(identityFieldsSource, /useOrganizationController/)
})

test('regular document updates send only canonical editable fields and version', () => {
  const payload = buildCompdocUpdatePayload({
    id: 'document-id',
    version: 3,
    document_name: 'Document',
    document_no: 'TD-7',
    document_issue: 'B',
    panel: 4,
    cover_page_no: 'CP-7',
    cover_page_issue: 'A',
    path: 'controlled/reference',
    signature_panel: [],
    requirements: [],
    target_date: '2026-09-20',
    revised_target_date: '2026-09-25',
    release_date: '2026-09-10',
    status_flow: [{ status: 'authority_review', date: '29.07.2026' }]
  })

  assert.equal(payload.version, 3)
  assert.equal(payload.document_name, 'Document')
  assert.equal(payload.document_no, 'TD-7')
  assert.equal(payload.document_issue, 'B')
  assert.deepEqual(payload.cover_page, { number: 'CP-7', issue: 'A' })
  assert.equal('path' in payload, false)
  assert.equal(payload.revised_target_date, '2026-09-25')
  assert.equal(payload.release_date, '2026-09-10')
  assert.equal('id' in payload, false)
  assert.equal('status_flow' in payload, false)
  const createPayload = buildCompdocCreatePayload({
    ...payload,
    cover_page_no: 'CP-7',
    cover_page_issue: 'A',
    status_flow: []
  })
  assert.equal('version' in createPayload, false)
  assert.match(workflowFieldsSource, /Target Date/)
  assert.match(workflowFieldsSource, /Revised Target Date/)
  assert.match(workflowFieldsSource, /Activity tab/)
  assert.match(workflowFieldsSource, /Current status/)
  assert.match(workflowFieldsSource, /audit-controlled/)
})

test('normalizes canonical nested document and bounded field contracts', () => {
  const document = normalizeCompdoc({
    id: 'f8af884c-78dc-4eb4-930a-2468b66b26f6',
    project_slug: 'ozgur',
    panel: 7,
    panel_name: 'Flight Controls',
    ata: '27-00',
    cover_page: { number: 'CP-7', issue: 'A' },
    document_name: 'Flight manual',
    document_no: 'TD-7',
    document_issue: 'B',
    signature_panel: ['Panel A'],
    requirements: ['CS-25'],
    version: 4,
    created_at: '2026-08-01T10:00:00Z'
  })
  const fields = normalizeCompdocFields({
    schema_version: 5,
    project: 'ozgur',
    fields: [
      {
        key: 'panel',
        label: 'Panel',
        required: false,
        read_only: false,
        filter_kind: 'select',
        sortable: true,
        option_source: 'panels'
      },
      { key: 'cover_page', label: 'Cover Page', required: true, read_only: false },
      { key: 'document_name', label: 'Document Name', required: true, read_only: false },
      { key: 'document_no', label: 'Document No', required: false, read_only: false },
      { key: 'document_issue', label: 'Document Issue', required: false, read_only: false },
      {
        key: 'path',
        label: 'Path',
        required: false,
        read_only: false,
        filter_kind: 'text',
        sortable: true
      }
    ]
  })

  assert.equal(document.project, 'ozgur')
  assert.equal(document.panel, 7)
  assert.equal(document.panel_name, 'Flight Controls')
  assert.equal(document.ata, '27-00')
  assert.equal(document.cover_page_no, 'CP-7')
  assert.equal(document.cover_page_issue, 'A')
  assert.equal(document.document_name, 'Flight manual')
  assert.equal(document.document_no, 'TD-7')
  assert.equal(document.document_issue, 'B')
  assert.deepEqual(
    fields.fields.map((field) => field.key),
    ['panel', 'cover_page_no', 'cover_page_issue', 'document_name', 'document_no', 'document_issue']
  )
  assert.equal(fields.fields.find((field) => field.key === 'panel').filter_kind, 'select')
  assert.equal(fields.fields.find((field) => field.key === 'cover_page_no').sortable, true)
})

test('document operation reasons are optional in the UI', () => {
  const combinedSource = optionalReasonSources.join('\n')

  assert.doesNotMatch(combinedSource, /meaningful .*reason/i)
  assert.doesNotMatch(combinedSource, /Required reason/)
  assert.match(combinedSource, /Reason \(optional\)/)
  assert.match(combinedSource, /Change reason \(optional\)/)
})

test('personal follows use the canonical scoped resource without user or document payloads', async () => {
  const loaded = await captureRequest(() => fetchFollowing('özgür test', 'doc-id'), {
    following: false
  })
  const saved = await captureRequest(() => setFollowing('ozgur', 'document-id', true), {
    following: true
  })
  const removed = await captureRequest(() => setFollowing('ozgur', 'document-id', false), null)
  assert.equal(loaded.url, 'projects/%C3%B6zg%C3%BCr%20test/compliance-documents/doc-id/follow/')
  assert.equal(saved.url, 'projects/ozgur/compliance-documents/document-id/follow/')
  assert.equal(saved.method, 'put')
  assert.deepEqual(JSON.parse(saved.data), {})
  assert.equal(removed.url, saved.url)
  assert.equal(removed.method, 'delete')
  assert.equal(removed.data, undefined)
  await assert.rejects(
    () => fetchFollowing('ozgur', 'doc/id'),
    /cannot contain traversal or encoded separators/
  )
})

test('explains the bounded register export and cleans download resources', async () => {
  const toolbar = await readFile(
    new URL('../../src/features/compliance/components/CompDocTableToolbar.vue', import.meta.url),
    'utf8'
  )
  const table = await readFile(
    new URL('../../src/features/compliance/pages/CompDocTable.vue', import.meta.url),
    'utf8'
  )
  const overview = await readFile(
    new URL('../../src/features/compliance/components/CompDocOverview.vue', import.meta.url),
    'utf8'
  )

  const controller = await readFile(
    new URL('../../src/features/compliance/composables/compdocController.ts', import.meta.url),
    'utf8'
  )
  const download = await readFile(
    new URL('../../src/shared/services/download.ts', import.meta.url),
    'utf8'
  )
  assert.match(toolbar, /all active documents/)
  assert.match(toolbar, /emit\('exportExcel'\)/)
  assert.match(table, /@export-excel="store\.downloadExcel"/)
  assert.doesNotMatch(overview, /Downloader|downloadExcel/)
  assert.doesNotMatch(toolbar, /n-modal|setTimeout/)
  assert.match(controller, /exportCompdocWorkbook\(project, request.signal\)/)
  assert.match(controller, /saveBlobAsFile\(file/)
  assert.match(download, /URL\.revokeObjectURL\(url\)/)
})

test('loads CompDoc history when list responses omit the lazy-loaded field', () => {
  assert.equal(shouldLoadCompdocHistory({ id: 'document-id' }, true), true)
  assert.equal(shouldLoadCompdocHistory({ id: 'document-id', history: null }, true), true)
  assert.equal(shouldLoadCompdocHistory({ id: 'document-id', history: [] }, true), false)
  assert.equal(shouldLoadCompdocHistory({ id: 'document-id' }, false), false)
  assert.equal(shouldLoadCompdocHistory({}, true), false)
})

test('preview requests persistence-free impact metadata', async () => {
  const captured = await captureRequest(
    () => previewCompdocImport('projects/ozgur/compliance-documents/', workbook()),
    previewResponse()
  )

  assert.equal(captured.url, 'projects/ozgur/compliance-documents/imports/preview/')
  assert.equal(captured.data.get('confirmation_token'), null)
  assert.equal(captured.data.get('file').name, 'compdocs.xlsx')
})

test('confirmation sends the signed decision with the exact file', async () => {
  const file = workbook()
  const captured = await captureRequest(
    () => confirmCompdocImport('projects/ozgur/compliance-documents/', file, 'signed-preview'),
    { message: 'Imported', invalid_documents: [] }
  )

  assert.equal(captured.url, 'projects/ozgur/compliance-documents/imports/confirm/')
  assert.equal(captured.data.get('confirmation_token'), 'signed-preview')
  assert.equal(captured.data.get('file'), file)
})

test('import UI refreshes database-conflicted previews without discarding the workbook', async () => {
  const [component, composable] = await Promise.all([
    readFile(
      new URL('../../src/features/compliance/components/UploadPopup.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/composables/useCompdocImport.ts', import.meta.url),
      'utf8'
    )
  ])

  assert.match(component, /previewNotice/)
  assert.match(component, /protected against concurrent database changes/)
  assert.match(composable, /VERSION_CONFLICT/)
  assert.match(composable, /COMPDOC_IMPORT_PREVIEW_EXPIRED/)
  assert.match(composable, /await loadPreview\(pendingFile\.value, true\)/)
  assert.doesNotMatch(composable, /finally[\s\S]{0,100}resetUploadState/)
})

test('CompDoc UI gates every mutation with independent project permissions', async () => {
  const [table, toolbar, remoteTable, popup] = await Promise.all([
    readFile(
      new URL('../../src/features/compliance/pages/CompDocTable.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/components/CompDocTableToolbar.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/composables/remoteTable.ts', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/components/CompDocPopup.vue', import.meta.url),
      'utf8'
    )
  ])

  assert.match(table, /canView = permission\('read'\)/)
  assert.match(table, /canAdd = permission\('add'\)/)
  assert.match(table, /canChange = permission\('edit'\)/)
  assert.match(table, /canDelete = permission\('delete'\)/)
  assert.match(table, /canIntegrate = permission\('integrate'\)/)
  assert.match(table, /hasCompliancePermission\(\s*projectCatalog\.projects\.find/)
  assert.match(table, /canIntegrate\.value && \(canAdd\.value \|\| canChange\.value\)/)
  assert.match(
    table,
    /canOpenAllocations = computed\(\s*\(\) => numberingConfigured\.value && canWriteWithIntegration\.value/
  )
  assert.match(
    table,
    /canNumberExisting = computed\(\(\) => canOpenAllocations\.value && canChange\.value\)/
  )
  assert.doesNotMatch(table, /hasEffectiveRole|_compdoc/)
  assert.match(
    table,
    /officeEnabled = computed\(\(\) => projectCatalog\.hasFeature\(project\.value, 'office'\)/
  )
  assert.match(
    table,
    /doorsEnabled = computed\(\(\) => projectCatalog\.hasFeature\(project\.value, 'doors'\)/
  )
  assert.match(table, /canImportExcel = computed\(\(\) => officeEnabled\.value && canAdd\.value\)/)
  assert.match(
    table,
    /canImportDoors = computed\(\(\) => doorsEnabled\.value && canWriteWithIntegration\.value\)/
  )
  assert.match(table, /<UploadPopup\s+v-if="canImportExcel"/)
  assert.match(table, /:can-export-excel="officeEnabled"/)
  assert.match(table, /:can-export="officeEnabled"/)
  assert.match(toolbar, /v-if="exportOptions.length"/)
  assert.match(table, /<DoorsImportPopup\s+v-if="canImportDoors"/)
  assert.match(table, /canIntegrate\.value\s*\? \(activeProject\.value\?\.issue_check_providers/)
  assert.match(toolbar, /v-if="issueOptions.length"/)
  assert.match(table, /:can-delete="canDelete"/)
  assert.match(table, /compdocDashboardFilters\(route\.query\)/)
  assert.doesNotMatch(toolbar, /quickFilter|Archived/)
  assert.match(toolbar, /v-if="canCreate"/)
  assert.doesNotMatch(toolbar, /CompDocBulkDelete/)
  assert.match(
    remoteTable,
    /watch\(\s*\[\s*dependencies\.project,\s*dependencies\.canView,/,
    'The remote table must watch both project and view permission'
  )
  assert.match(remoteTable, /dependencies\.dashboardFilters/)
  assert.match(popup, /popupMode ={2,3} 'view' && canEdit/)
})

test('CompDoc table rejects stale project and list responses', async () => {
  const store = await readFile(
    new URL('../../src/features/compliance/composables/compdocController.ts', import.meta.url),
    'utf8'
  )

  assert.match(store, /const requestedProject = state\.projectName/)
  assert.match(store, /const requestId = \+\+state\.listRequestId/)
  assert.match(
    store,
    /state\.projectName === requestedProject && state\.listRequestId === requestId/
  )
  assert.match(store, /fetchCompdocOptions\(requestedProject, 'panel'\)/)
  assert.match(store, /fetchCompdocOptions\(requestedProject, 'ata'\)/)
  assert.match(store, /if \(state\.projectName !== requestedProject\) return/)
  assert.doesNotMatch(tableSource, /provideOrganizationController/)
})

test('loads project-scoped compliance selector options', async () => {
  let options
  const captured = await captureRequest(
    async () => {
      options = await fetchCompdocOptions('ozgur', 'panel')
    },
    {
      count: 1,
      next: null,
      previous: null,
      results: [{ id: 7, label: 'Flight Controls' }]
    }
  )

  assert.equal(captured.url, 'projects/ozgur/compliance-documents/options/')
  assert.equal(captured.params.kind, 'panel')
  assert.deepEqual(options, [{ id: 7, label: 'Flight Controls' }])
})

test('dashboard releases cancellation ownership after complete project analytics', async () => {
  const controller = new AbortController()
  let summary
  const captured = await captureRequest(async () => {
    summary = await fetchCompdocDashboard('project name', controller.signal)
  }, dashboardResponse())

  assert.equal(captured.url, 'projects/project%20name/compliance-documents/dashboard/')
  assert.notEqual(captured.signal, controller.signal)
  assert.equal(captured.signal.aborted, false)
  controller.abort()
  assert.equal(controller.signal.aborted, true)
  assert.equal(captured.signal.aborted, false)
  assert.deepEqual(summary, dashboardResponse())
})

test('dashboard cancels a pending analytics request before its response completes', async () => {
  const originalAdapter = axios.defaults.adapter
  const controller = new AbortController()
  let captured
  let started
  let finishResponse
  let responseCompleted = false
  const requestStarted = new Promise((resolve) => (started = resolve))
  axios.defaults.adapter = (config) =>
    new Promise((resolve, reject) => {
      captured = config
      finishResponse = () => {
        responseCompleted = true
        resolve({ data: dashboardResponse(), status: 200, statusText: 'OK', headers: {}, config })
      }
      config.signal.addEventListener('abort', () => reject(new Error('Transport aborted.')), {
        once: true
      })
      started()
    })
  try {
    const request = fetchCompdocDashboard('project name', controller.signal)
    await requestStarted
    assert.equal(captured.url, 'projects/project%20name/compliance-documents/dashboard/')
    assert.equal(captured.signal.aborted, false)
    controller.abort()
    assert.equal(captured.signal.aborted, true)
    await assert.rejects(request, { code: 'ERR_CANCELED' })
    assert.equal(responseCompleted, false)
    finishResponse()
  } finally {
    controller.abort()
    axios.defaults.adapter = originalAdapter
  }
})

test('dashboard isolates paginated table state and stale project responses', async () => {
  const [applicationHome, complianceHome, projectDashboard, routes, menu, composable, dashboard] =
    await Promise.all([
      readFile(new URL('../../src/app/pages/Home.vue', import.meta.url), 'utf8'),
      readFile(new URL('../../src/features/compliance/pages/Home.vue', import.meta.url), 'utf8'),
      readFile(
        new URL('../../src/features/compliance/pages/CertificationProject.vue', import.meta.url),
        'utf8'
      ),
      readFile(new URL('../../src/app/router/routes.ts', import.meta.url), 'utf8'),
      readFile(new URL('../../src/app/services/mainMenu.ts', import.meta.url), 'utf8'),
      readFile(
        new URL('../../src/features/compliance/composables/dashboard.ts', import.meta.url),
        'utf8'
      ),
      readFile(
        new URL(
          '../../src/features/compliance/components/ComplianceDashboard.vue',
          import.meta.url
        ),
        'utf8'
      )
    ])

  assert.match(applicationHome, /ActionCenter/)
  assert.doesNotMatch(applicationHome, /ComplianceDashboard/)
  assert.match(complianceHome, /certificationCards/)
  assert.match(projectDashboard, /ComplianceDashboard/)
  assert.match(routes, /name: 'compdocsHome',[\s\S]*path: 'home'/)
  assert.match(menu, /item\(\s*'Dashboard',\s*'\/compdocs\/home',/)
  assert.match(composable, /activeController\?\.abort\(\)/)
  assert.match(composable, /sequence === requestSequence/)
  const summary = await readFile(
    new URL('../../src/features/compliance/components/DashboardSummary.vue', import.meta.url),
    'utf8'
  )
  assert.match(dashboard, /<DashboardSummary\s+:scope="focusedAnalytics"/)
  assert.match(summary, /slice: 'all',[\s\S]*count: props\.scope\.total/)
  assert.doesNotMatch(summary, /scope\.(archived|overdue)/)
  assert.doesNotMatch(dashboard, /focusedAnalytics\.overdue/)
  assert.doesNotMatch(dashboard, /summary\.archived/)
  assert.match(dashboard, /:focused-analytics="focusedAnalytics"/)
  const charts = await readFile(
    new URL('../../src/features/compliance/components/DashboardCharts.vue', import.meta.url),
    'utf8'
  )
  assert.match(charts, /focusedAnalytics\.chart_status_counts/)
  assert.match(dashboard, /CompDocRiskDashboard/)
  assert.match(charts, /focusedAnalytics\.timeline/)
  assert.match(charts, /focusedAnalytics\.pending_days/)
  assert.match(dashboard, /focusedAnalytics\.data_quality/)
  assert.doesNotMatch(composable, /useCompdocController|fetchCompdocs/)
})

test('adapts canonical workflow and history activity envelopes', async () => {
  let activity
  const captured = await captureRequest(
    async () => {
      activity = (await fetchCompdocActivity('ozgur', 'document-id')).results
    },
    {
      results: [
        {
          type: 'workflow',
          at: '2026-08-01T10:00:00Z',
          data: {
            actor: 'operator',
            reason: 'Ready',
            previous_status: 'unknown',
            status: 'to_be_issued'
          }
        },
        {
          type: 'history',
          at: '2026-08-03T10:00:00Z',
          data: {
            history_user: 'editor',
            history_change_reason: 'Corrected reference',
            history_type: 'Changed'
          }
        }
      ]
    }
  )

  assert.equal(captured.url, 'projects/ozgur/compliance-documents/document-id/activity/')
  assert.equal(activity[0].occurred_at, '2026-08-01T10:00:00Z')
  assert.equal(activity[0].type, 'workflow')
  assert.equal(activity[0].actor, 'operator')
  assert.equal(activity[1].type, 'history')
  assert.equal(activity[1].reason, 'Corrected reference')
})

test('CompDoc charts use responsive modern Chart.js rendering paths', async () => {
  const [status, timeline, legacyStore] = await Promise.all([
    readFile(
      new URL(
        '../../src/features/compliance/components/CompDocStatusDashboard.vue',
        import.meta.url
      ),
      'utf8'
    ),
    readFile(
      new URL(
        '../../src/features/compliance/components/CompDocTimelineDashboard.vue',
        import.meta.url
      ),
      'utf8'
    ),
    readFile(new URL('../../src/shared/stores/chartStore.js', import.meta.url), 'utf8')
  ])

  assert.match(status, /createStatusChartData/)
  assert.match(timeline, /createTimelineChartData/)
  assert.doesNotMatch(legacyStore, /Outlabels|\$compdocStore/)
})

test('keeps the workflow and activity resources independent of assignment features', async () => {
  const [service, options, workspace, table, activity, transition] = await Promise.all([
    readFile(
      new URL('../../src/features/compliance/api/compdocLifecycle.ts', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/api/compdocOptions.ts', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/components/CompDocWorkspace.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/pages/CompDocTable.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/compliance/components/CompDocActivity.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL(
        '../../src/features/compliance/components/CompDocTransitionPanel.vue',
        import.meta.url
      ),
      'utf8'
    )
  ])

  assert.match(service, /\/activity\//)
  assert.match(service, /\/transitions\//)
  assert.doesNotMatch(service, /\/reviews\/|\/work\/|bulk\//)
  assert.match(options, /options\//)
  assert.doesNotMatch(options, /'user'|'group'/)
  assert.match(workspace, /CompDocActivity/)
  assert.doesNotMatch(table, /type: 'selection'|CompDocBulkActions/)
  assert.match(activity, /fetchCompdocActivity/)
  assert.doesNotMatch(activity, /Record transition/)
  assert.match(transition, /status === 'delayed' \? 'to_be_issued'/)
  assert.match(workspace, /Record transition/)
})

async function captureRequest(callback, responseData) {
  const originalAdapter = axios.defaults.adapter
  let captured
  axios.defaults.adapter = async (config) => {
    captured = config
    return { data: responseData, status: 200, statusText: 'OK', headers: {}, config }
  }
  try {
    await callback()
    return captured
  } finally {
    axios.defaults.adapter = originalAdapter
  }
}

function workbook() {
  return new File(['workbook'], 'compdocs.xlsx', {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
  })
}

function previewResponse() {
  return {
    header_row: 1,
    mapped_columns: [],
    unmapped_columns: [],
    missing_columns: [],
    invalid_documents: [],
    created_count: 1,
    updated_count: 0,
    unchanged_count: 0,
    rejected_count: 0,
    confirmation_token: 'signed-preview',
    database_state_protected: true
  }
}

function dashboardResponse() {
  return dashboardSummary('project name')
}
