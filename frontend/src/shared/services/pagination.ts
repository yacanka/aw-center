import type { AxiosError } from 'axios'

export interface PaginationQuery {
  page?: number
  page_size?: number
  [key: string]: string | number | boolean | Array<string | number> | null | undefined
}

export interface PaginationMeta {
  count: number
  next: string | null
  previous: string | null
}

export interface PaginatedResponse<T> extends PaginationMeta {
  results: T[]
}

export function clampPage(page: number, count: number, pageSize: number): number {
  return Math.max(1, Math.min(page, Math.ceil(count / pageSize)))
}

/** DRF uses NOT_FOUND for both invalid pages and missing resources. */
export function isInvalidPage(error: unknown): boolean {
  const response = (error as AxiosError<{ code?: string; detail?: string }> | null)?.response
  return (
    response?.status === 404 &&
    response.data?.code === 'NOT_FOUND' &&
    response.data.detail === 'Invalid page.'
  )
}

/**
 * Publish only a complete catalog. DRF links are continuation markers, never
 * request URLs. The caller retains its original endpoint, filters and scope.
 */
export async function fetchAllPages<T>(
  fetchPage: (page: number) => Promise<unknown>,
  current: () => boolean = () => true
): Promise<T[]> {
  const items: T[] = []
  const links = new Set<string>()
  for (let page = 1; current(); page++) {
    const data = await fetchPage(page)
    if (!current()) break
    if (!isPaginatedResponse<T>(data)) throw new Error('Invalid catalog page.')
    const { results, count, next } = data
    items.push(...results)
    if (next === null && items.length === count) return items
    if (!next || links.has(next) || !results.length || items.length >= count) {
      throw new Error('Incomplete catalog. Reload and try again.')
    }
    links.add(next)
  }
  throw new DOMException('Catalog loading cancelled.', 'AbortError')
}

/** Returns true when a payload follows the DRF pagination contract. */
export function isPaginatedResponse<T>(payload: unknown): payload is PaginatedResponse<T> {
  if (!payload || typeof payload !== 'object') return false

  const candidate = payload as Partial<PaginatedResponse<T>>
  return (
    typeof candidate.count === 'number' &&
    Number.isSafeInteger(candidate.count) &&
    candidate.count >= 0 &&
    (candidate.next === null || typeof candidate.next === 'string') &&
    (candidate.previous === null || typeof candidate.previous === 'string') &&
    Array.isArray(candidate.results)
  )
}

/** Extract results only from the canonical pagination contract. */
export function getPaginatedResults<T>(payload: unknown): T[] {
  if (isPaginatedResponse<T>(payload)) return payload.results
  return []
}

/** Extracts pagination metadata from DRF responses for remote tables. */
export function getPaginationMeta<T>(payload: unknown): PaginationMeta | null {
  if (!isPaginatedResponse<T>(payload)) return null

  return {
    count: payload.count,
    next: payload.next,
    previous: payload.previous
  }
}

/** Removes empty filters before sending query parameters to the API. */
export function compactPaginationQuery(query: PaginationQuery): PaginationQuery {
  return Object.fromEntries(
    Object.entries(query).filter(
      ([, value]) =>
        value !== null &&
        value !== undefined &&
        value !== '' &&
        (!Array.isArray(value) || value.length)
    )
  )
}
