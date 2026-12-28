import { computed, onUnmounted, ref, watch, type Ref } from 'vue'
import type { DataTableColumns, DataTableSortState, PaginationInfo, PopoverProps } from 'naive-ui'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import type { CompdocController } from '@/features/compliance/composables/compdocController'
import { buildCompdocTableQuery } from '@/features/compliance/composables/table'
import { useCompdocColumnSettings } from '@/features/compliance/composables/columnSettings'

import { viewPreferences } from '@/shared/utils/viewPreferences'
import { tableView } from './tablePreferences'

interface RemoteTableDependencies {
  userId?: number
  project: Ref<string>
  canView: Ref<boolean>
  columnOverrides: Ref<DataTableColumns<ICompDoc>>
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
  const pageSize = ref(8)
  const preferences = () =>
    viewPreferences(dependencies.userId, 'compdocs-table', dependencies.project.value)
  const fromRoute = () => Object.keys(dependencies.dashboardFilters?.value ?? {}).length > 0
  function validatedView(data: Record<string, unknown>) {
    return tableView(data, store.fields, {
      panels: store.getPanels.map((panel) => panel.name),
      atas: store.getAtaOptions.map((ata) => ata.value)
    })
  }
  const ordering = ref<string | null>(null)
  const filters = ref<Record<string, unknown>>({})
  const columns = ref<DataTableColumns<ICompDoc>>([])
  const pagination = computed<Partial<PaginationInfo>>(() => ({
    page: store.lastQuery.page ?? 1,
    pageSize: pageSize.value,
    itemCount: store.pagination.count,
    showSizePicker: false
  }))
  const fetchRows = (page = 1) => {
    if (!dependencies.canView.value) return Promise.resolve()
    if (!fromRoute() && store.fields.length) {
      preferences().save(validatedView({ filters: filters.value, ordering: ordering.value }))
    }
    const query = buildCompdocTableQuery(
      filters.value,
      { page, pageSize: pageSize.value },
      ordering.value
    )
    return store
      .fetchCompdocs({ ...query, ...dependencies.dashboardFilters?.value })
      .catch(() => undefined)
  }
  const onFilter = (key: string, value: unknown) => updateCustomFilter(key, value)
  const onClean = (key: string) => updateCustomFilter(key, null)
  const optionSources = () => ({
    panels: [...new Set(store.getPanels.map((panel) => panel.name))]
      .sort((left, right) => left.localeCompare(right))
      .map((name) => ({ label: name, value: name })),
    atas: store.getAtaOptions
  })
  const settings = useCompdocColumnSettings({
    project: computed(() =>
      dependencies.userId
        ? `${dependencies.userId}>${dependencies.project.value}`
        : dependencies.project.value
    ),
    schemaVersion: computed(() => store.fieldsSchemaVersion),
    fields: computed(() => store.fields),
    columnOverrides: dependencies.columnOverrides,
    currentColumns: columns,
    ordering,
    filterValue: filters,
    optionSources,
    onFilter,
    onClean
  })

  watch([() => store.panels, () => store.getAtaOptions], () => {
    if (settings.state.list.length) settings.refresh()
  })

  function updateCustomFilter(key: string, value: unknown) {
    filters.value[key] = value
    void fetchRows()
  }

  async function initialize(project: string, hasViewPermission: boolean) {
    if (store.projectName !== project) clearColumns()
    store.setProjectName(project)
    resetQueryState()
    if (!hasViewPermission) return clearTable()
    const savedSize = viewPreferences(dependencies.userId, 'compdocs-size', project).read().size
    pageSize.value =
      typeof savedSize === 'number' &&
      Number.isInteger(savedSize) &&
      savedSize >= 1 &&
      savedSize <= 200
        ? savedSize
        : 8
    const scope = store.scopeVersion
    await Promise.allSettled([store.fetchCompDocFields(), store.fetchReferencePanels()])
    if (store.scopeVersion !== scope || !dependencies.canView.value) return
    if (store.fields.length) {
      if (!fromRoute()) {
        const restored = validatedView(preferences().read())
        filters.value = restored.filters
        ordering.value = restored.ordering
      }
      settings.load()
      settings.refresh()
    } else columns.value = []
    await fetchRows()
  }

  function resetQueryState() {
    ordering.value = null
    filters.value = {}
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
      .filter(
        (field) =>
          ['select', 'boolean'].includes(field.filter_kind) &&
          settings.state.list.some((column) => column.key === field.key && column.filter)
      )
      .forEach((field) => delete filters.value[field.key])
    Object.entries(updated).forEach(([key, value]) => {
      if (value !== null && value !== undefined) filters.value[key] = value
    })
    settings.refresh()
    void fetchRows()
  }

  function handleSorter(sorter: DataTableSortState | DataTableSortState[] | null) {
    const selected = Array.isArray(sorter) ? sorter[0] : sorter
    ordering.value = selected?.order
      ? `${selected.order === 'descend' ? '-' : ''}${String(selected.columnKey)}`
      : null
    settings.refresh()
    void fetchRows()
  }

  function handlePage(newPage: number) {
    void fetchRows(newPage)
  }

  function handlePageSize(newSize: number) {
    pageSize.value = Math.min(200, Math.max(1, newSize))
    viewPreferences(dependencies.userId, 'compdocs-size', dependencies.project.value).save({
      size: pageSize.value
    })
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
        void fetchRows()
      }
    },
    { immediate: true }
  )
  onUnmounted(() => store.clearList())

  return {
    columns,
    hasFilters: computed(
      () =>
        Boolean(ordering.value) ||
        Object.values(filters.value).some((value) =>
          Array.isArray(value) ? value.length : value != null && value !== ''
        )
    ),
    // Live text filters are intentionally excluded from persisted views.
    filterDraft: () => ({ filters: { ...filters.value }, ordering: ordering.value }),
    optionSources,
    applyFilters: (values: Record<string, unknown>, order: string | null) => {
      filters.value = { ...values, search: filters.value.search }
      ordering.value = order
      settings.refresh()
      void fetchRows()
    },
    snapshotView: () => ({
      filters: validatedView({ filters: filters.value }).filters,
      ordering: ordering.value
    }),
    applyView: (view: { filters: Record<string, unknown>; ordering: string | null }) => {
      const current = validatedView(view)
      filters.value = current.filters
      ordering.value = current.ordering
      settings.refresh()
      void fetchRows()
    },
    search: computed(() => String(filters.value.search || '')),
    pagination,
    pageSize,
    filterIconPopover,
    settings,
    initialize,
    handleFilters,
    handleSorter,
    handlePage,
    handlePageSize,
    updateCustomFilter,
    rowKey: (row: ICompDoc) => row.id || ''
  }
}
