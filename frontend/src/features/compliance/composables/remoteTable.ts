import { computed, onUnmounted, ref, watch, type Ref } from 'vue'
import type { DataTableColumns, DataTableSortState, PaginationInfo, PopoverProps } from 'naive-ui'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import type { CompdocController } from '@/features/compliance/composables/compdocController'
import { buildCompdocTableQuery } from '@/features/compliance/composables/table'
import { useCompdocColumnSettings } from '@/features/compliance/composables/columnSettings'

interface RemoteTableDependencies {
  project: Ref<string>
  canView: Ref<boolean>
  columnOverrides: Ref<DataTableColumns<ICompDoc>>
  initialFilters?: Ref<Record<string, unknown>>
  dashboardFilters?: Ref<Record<string, string>>
  store: CompdocController
}

const filterIconPopover: PopoverProps = {
  trigger: 'click',
  duration: 250,
  displayDirective: 'show'
}

/** Coordinate remote pagination, filters, sorting, and server-owned columns. */
export function useCompdocRemoteTable(dependencies: RemoteTableDependencies) {
  const store = dependencies.store
  const page = ref(1)
  const pageSize = ref(readPageSize())
  const ordering = ref<string | null>(null)
  const filters = ref<Record<string, unknown>>({})
  const columns = ref<DataTableColumns<ICompDoc>>([])
  const pagination = computed<Partial<PaginationInfo>>(() => ({
    page: page.value,
    pageSize: pageSize.value,
    itemCount: store.pagination.count,
    showSizePicker: true,
    pageSizes: [8, 25, 50, 100]
  }))
  const fetchRows = () => {
    if (!dependencies.canView.value) return Promise.resolve()
    const query = buildCompdocTableQuery(
      filters.value,
      { page: page.value, pageSize: pageSize.value },
      ordering.value
    )
    return store
      .fetchCompdocs({ ...query, ...dependencies.dashboardFilters?.value })
      .catch(() => undefined)
  }
  const onFilter = (key: string, value: unknown) => updateCustomFilter(key, value)
  const onClean = (key: string) => updateCustomFilter(key, null)
  const settings = useCompdocColumnSettings({
    project: dependencies.project,
    schemaVersion: computed(() => store.fieldsSchemaVersion),
    fields: computed(() => store.fields),
    columnOverrides: dependencies.columnOverrides,
    currentColumns: columns,
    ordering,
    filterValue: filters,
    optionSources: () => ({
      panels: [...new Set(store.getPanels.map((panel) => panel.name))]
        .sort((left, right) => left.localeCompare(right))
        .map((name) => ({ label: name, value: name })),
      atas: store.getAtaOptions
    }),
    onFilter,
    onClean
  })

  watch([() => store.panels, () => store.getAtaOptions], () => {
    if (settings.state.list.length) settings.refresh()
  })

  function updateCustomFilter(key: string, value: unknown) {
    filters.value[key] = value
    page.value = 1
    void fetchRows()
  }

  function replaceQuickFilters(values: Record<string, unknown>) {
    delete filters.value.archived
    Object.assign(filters.value, values)
    page.value = 1
    void fetchRows()
  }

  async function initialize(project: string, hasViewPermission: boolean) {
    if (store.projectName !== project) clearColumns()
    store.setProjectName(project)
    resetQueryState()
    if (!hasViewPermission) return clearTable()
    const scope = store.scopeVersion
    await Promise.allSettled([store.fetchCompDocFields(), store.fetchReferencePanels()])
    if (store.scopeVersion !== scope || !dependencies.canView.value) return
    if (store.fields.length) {
      settings.load()
      settings.apply()
    } else columns.value = []
    await fetchRows()
  }

  function resetQueryState() {
    page.value = 1
    ordering.value = null
    filters.value = { ...(dependencies.initialFilters?.value || {}) }
  }

  function clearTable() {
    store.clearList()
    clearColumns()
  }

  function clearColumns() {
    settings.state.list = []
    columns.value = []
  }

  function handleFilters(updated: Record<string, unknown>) {
    store.fields
      .filter((field) => ['select', 'boolean'].includes(field.filter_kind))
      .forEach((field) => delete filters.value[field.key])
    Object.entries(updated).forEach(([key, value]) => {
      if (value !== null && value !== undefined) filters.value[key] = value
    })
    settings.refresh()
    page.value = 1
    void fetchRows()
  }

  function handleSorter(sorter: DataTableSortState | DataTableSortState[] | null) {
    const selected = Array.isArray(sorter) ? sorter[0] : sorter
    ordering.value = selected?.order
      ? `${selected.order === 'descend' ? '-' : ''}${String(selected.columnKey)}`
      : null
    page.value = 1
    settings.refresh()
    void fetchRows()
  }

  function handlePage(newPage: number) {
    page.value = newPage
    void fetchRows()
  }

  function handlePageSize(newSize: number) {
    pageSize.value = Math.min(200, Math.max(1, newSize))
    page.value = 1
    localStorage.setItem('compdocs>page_size', String(pageSize.value))
    void fetchRows()
  }

  watch(
    [
      dependencies.project,
      dependencies.canView,
      () => JSON.stringify(dependencies.dashboardFilters?.value)
    ],
    ([project, canView], [previousProject, previousAccess]) => {
      if (project !== previousProject || canView !== previousAccess) {
        void initialize(project, canView)
      } else {
        page.value = 1
        void fetchRows()
      }
    },
    { immediate: true }
  )
  onUnmounted(() => store.clearList())

  return {
    columns,
    snapshotView: () => ({
      filters: JSON.parse(JSON.stringify(filters.value)),
      ordering: ordering.value
    }),
    applyView: (view: { filters: Record<string, unknown>; ordering: string | null }) => {
      filters.value = { ...view.filters }
      ordering.value = view.ordering
      page.value = 1
      settings.refresh()
      void fetchRows()
    },
    search: computed(() => String(filters.value.search || '')),
    quickFilter: computed(() => (filters.value.archived === 'true' ? 'archived' : null)),
    pagination,
    pageSize,
    filterIconPopover,
    settings,
    initialize,
    handleFilters,
    handleSorter,
    handlePage,
    handlePageSize,
    replaceQuickFilters,
    updateCustomFilter,
    rowKey: (row: ICompDoc) => row.id || ''
  }
}

function readPageSize() {
  const saved = Number(localStorage.getItem('compdocs>page_size')) || 8
  return Math.min(200, Math.max(1, saved))
}
