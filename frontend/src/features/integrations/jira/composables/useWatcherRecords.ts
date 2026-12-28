import { useJiraConnectionNavigation } from './useJiraConnectionNavigation'
import { showErrorMessage } from '@/shared/services/notify'
import { useDebouncedSearch } from '@/shared/composables/useDebouncedSearch'
import { computed, onScopeDispose, ref } from 'vue'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import type { PaginationMeta } from '@/shared/services/pagination'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import type { IJiraTrackedIssue } from '../models/records'
import { fetchJiraTrackedIssues } from '../api/jiraRecords'
import { deleteWatcherRecord, importWatcherIssue } from '../api/watcher'
import { useWatcherStatus } from './useWatcherStatus'

/** Server-side filtering, pagination and record mutations for one Watcher screen. */
export function useWatcherRecords() {
  const { reconnectJira } = useJiraConnectionNavigation()
  const records = ref<IJiraTrackedIssue[]>([])
  const loading = ref(false)
  const pageMeta = ref<PaginationMeta>({ count: 0, next: null, previous: null })
  const page = ref(1)
  const pageSize = ref(12)
  const selectedRecord = ref<IJiraTrackedIssue | null>(null)
  const status = useWatcherStatus(records, selectedRecord)
  const request = useLatestRequest()
  let pendingRead: AbortController | undefined
  onScopeDispose(() => pendingRead?.abort())
  const filters = ref<Record<string, unknown>>({})
  const issueFilter = computed({
    get: () => String(filters.value.issue || ''),
    set: (value: string) => {
      filters.value.issue = value
    }
  })
  const titleFilter = computed({
    get: () => String(filters.value.title || ''),
    set: (value: string) => {
      filters.value.title = value
    }
  })
  const listError = ref<ErrorFeedback>('')
  const importVisible = ref(false)
  const issueReference = ref('')
  const mutationBusy = ref(false)
  const mutationError = ref<ErrorFeedback>('')
  const hasFilters = computed(() => Boolean(issueFilter.value || titleFilter.value))
  const showListTools = computed(() => records.value.length > 0 || hasFilters.value)

  const cancelSearch = useDebouncedSearch([issueFilter, titleFilter], () => void fetchDcc(), {
    invalidate() {
      pendingRead?.abort()
      request.invalidate()
      loading.value = false
      page.value = 1
    }
  })

  function clearFilters(): void {
    issueFilter.value = ''
    titleFilter.value = ''
    applyFilters()
  }
  async function fetchDcc(): Promise<void> {
    cancelSearch()
    if (request.isDisposed()) return
    const current = request.begin()
    pendingRead?.abort()
    pendingRead = new AbortController()
    loading.value = true
    listError.value = ''
    try {
      const result = await fetchJiraTrackedIssues(
        {
          page: page.value,
          page_size: pageSize.value,
          issue: issueFilter.value.trim(),
          title: titleFilter.value.trim()
        },
        pendingRead.signal
      )
      if (!current()) return
      status.reconcileRecords(result.results)
      records.value = result.results
      pageMeta.value = result.pagination
    } catch (error) {
      if (!current()) return
      records.value = []
      pageMeta.value = { count: 0, next: null, previous: null }
      listError.value = formatApiErrorFeedback(error)
    } finally {
      if (current()) loading.value = false
    }
  }
  function applyFilters(): void {
    page.value = 1
    void fetchDcc()
  }
  function handlePageUpdate(value: number): void {
    page.value = value
    void fetchDcc()
  }
  function handlePageSizeUpdate(value: number): void {
    pageSize.value = value
    applyFilters()
  }
  function openImport(): void {
    issueReference.value = ''
    mutationError.value = ''
    importVisible.value = true
  }
  async function addIssue(): Promise<void> {
    if (!issueReference.value.trim() || mutationBusy.value) return
    mutationBusy.value = true
    mutationError.value = ''
    try {
      const record = await importWatcherIssue(issueReference.value.trim())
      if (request.isDisposed()) return
      importVisible.value = false
      issueFilter.value = ''
      titleFilter.value = ''
      page.value = 1
      await fetchDcc()
      await status.syncRow(record)
      if (request.isDisposed()) return
      window.$message.success(`${record.issue} added to Watcher.`)
    } catch (error) {
      if (request.isDisposed()) return
      mutationError.value = formatApiErrorFeedback(error)
      if (importVisible.value) void reconnectJira(error)
    } finally {
      mutationBusy.value = false
    }
  }
  function remove(row: IJiraTrackedIssue): void {
    window.$dialog.warning({
      title: 'Remove from Watcher',
      content: `Remove ${row.issue} from your tracked records? The JIRA issue remains available.`,
      positiveText: 'Remove',
      negativeText: 'Cancel',
      onPositiveClick: async () => {
        try {
          await deleteWatcherRecord(row)
          if (request.isDisposed()) return
          status.clearStatus(row.id)
          if (records.value.length === 1 && page.value > 1) page.value--
          await fetchDcc()
        } catch (error) {
          if (!request.isDisposed()) showErrorMessage(formatApiErrorFeedback(error))
          return false
        }
      }
    })
  }
  function updateFilter(key: string, value: unknown): void {
    filters.value[key] = value
  }

  return {
    ...status,
    records,
    pageMeta,
    loading,
    page,
    pageSize,
    selectedRecord,
    filters,
    issueFilter,
    titleFilter,
    listError,
    importVisible,
    issueReference,
    mutationBusy,
    mutationError,
    hasFilters,
    showListTools,
    clearFilters,
    fetchDcc,
    handlePageUpdate,
    handlePageSizeUpdate,
    openImport,
    addIssue,
    remove,
    updateFilter
  }
}
