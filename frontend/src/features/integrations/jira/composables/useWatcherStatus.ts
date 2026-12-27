import { isJiraConnectionError, useJiraConnectionNavigation } from './useJiraConnectionNavigation'
import { computed, onScopeDispose, ref, type Ref } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import type { IJiraTrackedIssue } from '../models/records'
import { fetchWatcherStatus, type WatcherStatus } from '../api/watcher'

// Django emits microseconds. Date.parse alone would tie two reads within a millisecond.
function checkedMicros(value: string): number {
  const millis = Date.parse(value)
  if (!Number.isFinite(millis)) return -Infinity
  const fraction = value.match(/\.(\d+)/)?.[1] ?? ''
  return millis * 1000 + Number(fraction.padEnd(6, '0').slice(3, 6))
}

function updateMetadata(record: IJiraTrackedIssue, status: WatcherStatus) {
  record.title = status.title
  record.version = status.record_version
  record.components = status.components
}

/** Keep table and drawer versions consistent across status, settings and list requests. */
export function useWatcherStatus(
  records: Ref<IJiraTrackedIssue[]>,
  selectedRecord: Ref<IJiraTrackedIssue | null>
) {
  const { reconnectJira } = useJiraConnectionNavigation()
  const statuses = ref<Record<string, WatcherStatus>>({})
  const statusErrors = ref<Record<string, ErrorFeedback>>({})
  const syncingIds = ref<string[]>([])
  const syncing = ref(false)
  const checkedCount = computed(() => records.value.filter((row) => statuses.value[row.id]).length)
  const syncFinished = ref(0)
  const syncTotal = ref(0)

  let disposed = false
  onScopeDispose(() => {
    disposed = true
  })

  function reconcileRecords(rows: IJiraTrackedIssue[]) {
    // Status requests can finish after the list was read on the server.
    for (const record of rows) {
      const status = statuses.value[record.id]
      const selected = selectedRecord.value?.id === record.id ? selectedRecord.value : null
      if (selected && selected.version > record.version) Object.assign(record, selected)
      if (status && status.record_version > record.version) updateMetadata(record, status)
      if (status && status.record_version < record.version) clearStatus(record.id)
      if (selected) selectedRecord.value = record
    }
  }

  function clearStatus(id: string) {
    delete statuses.value[id]
    delete statusErrors.value[id]
  }

  function applyStatus(id: string, status: WatcherStatus): void {
    if (disposed) return
    const current = records.value.find((record) => record.id === id)
    const selected = selectedRecord.value?.id === id ? selectedRecord.value : null
    const cached = statuses.value[id]
    const latestVersion = Math.max(
      current?.version ?? 0,
      selected?.version ?? 0,
      cached?.record_version ?? 0
    )
    if (status.record_version < latestVersion) return
    // Status-only JIRA changes do not increment the tracked record version.
    if (
      cached?.record_version === status.record_version &&
      checkedMicros(status.checked_at) < checkedMicros(cached.checked_at)
    )
      return
    statuses.value[id] = status
    delete statusErrors.value[id]
    for (const record of [current, selected]) {
      if (record) updateMetadata(record, status)
    }
  }
  async function syncRow(row: IJiraTrackedIssue) {
    if (disposed || syncingIds.value.includes(row.id)) return
    syncingIds.value.push(row.id)
    const previous = statuses.value[row.id]
    delete statusErrors.value[row.id]
    try {
      const status = await fetchWatcherStatus(row.id)
      applyStatus(row.id, status)
    } catch (error) {
      if (!disposed && statuses.value[row.id] === previous) {
        clearStatus(row.id)
        statusErrors.value[row.id] = formatApiErrorFeedback(error)
        if (isJiraConnectionError(error)) {
          await reconnectJira(error)
          return false
        }
      }
    } finally {
      syncingIds.value = syncingIds.value.filter((id) => id !== row.id)
    }
  }
  async function syncPage(): Promise<void> {
    if (syncing.value) return
    syncing.value = true
    const rows = [...records.value]
    syncFinished.value = 0
    syncTotal.value = rows.length
    try {
      for (const row of rows) {
        if (disposed) break
        if ((await syncRow(row)) === false) break
        syncFinished.value++
      }
    } finally {
      syncing.value = false
    }
  }

  return {
    statuses,
    statusErrors,
    syncingIds,
    syncing,
    checkedCount,
    syncFinished,
    syncTotal,
    reconcileRecords,
    clearStatus,
    applyStatus,
    syncRow,
    syncPage
  }
}
