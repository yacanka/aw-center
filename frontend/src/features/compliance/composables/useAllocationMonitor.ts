import { ref } from 'vue'
import { isActiveJobStatus } from '@/features/jobs/api/jobs'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { usePolling } from '@/shared/composables/usePolling'
import { fetchCoverPageAllocation, type CoverPageAllocation } from '../api/compdocNumbering'

export interface AllocationState {
  allocation: CoverPageAllocation | null
  error: ErrorFeedback
}

interface MonitorOptions<Row extends AllocationState> {
  project: () => string
  enabled: () => boolean
  rows: () => readonly Row[]
  accept: (row: Row, allocation: CoverPageAllocation) => void
  onError?: (message: ErrorFeedback) => void
  intervalMs: number
}

export function isAllocationActive(allocation: CoverPageAllocation | null) {
  return allocation?.status !== 'completed' && isActiveJobStatus(allocation?.job?.status)
}

function shouldPoll(row: AllocationState) {
  return !row.error && isAllocationActive(row.allocation)
}

/** Poll active allocations in sequence. Manual refresh also checks failed or uncertain reads. */
export function useAllocationMonitor<Row extends AllocationState>(options: MonitorOptions<Row>) {
  const reads = useLatestRequest()
  const refreshing = ref(false)
  const polling = usePolling(() => refresh(true), options.intervalMs)

  function stop() {
    reads.invalidate()
    polling.stop()
    refreshing.value = false
  }

  function schedule() {
    polling.schedule(!refreshing.value && options.enabled() && options.rows().some(shouldPoll))
  }

  async function refresh(automatic: boolean) {
    if (reads.isDisposed() || refreshing.value || !options.enabled()) return
    polling.stop()
    const current = reads.begin()
    const project = options.project()
    const isCurrent = () => current() && options.enabled() && project === options.project()
    refreshing.value = true
    try {
      for (const row of options.rows()) {
        if (!isCurrent()) break
        if (!row.allocation || row.allocation.status === 'completed') continue
        if (automatic && !shouldPoll(row)) continue
        await refreshRow(row, project, row.allocation.id, isCurrent)
      }
    } finally {
      if (current()) {
        refreshing.value = false
        schedule()
      }
    }
  }

  async function refreshRow(row: Row, project: string, id: string, isCurrent: () => boolean) {
    try {
      const result = await fetchCoverPageAllocation(project, id)
      if (!isCurrent() || row.allocation?.id !== id) return
      row.error = ''
      options.accept(row, result)
    } catch (cause) {
      if (!isCurrent() || row.allocation?.id !== id) return
      row.error = formatApiErrorFeedback(cause)
      options.onError?.(row.error)
    }
  }

  return { refreshing, stop, schedule, refresh: () => refresh(false) }
}
