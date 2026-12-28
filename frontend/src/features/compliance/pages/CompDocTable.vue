<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref, watch, nextTick, shallowRef, onBeforeUnmount } from 'vue'
import { useThemeVars } from 'naive-ui'
import { useRoute, useRouter } from 'vue-router'
import UpdateForm from '@/features/compliance/components/CompDocPopup.vue'
import CompDocWorkspace from '@/features/compliance/components/CompDocWorkspace.vue'
import UploadPopup from '@/features/compliance/components/UploadPopup.vue'
import DoorsImportPopup from '@/features/compliance/components/DoorsImportPopup.vue'
import DoorsExportPopup from '@/features/compliance/components/DoorsExportPopup.vue'
import CompDocTableToolbar from '@/features/compliance/components/CompDocTableToolbar.vue'
import CompDocSavedViews from '@/features/compliance/components/CompDocSavedViews.vue'
import CompDocMailDraft from '@/features/compliance/components/CompDocMailDraft.vue'
import type { MailTarget } from '../api/mailDraft'
import type { ICompDoc } from '../models/compdocs'
import CompDocBulkNumbering from '@/features/compliance/components/CompDocBulkNumbering.vue'
import { provideCompdocController } from '@/features/compliance/composables/compdocController'
import {
  hasCompliancePermission,
  type CompliancePermission
} from '@/features/projects/models/projectRegistry'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { useSessionStore } from '@/features/session/stores/session'
import { panelChapters } from '../api/compdocOptions'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import { createStatusChartRows } from '@/features/compliance/api/compdocChartData'
import {
  DASHBOARD_FILTER_KEYS,
  compdocDashboardFilters
} from '@/features/compliance/api/compdocQuickFilters'
import { useCompdocColumnOverrides } from '@/features/compliance/composables/columnOverrides'
import { useFollowMonitor } from '@/features/compliance/composables/useFollowMonitor'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import { useCompdocIssueChecks } from '@/features/compliance/composables/issueChecks'
import { useCompdocRemoteTable } from '@/features/compliance/composables/remoteTable'
import { useCompdocWorkspace } from '@/features/compliance/composables/workspace'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { getDoorsExportAvailability, type DoorsExportAvailability } from '../api/compdocDoorsExport'
import './CompDocTable.css'

const theme = useThemeVars()
const route = useRoute()
const router = useRouter()
const store = provideCompdocController()
const projectCatalog = useProjectCatalogStore()
const project = computed(() => String(route.params.project || ''))
const canView = permission('read')
const canAdd = permission('add')
const canChange = permission('edit')
const canDelete = permission('delete')
const canIntegrate = permission('integrate')
const canImportDoors = computed(() => canIntegrate.value && (canAdd.value || canChange.value))
const canNumberExisting = computed(() => canIntegrate.value && canChange.value)
const canViewAudits = canView
const catalogReady = computed(() => projectCatalog.status === 'ready')
const dashboardFilters = computed<Record<string, string>>(() => {
  const panel = route.query.related_panel
  if (typeof panel === 'string' && /^[1-9]\d*$/.test(panel) && Number.isSafeInteger(Number(panel)))
    return { panel }
  return compdocDashboardFilters(route.query)
})
const dashboardFilterLabel = computed(() => {
  const linked = dashboardFilters.value.panel
  if (linked)
    return store.getPanels.find((item) => String(item.id) === linked)?.name || `Panel #${linked}`
  const {
    dashboard_risk: risk,
    dashboard_quality: quality,
    dashboard_cat: cat,
    dashboard_delivery: delivery,
    dashboard_cover_page_no: cover,
    dashboard_panel: panel,
    dashboard_panel_id: panelId,
    dashboard_ata: ata
  } = dashboardFilters.value
  if (cat === undefined && !delivery && !risk && !quality) return ''
  const labels = []
  if (risk) labels.push(`Risk · ${risk.replaceAll('_', ' ')}`)
  if (quality) labels.push(quality.replaceAll('_', ' '))
  if (delivery) {
    const issued = delivery.startsWith('issued:')
    const status = delivery.replace(/^issued:/, '')
    const choice = issued
      ? store.fields
          .find((field) => field.key === 'status')
          ?.choices.find((item) => item.value === status)
      : undefined
    const rows = createStatusChartRows(
      { [status]: 1 },
      choice ? [{ value: status, label: choice.label }] : []
    )
    labels.push(`${issued ? 'Issued' : 'Not issued'} · ${rows[0].label}`)
  }
  if (cat !== undefined) labels.push(cat ? `CAT ${cat}` : 'CAT unspecified')
  if (cover) labels.push(`Cover Page · ${cover}`)
  if (panel) labels.push(panel)
  if (panelId === 'unassigned') labels.push('Unassigned')
  else if (panelId) {
    const reference = store.getPanels.find((item) => String(item.id) === panelId)
    labels.push(reference?.name || `Panel #${panelId}`)
  }
  if (ata) labels.push(`ATA ${ata}`)
  return labels.join(' · ')
})
const workspaceTab = computed(() => {
  const requested = String(route.query.workspace || '')
  if (requested === 'transition' && !canChange.value) return 'overview'
  return ['tracking', 'transition', 'activity'].includes(requested)
    ? (requested as 'tracking' | 'transition' | 'activity')
    : 'overview'
})
const popup = ref()
const bulkNumbering = ref<InstanceType<typeof CompDocBulkNumbering>>()
const upload = ref()
const toolbar = ref<InstanceType<typeof CompDocTableToolbar>>()
const doorsImport = ref()
const doorsExport = ref<InstanceType<typeof DoorsExportPopup>>()
type SummaryComponent = (typeof import('../components/Graph.vue'))['default']
const GraphComponent = shallowRef<SummaryComponent>()
const graph = ref<InstanceType<SummaryComponent>>()
const loadingSummary = ref(false)
async function openSummary() {
  if (loadingSummary.value) return
  const scope = store.scopeVersion
  loadingSummary.value = true
  try {
    GraphComponent.value ??= (await import('../components/Graph.vue')).default
    await nextTick()
    if (scope === store.scopeVersion) graph.value?.openModal(store.getCompdocs)
  } catch {
    if (scope === store.scopeVersion)
      window.$message.error(
        errorText('Could not load the summary. Please retry.', 'Özet yüklenemedi. Tekrar deneyin.')
      )
  } finally {
    if (scope === store.scopeVersion) loadingSummary.value = false
  }
}
const followMonitor = useFollowMonitor()
const workspace = useCompdocWorkspace(store, (id) => {
  void followMonitor?.refresh()
  if (route.query.document === id) clearLinkedDocument()
})
const { activeDocument, closeWorkspace, confirmDocumentDeletion, workspaceVisible } = workspace
const mailMenu = ref<{ x: number; y: number; target: MailTarget }>()
const mailTarget = ref<MailTarget>()
function rowProps(document: ICompDoc) {
  const base = workspace.rowProps(document)
  const openMenu = (event: MouseEvent | KeyboardEvent) => {
    if (!document.id || !canView.value || !(event.currentTarget instanceof HTMLElement)) return
    event.preventDefault()
    const row = event.currentTarget.getBoundingClientRect()
    const pointer = event instanceof MouseEvent && (event.clientX || event.clientY)
    mailMenu.value = {
      x: pointer ? event.clientX : Math.max(row.left, 0) + 16,
      y: pointer ? event.clientY : row.bottom,
      target: { project: project.value, document_id: document.id }
    }
  }
  return {
    ...base,
    'aria-haspopup': 'menu',
    onContextmenu: openMenu,
    onKeydown(event: KeyboardEvent) {
      if (
        event.target === event.currentTarget &&
        (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10'))
      ) {
        openMenu(event)
      } else if (!mailMenu.value) base.onKeydown(event)
    }
  }
}
const session = useSessionStore()
const doorsAvailability = shallowRef<DoorsExportAvailability>()
const exportAvailabilityRefresh = ref(0)
watch(
  [project, catalogReady, canView, () => session.getUser.dashboard_only, exportAvailabilityRefresh],
  async ([slug, ready, allowed, dashboardOnly], previous, onCleanup) => {
    if (!slug || !ready || !allowed || dashboardOnly) {
      doorsAvailability.value = undefined
      return
    }
    if (previous[0] !== slug) doorsAvailability.value = undefined
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      const availability = await getDoorsExportAvailability(slug, controller.signal)
      if (!controller.signal.aborted) doorsAvailability.value = availability
    } catch {
      if (!controller.signal.aborted) doorsAvailability.value = undefined
    }
  },
  { immediate: true }
)
watch(
  [project, canView],
  ([slug, allowed]) => {
    if (slug && allowed) viewPreferences(session.getUser.id, 'certification').save({ recent: slug })
  },
  { immediate: true }
)
const allowTeamcenter = computed(() => !session.getUser.dashboard_only)
const issueChecks = useCompdocIssueChecks(
  computed(() => store.getCompdocs),
  () => allowTeamcenter.value,
  followMonitor?.manual,
  useConnectionPrompt(),
  () => project.value,
  () => canIntegrate.value
)
watch(canIntegrate, () => issueChecks.reset())
const overrides = useCompdocColumnOverrides(store, issueChecks, () => dashboardFilters.value)
const table = useCompdocRemoteTable({
  userId: session.getUser.id,
  project,
  canView,
  columnOverrides: overrides.columns,
  dashboardFilters,
  store
})
const displayColumns = computed(() => table.columns.value)
const tableScrollX = computed(() =>
  displayColumns.value.reduce((total, column) => {
    const width = 'width' in column ? Number(column.width) : 0
    const minWidth = 'minWidth' in column ? Number(column.minWidth) : 0
    return total + (Number.isFinite(width) && width > 0 ? width : minWidth || 160)
  }, 0)
)
let linkedDocumentRequest = 0
function resetWorkspace() {
  linkedDocumentRequest++
  mailMenu.value = undefined
  mailTarget.value = undefined
  loadingSummary.value = false
  issueChecks.reset()
  closeWorkspace()
}
watch(() => store.scopeVersion, resetWorkspace, { flush: 'sync' })
onBeforeUnmount(resetWorkspace)
watch(
  () => [route.query.document, project.value, canView.value, store.getProjectName] as const,
  async ([document, selectedProject, hasAccess, loadedProject]) => {
    const requestId = ++linkedDocumentRequest
    if (
      typeof document !== 'string' ||
      !hasAccess ||
      loadedProject !== selectedProject ||
      (workspaceVisible.value && activeDocument.value?.id === document)
    )
      return
    const match = store.getCompdocs.find((item) => item.id === document)
    if (match) {
      workspace.openWorkspace(match)
      return
    }
    const selection = workspace.selectionVersion
    const isCurrent = () =>
      requestId === linkedDocumentRequest &&
      selection === workspace.selectionVersion &&
      route.query.document === document &&
      project.value === selectedProject &&
      canView.value
    try {
      const fetched = await store.fetchCompdoc(document)
      if (isCurrent()) workspace.openWorkspace(fetched)
    } catch (error) {
      if (isCurrent()) showErrorMessage(formatApiErrorFeedback(error))
    }
  },
  { immediate: true }
)

function changeWorkspaceVisibility(visible: boolean) {
  if (visible) return
  closeWorkspace()
  if (route.query.document) clearLinkedDocument()
}

function clearLinkedDocument() {
  const query = { ...route.query }
  delete query.document
  delete query.workspace
  void router.replace({ query })
}

function permission(action: CompliancePermission) {
  return computed(() =>
    hasCompliancePermission(
      projectCatalog.projects.find((p) => p.slug === project.value),
      action
    )
  )
}

function createDocument() {
  const draft = createEmptyCompdoc()
  const panels = store.getPanels
  if (panels.length === 1) {
    const panel = panels[0]
    const chapters = [...new Set(panelChapters(panel).filter(Boolean))]
    draft.panel_assignments = [
      { panel: panel.id, name: panel.name, ata_chapters: chapters.length === 1 ? chapters : [] }
    ]
  }
  popup.value?.openModal(draft, 'new')
}

function clearDashboardFilter() {
  const query = { ...route.query }
  delete query.related_panel
  DASHBOARD_FILTER_KEYS.forEach((key) => delete query[key])
  void router.replace({ query })
}

void projectCatalog.load().catch(() => undefined)
</script>

<template>
  <n-spin v-if="projectCatalog.status === 'loading'" size="small" />
  <n-alert v-else-if="projectCatalog.error" type="error" :bordered="false">
    Project access could not be loaded: <ErrorMessage :message="projectCatalog.error" />
  </n-alert>
  <n-alert v-else-if="catalogReady && !canView" type="warning" :bordered="false">
    You do not have permission to view this project's compliance documents.
  </n-alert>
  <n-alert v-else-if="store.fieldsError" type="error" :bordered="false">
    Table schema could not be loaded: <ErrorMessage :message="store.fieldsError" />
    <template #action>
      <n-button size="small" @click="table.initialize(project, true)">Retry</n-button>
    </template>
  </n-alert>

  <template v-if="catalogReady && canView" :key="store.scopeVersion">
    <CompDocTableToolbar
      ref="toolbar"
      :key="project"
      :project="project"
      :can-import="canAdd"
      :can-import-doors="canImportDoors"
      :can-integrate="canIntegrate"
      :can-edit="canChange"
      :can-number-existing="canNumberExisting"
      :can-export-doors="doorsAvailability?.allowed"
      :exporting-excel="store.exporting"
      :can-create="canAdd"
      :can-open-allocations="canImportDoors"
      :numbering-disabled="store.isLoading"
      :can-view-audits="canViewAudits"
      :count="store.pagination.count"
      :page-size="table.pageSize.value"
      :search-value="table.search.value"
      :checking="issueChecks.checking.value || issueChecks.connecting.value"
      :missing-providers="issueChecks.missingProviders.value"
      @connect="issueChecks.connect"
      :allow-teamcenter="allowTeamcenter"
      :progress="issueChecks.progress.value"
      @import="upload.setActive(true)"
      @import-doors="doorsImport.setActive(true)"
      @export-excel="store.downloadExcel"
      @export-doors="doorsExport?.setActive(true)"
      @check-export-availability="exportAvailabilityRefresh++"
      @create="createDocument"
      @number-missing="bulkNumbering?.open()"
      :loading-summary="loadingSummary"
      @summary="openSummary"
      @check="issueChecks.checkAll"
      @settings="router.push({ name: 'compdocsSettings', query: { project } })"
      @page-size="table.handlePageSize"
      @search="table.updateCustomFilter('search', $event)"
    >
      <template #saved-views>
        <router-link
          :to="{ name: 'compdocsHome', query: { view: 'documents', picker: '1' } }"
          custom
          v-slot="{ href, navigate }"
        >
          <n-button tag="a" :href="href" @click="navigate" size="small">Select project</n-button>
        </router-link>
        <CompDocSavedViews :project="project" :table="table" />
        <n-button
          v-if="table.hasFilters.value"
          size="small"
          @click="table.applyView({ filters: {}, ordering: null })"
          >Clear filters and sort</n-button
        >
      </template>
    </CompDocTableToolbar>
    <n-flex v-if="dashboardFilterLabel" align="center">
      <n-tag type="info">{{ dashboardFilterLabel }}</n-tag>
      <n-button text size="small" @click="clearDashboardFilter">Clear dashboard filter</n-button>
    </n-flex>

    <n-data-table
      :style="{
        '--compdoc-focus': theme.primaryColor,
        '--compdoc-selected': theme.primaryColorSuppl
      }"
      :loading="store.isLoading"
      striped
      remote
      size="medium"
      max-height="max(320px, calc(100vh - 300px))"
      :columns="displayColumns"
      :data="store.getCompdocs"
      :scroll-x="tableScrollX"
      :pagination="table.pagination.value"
      :row-key="table.rowKey"
      :row-props="rowProps"
      :filter-icon-popover-props="table.filterIconPopover"
      @update:filters="table.handleFilters"
      @update:sorter="table.handleSorter"
      @update:page="table.handlePage"
      @update:page-size="table.handlePageSize"
    />
    <n-dropdown
      v-if="mailMenu"
      trigger="manual"
      placement="bottom-start"
      show
      :x="mailMenu.x"
      :y="mailMenu.y"
      :options="[{ label: 'E-posta hazırla', key: 'mail' }]"
      :on-clickoutside="() => (mailMenu = undefined)"
      @update:show="!$event && (mailMenu = undefined)"
      @select="mailTarget = mailMenu?.target"
    />
    <CompDocMailDraft v-if="mailTarget" :target="mailTarget" @close="mailTarget = undefined" />
    <n-text depth="3" class="compdoc-table-hint">
      Select a document name to open its workspace. Press Enter or Space when a row is focused.
      Right-click or press Shift+F10 to prepare an email.
    </n-text>

    <UpdateForm ref="popup" :can-edit="canChange" :can-add="canAdd" :can-integrate="canIntegrate" />
    <CompDocBulkNumbering
      v-if="canNumberExisting"
      :key="project"
      ref="bulkNumbering"
      :documents="store.getCompdocs"
      :project="project"
      :can-edit="canChange"
      @updated="store.acceptUpdatedCompdoc"
    />
    <CompDocWorkspace
      :show="workspaceVisible"
      @update:show="changeWorkspaceVisibility"
      :document="activeDocument"
      :project="project"
      :can-edit="canChange"
      :can-delete="canDelete"
      :initial-tab="workspaceTab"
      @view="popup?.openModal($event, 'view')"
      @edit="popup?.openModal($event, 'update')"
      @delete="confirmDocumentDeletion"
      @changed="workspace.refreshWorkspaceDocument"
    />
    <UploadPopup
      v-if="canAdd"
      ref="upload"
      :upload-url="store.getUploadUrl"
      :can-view-audits="canViewAudits"
      @history="toolbar?.openImportHistory()"
    />
    <DoorsImportPopup
      v-if="canImportDoors"
      :project="project"
      ref="doorsImport"
      :can-view-audits="canViewAudits"
      @history="toolbar?.openImportHistory()"
      :collection-path="store.getUploadUrl"
    />
    <DoorsExportPopup
      v-if="doorsAvailability?.allowed"
      ref="doorsExport"
      :project="project"
      :available="doorsAvailability.available"
      :default-path="doorsAvailability.default_module_path"
    />
    <component :is="GraphComponent" v-if="GraphComponent" ref="graph" />
  </template>
</template>
