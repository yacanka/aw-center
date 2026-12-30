import { fetchAllPages } from '@/shared/services/pagination'
import { mapWithConcurrencyLimit } from '@/shared/utils/concurrency'
import { fetchJiraTrackedIssues } from '../api/jiraRecords'
import { fetchWatcherStatus, type WatcherStatus } from '../api/watcher'
import type { IJiraTrackedIssue } from '../models/records'
import { readStatusBatch, statusBatches } from './watcherStatusBatches'

const DISCOVERY_CONCURRENCY = 3

/** Share reads only within the current settings dialog and until explicit reload. */
export function useWatcherComponentDiscovery(
  onRecordSynced: (id: string, status: WatcherStatus) => void
) {
  const statuses = new Map<string, Promise<WatcherStatus>>()

  function readStatus(id: string): Promise<WatcherStatus> {
    const cached = statuses.get(id)
    if (cached) return cached
    const pending = fetchWatcherStatus(id)
      .then((status) => {
        // The server can advance the record version even after the dialog closes.
        onRecordSynced(id, status)
        return status
      })
      .catch((error) => {
        if (statuses.get(id) === pending) statuses.delete(id)
        throw error
      })
    statuses.set(id, pending)
    return pending
  }

  async function discover(current: () => boolean) {
    statuses.clear()
    const rows = await fetchAllPages<IJiraTrackedIssue>(async (page) => {
      const { results, pagination } = await fetchJiraTrackedIssues({ page, page_size: 100 })
      return { results, ...pagination }
    }, current)
    const records = [...new Map(rows.map((row) => [row.id, row])).values()]
    const unknown = records.filter((row) => row.components == null)
    let unresolved = 0
    await mapWithConcurrencyLimit(statusBatches(unknown), DISCOVERY_CONCURRENCY, async (batch) => {
      if (!current()) return
      let results
      try {
        results = await readStatusBatch(batch.map((row) => row.id))
      } catch {
        // Missing components must stay unknown, distinct from a confirmed empty list.
        unresolved += batch.length
        return
      }
      for (const [index, result] of results.entries()) {
        if ('error' in result) {
          unresolved++
          continue
        }
        // Preserve parent metadata even when settings closed during the request.
        onRecordSynced(result.id, result.status)
        if (current()) {
          statuses.set(result.id, Promise.resolve(result.status))
          batch[index].components = result.status.components ?? []
        }
      }
    })
    return { records, unresolved }
  }

  return { discover, readStatus }
}
