import type { ViewerDocument } from './api'

/** Match the dashboard slice against the Viewer’s normalized document rows. */
export function matchesViewerDashboardSlice(
  row: ViewerDocument,
  filters: Record<string, string>
): boolean {
  const {
    dashboard_delivery: delivery,
    dashboard_cat: cat,
    dashboard_panel: panel,
    dashboard_panel_id: panelId,
    dashboard_ata: ata,
    dashboard_risk: risk,
    dashboard_quality: quality
  } = filters

  return (
    (delivery === undefined || row.delivery_bucket === delivery) &&
    (!risk || row.risk_level === risk) &&
    (!quality || row.quality_issues?.includes(quality)) &&
    (cat === undefined || row.trimmed_cat === cat) &&
    matchesPanelScope(row.panel_memberships, panelId, panel, ata)
  )
}

function matchesPanelScope(
  memberships: ViewerDocument['panel_memberships'],
  id?: string,
  name?: string,
  ata?: string
): boolean {
  // The backend gives the explicit unassigned ID precedence over the name.
  if (id === 'unassigned') return memberships.length === 0
  if (id === undefined && name === undefined) return true
  if (id === undefined && name === 'Unassigned' && memberships.length === 0) return true

  return memberships.some(
    (member) =>
      (id === undefined || member.id === id) &&
      (name === undefined || member.panel === name) &&
      (ata === undefined || member.atas.includes(ata))
  )
}
