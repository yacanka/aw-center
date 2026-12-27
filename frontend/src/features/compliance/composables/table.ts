import type { ICompDoc } from '@/features/compliance/models/compdocs'

export type CompdocFilterValue = Record<string, unknown>

export interface CompdocPaginationState {
  page: number
  pageSize: number
}

export interface IssueCheckResult {
  success: boolean
}

const DATE_OPERATOR_LOOKUPS: Record<string, string> = {
  '==': '',
  '!=': '__not',
  '>': '__gt',
  '>=': '__gte',
  '<': '__lt',
  '<=': '__lte'
}

/** Build the backend query for the remote compliance document table. */
export function buildCompdocTableQuery(
  filters: CompdocFilterValue,
  pagination: CompdocPaginationState,
  ordering: string | null = null
) {
  return {
    ...serializeCompdocFilters(filters),
    page: pagination.page,
    page_size: pagination.pageSize,
    ordering
  }
}

/** Serialize UI filter state into the validated backend query contract. */
export function serializeCompdocFilters(filters: CompdocFilterValue) {
  return Object.fromEntries(
    Object.entries(filters).flatMap(([key, value]) => serializeFilter(key, value))
  )
}

/** Check a shared cover or document just once for the visible page. */
export function collectUniqueTechDocumentNumbers(rows: ICompDoc[]) {
  return [
    ...new Set(
      rows
        .flatMap((row) => [row.document_no, row.cover_page_no])
        .map((value) => value?.trim())
        .filter(Boolean)
    )
  ]
}

function serializeFilter(key: string, value: unknown): [string, string | boolean | unknown[]][] {
  if (value === null || value === undefined || value === '') return []
  if (Array.isArray(value)) {
    const queryKey =
      key === 'panel' && value.every((item) => typeof item === 'string') ? 'panel_name' : key
    return value.length ? [[queryKey, value]] : []
  }
  if (isDateFilter(value)) {
    const lookup = DATE_OPERATOR_LOOKUPS[value.type]
    const date = toIsoDate(value.date)
    return lookup === undefined || !date ? [] : [[`${key}${lookup}`, date]]
  }
  if (typeof value === 'string' || typeof value === 'boolean') return [[key, value]]
  return []
}

function isDateFilter(value: unknown): value is { date: string; type: string } {
  if (!value || typeof value !== 'object') return false
  const candidate = value as { date?: unknown; type?: unknown }
  return typeof candidate.date === 'string' && typeof candidate.type === 'string'
}

function toIsoDate(value: string) {
  const european = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(value)
  if (european) return `${european[3]}-${european[2]}-${european[1]}`
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null
}
