import type { ManagementReport, ReportListItem } from '../models/managementReports'

/** Validate a single project against server-authorized options. */
export function normalizeReportScope(selected: string | null, authorized: string[]): string {
  if (!selected || typeof selected !== 'string') throw new Error('Select one project.')
  if (!authorized.includes(selected)) throw new Error('Select an authorized project.')
  return selected
}

export function formatReportDelta(value: number | null, percentage = false): string {
  if (value === null) return '—'
  return `${value > 0 ? '+' : ''}${value}${percentage ? ' pp' : ''}`
}

/** Client-side selection aid; the server remains authoritative for compatibility and access. */
export function compatibleBaselines(
  reports: ReportListItem[],
  current: Pick<ManagementReport, 'id' | 'captured_at' | 'schema_version' | 'project_slugs'>
): ReportListItem[] {
  if (current.project_slugs.length !== 1) return []
  return reports.filter(
    (report) =>
      report.id !== current.id &&
      report.schema_version === current.schema_version &&
      report.project_slugs.length === 1 &&
      report.project_slugs[0] === current.project_slugs[0] &&
      Date.parse(report.captured_at) < Date.parse(current.captured_at)
  )
}

/** A shared generation gate prevents stale responses from changing the selected report. */
export function createReportRequestGuard() {
  let controller: AbortController | null = null
  let generation = 0
  function cancel() {
    generation += 1
    controller?.abort()
  }
  return {
    cancel,
    begin() {
      cancel()
      controller = new AbortController()
      const active = generation
      return { signal: controller.signal, isCurrent: () => active === generation }
    }
  }
}
