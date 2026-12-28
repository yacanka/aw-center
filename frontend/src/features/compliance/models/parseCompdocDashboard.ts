import type {
  CertificationTargets,
  CompDocDashboardSummary,
  DashboardAnalytics,
  DashboardRiskPage,
  DashboardRiskPriority,
  PresentationData
} from './compdocDashboard'

export function parseCompdocDashboard(value: unknown): CompDocDashboardSummary {
  if (
    !isRecord(value) ||
    !isText(value.project) ||
    (value.certification_targets !== undefined &&
      !isCertificationTargets(value.certification_targets)) ||
    !isText(value.generated_at) ||
    !Number.isFinite(Date.parse(value.generated_at)) ||
    !Array.isArray(value.panels) ||
    !value.panels.every(isPanel) ||
    !Array.isArray(value.panel_groups) ||
    !value.panel_groups.every(isPanel) ||
    !isOptionalBreakdown(value.cover_page_groups, 'cover_page_no', 32) ||
    !isOptionalBreakdown(value.unassigned_ata_groups, 'ata', 128) ||
    !isAnalytics(value)
  ) {
    throw new Error('The compliance dashboard response is invalid.')
  }
  return {
    ...value,
    project: value.project,
    generated_at: value.generated_at,
    panels: value.panels,
    panel_groups: value.panel_groups
  }
}

export function parsePresentation(value: unknown, project: string): PresentationData {
  if (
    !isRecord(value) ||
    !Array.isArray(value.overdue) ||
    !Array.isArray(value.assignments) ||
    typeof value.can_view_assignments !== 'boolean'
  )
    throw new Error('Invalid presentation data.')
  const summary = parseCompdocDashboard(value.summary)
  const text = (v: unknown) => typeof v === 'string'
  if (
    summary.project !== project ||
    (!value.can_view_assignments && value.assignments.length) ||
    !value.overdue.every(
      (row) =>
        hasValues(
          row,
          ['document_id', 'document_name', 'document_no', 'ata', 'target_date'],
          text
        ) &&
        isCount(row.days) &&
        Array.isArray(row.panel_ids) &&
        row.panel_ids.every(isText)
    ) ||
    !value.assignments.every((row): row is PresentationData['assignments'][number] =>
      hasValues(row, ['panel_id', 'ata', 'name'], text)
    )
  )
    throw new Error('Invalid presentation records.')
  return {
    summary,
    overdue: value.overdue,
    assignments: value.assignments,
    can_view_assignments: value.can_view_assignments
  }
}

function isOptionalBreakdown(value: unknown, field: string, limit: number) {
  if (value === undefined) return true
  return (
    Array.isArray(value) &&
    value.every((row) => {
      if (!isRecord(row)) return false
      const label = row[field]
      return isText(label) && Array.from(label).length <= limit && isAnalytics(row.analytics)
    })
  )
}

export function isCertificationTargets(value: unknown): value is CertificationTargets {
  const validDate = (day: unknown) =>
    day === null ||
    (typeof day === 'string' &&
      /^\d{4}-\d{2}-\d{2}$/.test(day) &&
      Number.isFinite(Date.parse(day)) &&
      new Date(day).toISOString().startsWith(day))
  return (
    isRecord(value) &&
    isCount(value.version) &&
    validDate(value.tc_date) &&
    validDate(value.stc_date)
  )
}

function isAnalytics(value: unknown): value is DashboardAnalytics {
  return (
    isRecord(value) &&
    isCount(value.total) &&
    isCounts(value.status_counts) &&
    isCounts(value.chart_status_counts) &&
    isCounts(value.cat_counts) &&
    isCounts(value.unissued_moc_counts) &&
    hasValues(value.publication, ['issued', 'not_issued'], isPublicationGroup) &&
    hasValues(value.pending_days, ['authority', 'ubm', 'aw'], isCount) &&
    hasValues(value.performance, ['scheduled', 'actual', 'approved'], isMetric) &&
    isTimeline(value.timeline) &&
    isRisk(value.risk) &&
    hasValues(
      value.data_quality,
      ['issue_count', 'missing_panel', 'unknown_status', 'blank_cover_page', 'out_of_order_dates'],
      isCount
    )
  )
}

function isPublicationGroup(value: unknown) {
  return (
    isRecord(value) &&
    isCount(value.total) &&
    isCounts(value.status_counts) &&
    isCounts(value.cat_counts)
  )
}

function isPanel(value: unknown): value is CompDocDashboardSummary['panels'][number] {
  return (
    isRecord(value) &&
    isText(value.id) &&
    (value.panel_id == null || isText(value.panel_id)) &&
    isText(value.panel) &&
    typeof value.ata === 'string' &&
    (value.breakdown_counts === undefined ||
      hasValues(value.breakdown_counts, ['document_name', 'cover_page_no'], isCounts)) &&
    isAnalytics(value.analytics)
  )
}

function isMetric(value: unknown) {
  return (
    hasValues(value, ['filled', 'empty', 'percentage'], isCount) &&
    (value.percentage as number) <= 100
  )
}

function isTimeline(value: unknown) {
  return (
    hasValues(
      value,
      ['scheduled', 'actual', 'today'],
      (points) => Array.isArray(points) && points.every(isPoint)
    ) &&
    (value.revised_scheduled === undefined ||
      (Array.isArray(value.revised_scheduled) && value.revised_scheduled.every(isPoint))) &&
    [value.last_scheduled, value.last_actual].every((point) => point === null || isPoint(point))
  )
}

function isPoint(value: unknown) {
  return (
    isRecord(value) &&
    isText(value.x) &&
    /^(\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})$/.test(value.x) &&
    isCount(value.y)
  )
}

function isRisk(value: unknown) {
  return (
    isRecord(value) &&
    hasValues(value.counts, ['very_high', 'high', 'medium', 'low'], isCount) &&
    isCount(value.at_risk_count) &&
    isCount(value.max_score) &&
    typeof value.average_score === 'number' &&
    Number.isFinite(value.average_score) &&
    value.average_score >= 0 &&
    hasValues(
      value.policy,
      ['version', 'very_high_score', 'high_score', 'medium_score', 'max_score', 'priority_limit'],
      isCount
    ) &&
    Array.isArray(value.priorities) &&
    value.priorities.every(isPriority)
  )
}

export function parseDashboardRiskPage(value: unknown): DashboardRiskPage {
  if (
    !isRecord(value) ||
    !isCount(value.page) ||
    value.page === 0 ||
    !isCount(value.page_size) ||
    value.page_size === 0 ||
    !isCount(value.count) ||
    !Array.isArray(value.results) ||
    !value.results.every(isPriority)
  ) {
    throw new Error('The dashboard risk response is invalid.')
  }
  return {
    page: value.page,
    page_size: value.page_size,
    count: value.count,
    results: value.results
  }
}

function isPriority(value: unknown): value is DashboardRiskPriority {
  return (
    isRecord(value) &&
    hasValues(value, ['document_id', 'document_name', 'panel', 'status'], isText) &&
    (value.company === undefined || typeof value.company === 'string') &&
    typeof value.ata === 'string' &&
    (value.breakdown_counts === undefined ||
      hasValues(value.breakdown_counts, ['document_name', 'cover_page_no'], isCounts)) &&
    isCount(value.score) &&
    isCount(value.stage_age_days) &&
    ['very_high', 'high', 'medium', 'low'].includes(String(value.level)) &&
    Array.isArray(value.signals) &&
    value.signals.every(isSignal)
  )
}

function isSignal(value: unknown) {
  return (
    hasValues(value, ['code', 'label', 'detail'], isText) &&
    hasValues(value, ['points', 'observed', 'threshold'], isCount) &&
    ['high', 'medium', 'low'].includes(String(value.severity)) &&
    ['days', 'cycles', 'missing'].includes(String(value.unit))
  )
}

function hasValues(
  value: unknown,
  keys: string[],
  valid: (item: unknown) => boolean
): value is Record<string, unknown> {
  return isRecord(value) && keys.every((key) => valid(value[key]))
}

function isCounts(value: unknown) {
  return isRecord(value) && Object.values(value).every(isCount)
}

function isText(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Object.prototype.toString.call(value) === '[object Object]'
}
