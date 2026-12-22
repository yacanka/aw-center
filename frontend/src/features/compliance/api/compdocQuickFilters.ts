const QUICK_FILTERS: Record<string, Record<string, string>> = {
  archived: { archived: 'true' }
}

export const DASHBOARD_FILTER_KEYS = [
  'dashboard_delivery',
  'dashboard_cat',
  'dashboard_cover_page_no',
  'dashboard_panel',
  'dashboard_panel_id',
  'dashboard_risk',
  'dashboard_quality',
  'dashboard_ata'
] as const

/** Read the dashboard selection and its optional scope from a document table URL. */
export function compdocDashboardFilters(query: Record<string, unknown>): Record<string, string> {
  const slice = readDashboardSlice(query)
  if (!Object.keys(slice).length) return slice
  return { ...slice, ...readDashboardScope(query) }
}

function readDashboardSlice({
  dashboard_delivery: delivery,
  dashboard_cat: cat,
  dashboard_risk: risk,
  dashboard_quality: quality
}: Record<string, unknown>): Record<string, string> {
  const slice: Record<string, string> = {}
  if (
    typeof delivery === 'string' &&
    (/^(delayed|expected|missing_target)$/.test(delivery) ||
      /^issued:[\s\S]{1,128}$/u.test(delivery))
  )
    slice.dashboard_delivery = delivery
  if (isBoundedText(cat, 12, true)) slice.dashboard_cat = cat
  if (typeof risk === 'string' && ['very_high', 'high', 'medium', 'low'].includes(risk))
    slice.dashboard_risk = risk
  if (
    typeof quality === 'string' &&
    ['missing_panel', 'blank_cover_page', 'unknown_status', 'out_of_order_dates'].includes(quality)
  )
    slice.dashboard_quality = quality
  return slice
}

function readDashboardScope({
  dashboard_cover_page_no: cover,
  dashboard_panel: name,
  dashboard_panel_id: panelId,
  dashboard_ata: ata
}: Record<string, unknown>): Record<string, string> {
  const scope: Record<string, string> = {}
  if (isBoundedText(cover, 32) && cover.trim()) return { dashboard_cover_page_no: cover.trim() }
  if (isBoundedText(name, 255)) scope.dashboard_panel = name
  if (typeof panelId !== 'string' || !/^(unassigned|[1-9][0-9]{0,18})$/.test(panelId)) return scope

  scope.dashboard_panel_id = panelId
  if ((panelId !== 'unassigned' || !scope.dashboard_panel) && isBoundedText(ata, 128))
    scope.dashboard_ata = ata
  return scope
}

function isBoundedText(value: unknown, maxLength: number, allowEmpty = false): value is string {
  return (
    typeof value === 'string' &&
    (allowEmpty || value.length > 0) &&
    Array.from(value).length <= maxLength
  )
}

/** Convert bounded route query values into initial CompDoc table filters. */
export function compdocRouteFilters(query: Record<string, unknown>): Record<string, string> {
  const filters: Record<string, string> = {}
  const archived = boundedQueryValue(query.archived, 5)
  if (archived === 'true' || archived === 'all') filters.archived = archived
  return filters
}

/** Return the server query represented by one toolbar quick-filter value. */
export function compdocQuickFilter(value: string): Record<string, string> {
  return QUICK_FILTERS[value] || {}
}

function boundedQueryValue(value: unknown, limit: number): string {
  return typeof value === 'string' ? value.trim().slice(0, limit) : ''
}
