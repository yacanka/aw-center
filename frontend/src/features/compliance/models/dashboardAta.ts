import type { ChartAnalytics, ChartPanel } from './compdocDashboard'

/** Use identical ATA scopes for the live, desktop and embedded dashboards. */
export function dashboardAtas<T extends ChartAnalytics>(
  data: {
    panels: (Omit<ChartPanel, 'analytics'> & { analytics: T })[]
    unassigned_ata_groups?: { ata: string; analytics: T }[]
  } | null
) {
  const unresolved = (data?.unassigned_ata_groups || []).map(({ ata, analytics }) => ({
    id: `unassigned:${ata}`,
    panel_id: 'unassigned',
    panel: 'Unassigned',
    ata,
    analytics
  }))
  return [...(data?.panels || []), ...unresolved].filter(
    (row) => row.ata.trim() && row.analytics.total
  )
}
