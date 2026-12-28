import { compdocCollectionPath } from '@/shared/api/apiPaths'
import { apiClient } from '@/shared/api/http'
import { compactPaginationQuery, type PaginationQuery } from '@/shared/services/pagination'
import type { QualityReport } from '../models/qualityRules'

export type QualityScope =
  | { scope: 'project' }
  | { scope: 'filtered'; filters: Record<string, string | string[]> }
  | { scope: 'selected'; ids: string[] }

/** Reuse the register's server filters across all pages, including the empty CAT slice. */
export function qualityFilters(query: PaginationQuery): Record<string, string | string[]> {
  const filters = compactPaginationQuery(query)
  if (query.dashboard_cat === '') filters.dashboard_cat = ''
  return Object.fromEntries(
    Object.entries(filters)
      .filter(([key]) => !['page', 'page_size', 'ordering'].includes(key))
      .map(([key, value]) => [key, Array.isArray(value) ? value.map(String) : String(value)])
  )
}

export async function checkQuality(project: string, scope: QualityScope, signal: AbortSignal) {
  const { data } = await apiClient.post<QualityReport>(
    `${compdocCollectionPath(project)}quality/check/`,
    scope,
    { signal }
  )
  return data
}

export async function exportQuality(project: string, scope: QualityScope, signal: AbortSignal) {
  const { data } = await apiClient.post<Blob>(
    `${compdocCollectionPath(project)}quality/export/`,
    scope,
    { signal, responseType: 'blob' }
  )
  return data
}
