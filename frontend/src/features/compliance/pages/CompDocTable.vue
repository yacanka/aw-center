<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { saveBlobAsFile } from '@/shared/services/download'
import { downloadCoverPage } from '../api/compdocFiles'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, h, ref, watch, shallowRef, onBeforeUnmount } from 'vue'
import {
  NButton,
  NCheckbox,
  NDropdown as RowDropdown,
  NIcon,
  useThemeVars,
  type DataTableColumns,
  type PaginationInfo
} from 'naive-ui'
import { Keyboard20Regular, MoreHorizontal20Regular } from '@vicons/fluent'
import CompDocPageSize from '../components/CompDocPageSize.vue'
import CompDocTableOptions from '../components/CompDocTableOptions.vue'
import CompDocQuality from '../components/CompDocQuality.vue'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useRoute, useRouter } from 'vue-router'
import UpdateForm from '@/features/compliance/components/CompDocPopup.vue'
import CompDocWorkspace from '@/features/compliance/components/CompDocWorkspace.vue'
import UploadPopup from '@/features/compliance/components/UploadPopup.vue'
import DoorsImportPopup from '@/features/compliance/components/DoorsImportPopup.vue'
import DoorsExportPopup from '@/features/compliance/components/DoorsExportPopup.vue'
import CompDocTableToolbar from '@/features/compliance/components/CompDocTableToolbar.vue'
import CertificationEmptyState from '../components/CertificationEmptyState.vue'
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
import { deliveryFilterLabel } from '@/features/compliance/api/compdocWorkspace'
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
import { fetchNumberingOptions } from '../api/compdocNumbering'
import './CompDocTable.css'

const theme = useThemeVars()
const t = useInterfaceText()
const route = useRoute()
const router = useRouter()
const store = provideCompdocController()
const projectCatalog = useProjectCatalogStore()
const project = computed(() => String(route.params.project || ''))
const activeProject = computed(() =>
  projectCatalog.projects.find((item) => item.slug === project.value)
)
const canView = permission('read')
const canAdd = permission('add')
const canChange = permission('edit')
const canDelete = permission('delete')
const canIntegrate = permission('integrate')
const canWriteWithIntegration = computed(
  () => canIntegrate.value && (canAdd.value || canChange.value)
)
const officeEnabled = computed(() => projectCatalog.hasFeature(project.value, 'office'))
const doorsEnabled = computed(() => projectCatalog.hasFeature(project.value, 'doors'))
const canImportExcel = computed(() => officeEnabled.value && canAdd.value)
const canImportDoors = computed(() => doorsEnabled.value && canWriteWithIntegration.value)
const numberingConfigured = ref(false)
const canOpenAllocations = computed(
  () => numberingConfigured.value && canWriteWithIntegration.value
)
const canNumberExisting = computed(() => canOpenAllocations.value && canChange.value)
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
    labels.push(deliveryFilterLabel(delivery, choice?.label))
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
const followMonitor = useFollowMonitor()
const qualityOpen = ref(false)
const qualitySelection = ref(new Set<string>())
const workspace = useCompdocWorkspace(store, (id) => {
  qualitySelection.value.delete(id)
  void followMonitor?.refresh()
  if (route.query.document === id) clearLinkedDocument()
})
const { activeDocument, closeWorkspace, confirmDocumentDeletion, workspaceVisible } = workspace
const rowMenu = shallowRef<{ x: number; y: number; row: ICompDoc }>()
const mailTarget = ref<MailTarget>()
const coverRequest = shallowRef<AbortController>()
const rowActions = computed(() => [
  { key: 'open', label: t('Open workspace') },
  ...(canChange.value ? [{ key: 'edit', label: t('Edit') }] : []),
  ...(officeEnabled.value
    ? [
        {
          key: 'cover',
          label: coverRequest.value ? t('Creating cover page…') : t('Create cover page'),
          disabled: Boolean(coverRequest.value)
        }
      ]
    : []),
  { key: 'mail', label: 'E-posta hazırla' }
])

async function createCoverPage(id: string) {
  if (!officeEnabled.value || coverRequest.value) return
  const request = new AbortController()
  coverRequest.value = request
  try {
    const file = await downloadCoverPage(project.value, id, request.signal)
    if (!request.signal.aborted) saveBlobAsFile(file, `cover-${id}.docx`)
  } catch (error) {
    if (!request.signal.aborted) showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    if (coverRequest.value === request) coverRequest.value = undefined
  }
}

function selectRowAction(key: string, row = rowMenu.value?.row) {
  rowMenu.value = undefined
  if (!row?.id || !canView.value) return
  if (key === 'open') workspace.openWorkspace(row)
  if (key === 'edit' && canChange.value) popup.value?.openModal(row, 'update')
  if (key === 'cover') void createCoverPage(row.id)
  if (key === 'mail') mailTarget.value = { project: project.value, document_id: row.id }
}

function rowProps(document: ICompDoc) {
  const base = workspace.rowProps(document)
  const openMenu = (event: MouseEvent | KeyboardEvent) => {
    if (!document.id || !canView.value || !(event.currentTarget instanceof HTMLElement)) return
    event.preventDefault()
    const row = event.currentTarget.getBoundingClientRect()
    const pointer = event instanceof MouseEvent && (event.clientX || event.clientY)
    rowMenu.value = {
      x: pointer ? event.clientX : Math.max(row.left, 0) + 16,
      y: pointer ? event.clientY : row.bottom,
      row: document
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
      } else if (!rowMenu.value) base.onKeydown(event)
    }
  }
}
const session = useSessionStore()
watch(
  [project, canView, canWriteWithIntegration],
  async ([slug, readable, allowed], _, onCleanup) => {
    numberingConfigured.value = false
    if (!slug || !readable || !allowed) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      const options = await fetchNumberingOptions(slug, controller.signal)
      if (!controller.signal.aborted) numberingConfigured.value = options.configured === true
    } catch {
      // Keep numbering hidden until the server confirms it is configured for this project.
    }
  },
  { immediate: true }
)
const doorsAvailability = shallowRef<DoorsExportAvailability>()
const exportAvailabilityRefresh = ref(0)
watch(
  [
    project,
    catalogReady,
    canView,
    () => session.getUser.dashboard_only,
    doorsEnabled,
    exportAvailabilityRefresh
  ],
  async ([slug, ready, allowed, dashboardOnly, doors], previous, onCleanup) => {
    if (!slug || !ready || !allowed || dashboardOnly || !doors) {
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
const issueProviders = computed(() =>
  canIntegrate.value
    ? (activeProject.value?.issue_check_providers ?? []).filter(
        (provider) =>
          projectCatalog.hasFeature(project.value, provider) &&
          (provider !== 'teamcenter' || !session.getUser.dashboard_only)
      )
    : []
)
const issueChecks = useCompdocIssueChecks(
  computed(() => store.getCompdocs),
  () => issueProviders.value,
  followMonitor
    ? (provider, number, signal) => followMonitor.manual(project.value, provider, number, signal)
    : undefined,
  useConnectionPrompt(),
  () => project.value
)
watch(issueProviders, issueChecks.reset)
const overrides = useCompdocColumnOverrides(store, issueChecks, () => dashboardFilters.value)
const table = useCompdocRemoteTable({
  userId: session.getUser.id,
  project,
  canView,
  columnOverrides: overrides.columns,
  dashboardFilters,
  store
})
const tableOptions = ref<InstanceType<typeof CompDocTableOptions>>()
const pagination = computed(() => ({
  ...table.pagination.value,
  pageSlot: 6,
  prefix: (info: PaginationInfo) => h(CompDocPageSize, { info, onChange: table.handlePageSize })
}))
const displayColumns = computed<DataTableColumns<ICompDoc>>(() => {
  const combined = table.settings.state.list.some(
    (item) => item.key === 'document_no' && item.underName
  )
  const columns = table.columns.value
    .filter((column) => !combined || !('key' in column) || column.key !== 'document_no')
    .map((column) => {
      if (!('key' in column) || 'children' in column) return column
      if (column.key === 'document_name')
        return {
          ...column,
          title: combined ? 'Document' : column.title,
          ellipsis: false,
          render: overrides.documentRenderer(combined, Boolean(column.ellipsis))
        }
      if (column.key === 'document_issue') return { ...column, title: 'Issue' }
      if (column.key === 'target_date') return { ...column, title: 'Target date' }
      return column
    })
  if (!columns.length) return []
  return [
    {
      key: 'quality-selection',
      title: '',
      width: 48,
      align: 'center',
      render: renderQualitySelection
    },
    ...columns,
    { key: 'actions', title: '', width: 48, align: 'center', render: renderRowMenu }
  ]
})
function renderQualitySelection(row: ICompDoc) {
  if (!row.id) return null
  const documentId = row.id
  const label = t('Select for quality check') + ' · ' + row.document_name
  const selected = qualitySelection.value.has(documentId)
  return h(NCheckbox, {
    'aria-label': label,
    title: label,
    checked: selected,
    disabled: !selected && qualitySelection.value.size >= 10000,
    onDblclick: (event: MouseEvent) => event.stopPropagation(),
    onUpdateChecked: (checked: boolean) => {
      if (checked) qualitySelection.value.add(documentId)
      else qualitySelection.value.delete(documentId)
    }
  })
}
function renderRowMenu(row: ICompDoc) {
  if (!row.id) return null
  return h(
    RowDropdown,
    {
      trigger: 'click',
      placement: 'bottom-end',
      options: rowActions.value,
      onSelect: (key: string) => selectRowAction(key, row)
    },
    () =>
      h(
        NButton,
        {
          quaternary: true,
          size: 'small',
          'aria-label': 'Actions · ' + row.document_name,
          'aria-haspopup': 'menu',
          onDblclick: (event: MouseEvent) => event.stopPropagation()
        },
        { icon: () => h(NIcon, { component: MoreHorizontal20Regular, size: 21 }) }
      )
  )
}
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
  qualityOpen.value = false
  qualitySelection.value.clear()
  rowMenu.value = undefined
  coverRequest.value?.abort()
  coverRequest.value = undefined
  mailTarget.value = undefined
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
    <section
      class="compdoc-register"
      :style="{
        '--register-ink': theme.textColor1,
        '--register-muted': theme.textColor3,
        '--register-border': theme.borderColor,
        '--register-surface': theme.cardColor,
        '--register-head': theme.tableHeaderColor,
        '--register-code': theme.fontFamilyMono,
        '--compdoc-focus': theme.primaryColor
      }"
    >
      <CompDocTableToolbar
        ref="toolbar"
        :key="project"
        :project="project"
        :can-import="canImportExcel"
        :can-export-excel="officeEnabled"
        :can-import-doors="canImportDoors"
        :issue-providers="issueProviders"
        :can-number-existing="canNumberExisting"
        :can-export-doors="doorsEnabled && doorsAvailability?.allowed"
        :exporting-excel="store.exporting"
        :can-create="canAdd"
        :can-open-allocations="canOpenAllocations"
        :numbering-disabled="store.isLoading"
        :can-view-audits="canViewAudits"
        :count="store.pagination.count"
        :project-label="activeProject?.name || project"
        :search-value="table.search.value"
        :checking="issueChecks.checking.value || issueChecks.connecting.value"
        :missing-providers="issueChecks.missingProviders.value"
        @connect="issueChecks.connect"
        :progress="issueChecks.progress.value"
        @import="upload.setActive(true)"
        @import-doors="doorsImport.setActive(true)"
        @export-excel="store.downloadExcel"
        @export-doors="doorsExport?.setActive(true)"
        @check-export-availability="exportAvailabilityRefresh++"
        @create="createDocument"
        @number-missing="bulkNumbering?.open()"
        @check="issueChecks.checkAll"
        @quality="qualityOpen = true"
        @settings="router.push({ name: 'compdocsSettings', query: { project } })"
        @filters="tableOptions?.open('filters')"
        @columns="tableOptions?.open('columns')"
        @search="table.updateCustomFilter('search', $event)"
      >
        <template #saved-views>
          <CompDocSavedViews :project="project" :table="table" />
          <n-button
            v-if="table.hasFilters.value"
            size="small"
            @click="table.applyView({ filters: {}, ordering: null })"
            >Clear filters and sort</n-button
          >
        </template>
      </CompDocTableToolbar>
      <n-card size="small" class="compdoc-grid" :content-style="{ padding: 0 }">
        <n-flex
          v-if="dashboardFilterLabel || qualitySelection.size"
          class="register-scope"
          align="center"
        >
          <n-tag v-if="dashboardFilterLabel" type="info">{{ dashboardFilterLabel }}</n-tag>
          <n-button v-if="dashboardFilterLabel" text size="small" @click="clearDashboardFilter"
            >Clear dashboard filter</n-button
          >
          <template v-if="qualitySelection.size">
            <n-tag>{{ t('Selected documents') }} · {{ qualitySelection.size }}</n-tag>
            <n-button text size="small" @click="qualitySelection.clear()">{{
              t('Clear selection')
            }}</n-button>
          </template>
        </n-flex>

        <n-data-table
          :bordered="false"
          :theme-overrides="{
            emptyPadding: '0',
            thColor: 'var(--compdoc-header-color)',
            thColorHover:
              'color-mix(in srgb, var(--compdoc-focus) 9%, var(--compdoc-header-color))',
            thColorSorting:
              'color-mix(in srgb, var(--compdoc-focus) 14%, var(--compdoc-header-color))',
            thButtonColorHover: 'color-mix(in srgb, var(--compdoc-focus) 16%, transparent)',
            tdColorHover: 'color-mix(in srgb, var(--compdoc-focus) 9%, var(--register-surface))'
          }"
          :loading="store.isLoading"
          remote
          size="small"
          max-height="max(320px, calc(100dvh - 425px))"
          :columns="displayColumns"
          :data="store.getCompdocs"
          :scroll-x="tableScrollX"
          :pagination="pagination"
          :row-key="table.rowKey"
          :row-props="rowProps"
          :filter-icon-popover-props="table.filterIconPopover"
          @update:filters="table.handleFilters"
          @update:sorter="table.handleSorter"
          @update:page="table.handlePage"
          @update:page-size="table.handlePageSize"
        >
          <template #empty>
            <CertificationEmptyState
              v-if="!store.isLoading"
              :description="
                Object.keys(table.filterDraft().filters).length ||
                Object.keys(dashboardFilters).length
                  ? t('No documents match the current filters')
                  : t('No documents yet')
              "
            />
          </template>
        </n-data-table>
      </n-card>
      <CompDocTableOptions ref="tableOptions" :table="table" :fields="store.fields" />
      <n-dropdown
        v-if="rowMenu"
        trigger="manual"
        placement="bottom-start"
        show
        :x="rowMenu.x"
        :y="rowMenu.y"
        :options="rowActions"
        :on-clickoutside="() => (rowMenu = undefined)"
        @update:show="!$event && (rowMenu = undefined)"
        @select="selectRowAction($event)"
      />
      <CompDocMailDraft v-if="mailTarget" :target="mailTarget" @close="mailTarget = undefined" />
      <n-text v-if="store.getCompdocs.length" depth="2" class="compdoc-table-hint">
        <n-icon :size="20"><Keyboard20Regular /></n-icon> Select a document name or press Enter or
        Space to open <span>·</span> Right-click or Shift + F10 for document actions
      </n-text>
    </section>

    <CompDocQuality
      v-if="qualityOpen"
      :can-export="officeEnabled"
      :project="project"
      :query="store.lastQuery"
      :selection="[...qualitySelection]"
      @close="qualityOpen = false"
      @open="router.push({ query: { ...route.query, document: $event, workspace: undefined } })"
    />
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
      :issue-providers="issueProviders"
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
      v-if="canImportExcel"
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
      v-if="doorsEnabled && doorsAvailability?.allowed"
      ref="doorsExport"
      :project="project"
      :available="doorsAvailability.available"
      :unavailable-reason="doorsAvailability.unavailable_reason"
      :lock-default="doorsAvailability.module_path_editable === false"
      :default-path="doorsAvailability.default_module_path"
    />
  </template>
</template>
