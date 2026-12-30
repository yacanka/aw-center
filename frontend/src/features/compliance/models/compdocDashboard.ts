export interface PresentationData {
  summary: CompDocDashboardSummary
  overdue: Array<{
    document_id: string
    document_name: string
    document_no: string
    panel_ids: string[]
    ata: string
    target_date: string
    days: number
  }>
  assignments: Array<{ panel_id: string; ata: string; name: string }>
  can_view_assignments: boolean
}
export type PresentationLoader = (project: string, signal: AbortSignal) => Promise<PresentationData>

export interface DashboardPoint {
  x: string
  y: number
}

export interface DashboardMetric {
  filled: number
  empty: number
  percentage: number
}

export type DashboardCategoryFilter = 'all' | 'issued' | 'remaining'

export type DashboardBreakdownMode = 'panel' | 'ata' | 'cover'

export interface DashboardPanel {
  id: string
  panel_id?: string | null
  panel: string
  ata: string
  breakdown_counts?: Record<'document_name' | 'cover_page_no', Record<string, number>>
  analytics: DashboardAnalytics
}

export interface DashboardTimeline {
  scheduled: DashboardPoint[]
  revised_scheduled?: DashboardPoint[]
  actual: DashboardPoint[]
  today: DashboardPoint[]
  last_scheduled: DashboardPoint | null
  last_actual: DashboardPoint | null
}

export interface DashboardDataQuality {
  [rule: string]: number
  issue_count: number
  out_of_order_dates: number
  missing_panel: number
  unknown_status: number
  blank_cover_page: number
}

export type DashboardRiskLevel = 'very_high' | 'high' | 'medium' | 'low'
export type DashboardRiskSeverity = 'high' | 'medium' | 'low'

export interface DashboardRiskSignal {
  code: string
  label: string
  points: number
  severity: DashboardRiskSeverity
  observed: number
  threshold: number
  unit: 'days' | 'cycles' | 'missing'
  detail: string
}

export interface DashboardRiskPriority {
  document_id: string
  document_name: string
  company?: string
  panel: string
  ata: string
  status: string
  stage_age_days: number
  score: number
  level: DashboardRiskLevel
  signals: DashboardRiskSignal[]
}

export interface DashboardRiskPolicy {
  version: number
  very_high_score: number
  high_score: number
  medium_score: number
  max_score: number
  priority_limit: number
}

export interface DashboardRiskSummary {
  counts: Record<DashboardRiskLevel, number>
  at_risk_count: number
  average_score: number
  max_score: number
  priorities: DashboardRiskPriority[]
  policy: DashboardRiskPolicy
}

export interface DashboardRiskScope {
  cover_page_no?: string
  panel?: string
  panel_id?: string
  ata?: string
}

export interface DashboardRiskPageQuery extends DashboardRiskScope {
  page: number
  level?: DashboardRiskLevel
}

export interface DashboardRiskPage {
  page: number
  page_size: number
  count: number
  results: DashboardRiskPriority[]
}

export type DashboardRiskLoader = (
  project: string,
  query: DashboardRiskPageQuery,
  signal: AbortSignal
) => Promise<DashboardRiskPage>

export interface DashboardPublicationGroup {
  total: number
  cat_counts: Record<string, number>
  status_counts: Record<string, number>
}

export interface DashboardAnalytics {
  total: number
  status_counts: Record<string, number>
  chart_status_counts: Record<string, number>
  cat_counts: Record<string, number>
  publication: Record<'issued' | 'not_issued', DashboardPublicationGroup>
  unissued_moc_counts: Record<string, number>
  timeline: DashboardTimeline
  performance: Record<'scheduled' | 'actual' | 'approved', DashboardMetric>
  pending_days: Record<'authority' | 'ubm' | 'aw', number>
  risk: DashboardRiskSummary
  data_quality: DashboardDataQuality
}

/** Read-only charts need neither document-level risks nor quality findings. */
export type ChartAnalytics = Omit<DashboardAnalytics, 'risk' | 'data_quality' | 'status_counts'>
export type ChartPanel = Omit<DashboardPanel, 'analytics'> & { analytics: ChartAnalytics }
export type ChartSummary = ChartAnalytics & {
  statuses?: CompDocDashboardSummary['statuses']
  certification_targets?: Pick<CertificationTargets, 'tc_date' | 'stc_date'>
  panels: ChartPanel[]
  panel_groups: ChartPanel[]
  unassigned_ata_groups?: Array<{ ata: string; analytics: ChartAnalytics }>
}

export interface CertificationTargets {
  tc_date: string | null
  stc_date: string | null
  version: number
}

export interface CompDocDashboardSummary extends DashboardAnalytics {
  certification_targets?: CertificationTargets
  statuses?: Array<{ value: string; label: string }>
  project: string
  generated_at: string
  panels: DashboardPanel[]
  panel_groups: DashboardPanel[]
  cover_page_groups?: Array<{ cover_page_no: string; analytics: DashboardAnalytics }>
  unassigned_ata_groups?: Array<{ ata: string; analytics: DashboardAnalytics }>
}
