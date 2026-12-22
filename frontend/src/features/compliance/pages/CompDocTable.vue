<script setup lang="ts">
import { computed, ref, watch, nextTick, shallowRef, onBeforeUnmount } from 'vue'
import { useThemeVars } from 'naive-ui'
import { useRoute, useRouter } from 'vue-router'
import UpdateForm from '@/features/compliance/components/CompDocPopup.vue'
import CompDocWorkspace from '@/features/compliance/components/CompDocWorkspace.vue'
import UploadPopup from '@/features/compliance/components/UploadPopup.vue'
import DoorsImportPopup from '@/features/compliance/components/DoorsImportPopup.vue'
import CompDocTableToolbar from '@/features/compliance/components/CompDocTableToolbar.vue'
import CompDocSavedViews from '@/features/compliance/components/CompDocSavedViews.vue'
import CompDocBulkNumbering from '@/features/compliance/components/CompDocBulkNumbering.vue'
import DownloadComponent from '@/features/compliance/components/Downloader.vue'
import { provideCompdocController } from '@/features/compliance/composables/compdocController'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import { createStatusChartRows } from '@/features/compliance/api/compdocChartData'
import {
  DASHBOARD_FILTER_KEYS,
  compdocDashboardFilters,
  compdocQuickFilter,
  compdocRouteFilters
} from '@/features/compliance/api/compdocQuickFilters'
import { useCompdocColumnOverrides } from '@/features/compliance/composables/columnOverrides'
import { useCompdocIssueChecks } from '@/features/compliance/composables/issueChecks'
import { useCompdocRemoteTable } from '@/features/compliance/composables/remoteTable'
import { useCompdocWorkspace } from '@/features/compliance/composables/workspace'
import { formatApiError } from '@/shared/api/apiError'
import './CompDocTable.css'

const theme = useThemeVars()
const route = useRoute()
const router = useRouter()
const store = provideCompdocController()
const projectCatalog = useProjectCatalogStore()
const project = computed(() => String(route.params.project || ''))
const canView = permission('viewer')
const canAdd = permission('editor')
const canChange = permission('editor')
const canDelete = permission('manager')
const canImport = computed(() => canAdd.value && canChange.value)
const canViewAudits = canView
const catalogReady = computed(() => projectCatalog.status === 'ready')
const initialFilters = computed(() => compdocRouteFilters(route.query))
const dashboardFilters = computed(() => compdocDashboardFilters(route.query))
const dashboardFilterLabel = computed(() => {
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
  return ['tracking', 'ownership', 'reviews', 'transition', 'activity'].includes(requested)
    ? (requested as 'tracking' | 'ownership' | 'reviews' | 'transition' | 'activity')
    : 'overview'
})
const popup = ref()
const bulkNumbering = ref<InstanceType<typeof CompDocBulkNumbering>>()
const upload = ref()
const doorsImport = ref()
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
      window.$message.error('Could not load the summary. Please retry.')
  } finally {
    if (scope === store.scopeVersion) loadingSummary.value = false
  }
}
const download = ref()
const workspace = useCompdocWorkspace(store)
const { activeDocument, closeWorkspace, confirmDocumentDeletion, rowProps, workspaceVisible } =
  workspace
const overrides = useCompdocColumnOverrides(store, () => ({
  ...initialFilters.value,
  ...dashboardFilters.value
}))
const table = useCompdocRemoteTable({
  project,
  canView,
  columnOverrides: overrides.columns,
  initialFilters,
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
const issueChecks = useCompdocIssueChecks(
  computed(() => store.getCompdocs),
  overrides.issueValues
)
let linkedDocumentRequest = 0
function resetWorkspace() {
  linkedDocumentRequest++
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
      if (isCurrent()) window.$message.error(formatApiError(error))
    }
  },
  { immediate: true }
)

function changeWorkspaceVisibility(visible: boolean) {
  workspaceVisible.value = visible
  if (!visible && route.query.document) {
    const query = { ...route.query }
    delete query.document
    void router.replace({ query })
  }
}

function permission(minimum: 'viewer' | 'editor' | 'manager') {
  return computed(() => projectCatalog.hasManagementRole(project.value, 'compliance', minimum))
}

function createDocument() {
  popup.value?.openModal(createEmptyCompdoc(), 'new')
}

function applyQuickFilter(value: string) {
  table.replaceQuickFilters(compdocQuickFilter(value))
}

function clearDashboardFilter() {
  const query = { ...route.query }
  DASHBOARD_FILTER_KEYS.forEach((key) => delete query[key])
  void router.replace({ query })
}

void projectCatalog.load().catch(() => undefined)
</script>

<template>
  <n-spin v-if="projectCatalog.status === 'loading'" size="small" />
  <n-alert v-else-if="projectCatalog.error" type="error" :bordered="false">
    Project access could not be loaded: {{ projectCatalog.error }}
  </n-alert>
  <n-alert v-else-if="catalogReady && !canView" type="warning" :bordered="false">
    You do not have permission to view this project's compliance documents.
  </n-alert>
  <n-alert v-else-if="store.fieldsError" type="error" :bordered="false">
    Table schema could not be loaded: {{ store.fieldsError }}
    <template #action>
      <n-button size="small" @click="table.initialize(project, true)">Retry</n-button>
    </template>
  </n-alert>

  <template v-if="catalogReady && canView" :key="store.scopeVersion">
    <CompDocTableToolbar
      :project="project"
      :can-import="canImport"
      :can-create="canAdd"
      :can-open-allocations="canChange"
      :numbering-disabled="store.isLoading"
      :can-delete="canDelete"
      :can-view-audits="canViewAudits"
      :count="store.pagination.count"
      :page-size="table.pageSize.value"
      :search-value="table.search.value"
      :quick-filter-value="table.quickFilter.value"
      :checking="issueChecks.checking.value"
      :progress="issueChecks.progress.value"
      @import="upload.setActive(true)"
      @import-doors="doorsImport.setActive(true)"
      @create="createDocument"
      @number-missing="bulkNumbering?.open()"
      :loading-summary="loadingSummary"
      @summary="openSummary"
      @check="issueChecks.checkAll"
      @export="download.openModal('Excel')"
      @settings="router.push({ name: 'compdocsSettings', query: { project } })"
      @page-size="table.handlePageSize"
      @search="table.updateCustomFilter('search', $event)"
      @quick-filter="applyQuickFilter"
    >
      <template #saved-views><CompDocSavedViews :project="project" :table="table" /></template>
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
    <n-text depth="3" class="compdoc-table-hint">
      Select a document name to open its workspace. Press Enter or Space when a row is focused.
    </n-text>

    <UpdateForm ref="popup" :can-edit="canChange" />
    <CompDocBulkNumbering
      v-if="canChange"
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
      :can-edit="canChange && !activeDocument?.is_archived"
      :can-delete="canDelete"
      :initial-tab="workspaceTab"
      @view="popup?.openModal($event, 'view')"
      @edit="popup?.openModal($event, 'update')"
      @export="download?.openModal('Compliance Document Register')"
      @delete="confirmDocumentDeletion"
      @changed="workspace.refreshWorkspaceDocument"
    />
    <UploadPopup v-if="canImport" ref="upload" :upload-url="store.getUploadUrl" />
    <DoorsImportPopup v-if="canImport" ref="doorsImport" :collection-path="store.getUploadUrl" />
    <component :is="GraphComponent" v-if="GraphComponent" ref="graph" />
    <DownloadComponent ref="download" />
  </template>
</template>
