import { fetchWatcherStatus, fetchWatcherStatuses, type WatcherStatusResult } from '../api/watcher'
import type { IJiraTrackedIssue } from '../models/records'

const BATCH_SIZE = 25

/** Settings can span several projects. A single status request may not. */
export function statusBatches(rows: IJiraTrackedIssue[]) {
  const projects = new Map<string, IJiraTrackedIssue[]>()
  const batches: IJiraTrackedIssue[][] = []
  for (const row of rows) {
    const project = row.project_slugs[0]
    let batch = projects.get(project)
    if (!batch || batch.length === BATCH_SIZE) {
      batch = []
      batches.push(batch)
      projects.set(project, batch)
    }
    batch.push(row)
  }
  return batches
}

export async function readStatusBatch(
  ids: string[],
  signal?: AbortSignal
): Promise<WatcherStatusResult[]> {
  if (ids.length === 1) return [{ id: ids[0], status: await fetchWatcherStatus(ids[0], signal) }]
  return fetchWatcherStatuses(ids, signal)
}
