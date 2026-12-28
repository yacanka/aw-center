import type {
  CompDocDashboardSummary,
  DashboardAnalytics,
  DashboardRiskPage,
  DashboardRiskPriority
} from '@/features/compliance/models/compdocDashboard'

/** Synthetic analytics shared by dashboard regression tests. */
export function dashboardAnalytics(total = 3, pending = 20): DashboardAnalytics {
  return {
    total,
    status_counts: { to_be_issued: total },
    chart_status_counts: { delayed: total },
    cat_counts: { A: total },
    publication: {
      issued: { total: 0, status_counts: {}, cat_counts: {} },
      not_issued: { total, status_counts: { delayed: total }, cat_counts: { A: total } }
    },
    unissued_moc_counts: { '': total },
    pending_days: { authority: 0, ubm: pending, aw: 0 },
    timeline: {
      revised_scheduled: [],
      scheduled: [{ x: '01.07.2026', y: 0 }],
      actual: [{ x: '22.07.2026', y: total }],
      today: [{ x: '22.07.2026', y: total }],
      last_scheduled: { x: '01.07.2026', y: 0 },
      last_actual: null
    },
    performance: {
      scheduled: { filled: total, empty: 0, percentage: 100 },
      actual: { filled: 0, empty: total, percentage: 0 },
      approved: { filled: 0, empty: total, percentage: 0 }
    },
    risk: {
      counts: { very_high: 0, high: total, medium: 0, low: 0 },
      at_risk_count: total,
      average_score: 80,
      max_score: 80,
      priorities: [
        {
          document_id: `00000000-0000-4000-8000-00000000000${total}`,
          document_name: 'Synthetic overdue document',
          panel: 'Systems',
          ata: '27',
          status: 'delayed',
          stage_age_days: 1,
          score: 80,
          level: 'high',
          signals: [
            {
              code: 'target_overdue',
              label: 'Target overdue',
              points: 80,
              severity: 'high',
              observed: 1,
              threshold: 0,
              unit: 'days',
              detail: 'Target date is 1 day overdue.'
            }
          ]
        }
      ],
      policy: {
        version: 2,
        very_high_score: 90,
        high_score: 70,
        medium_score: 30,
        max_score: 100,
        priority_limit: 25
      }
    },
    data_quality: {
      issue_count: 0,
      missing_panel: 0,
      unknown_status: 0,
      blank_cover_page: 0,
      out_of_order_dates: 0
    }
  }
}

export function dashboardSummary(project = 'ozgur'): CompDocDashboardSummary {
  return {
    ...dashboardAnalytics(),
    project,
    generated_at: '2026-07-22T12:00:00Z',
    panel_groups: [
      {
        id: 'panel:Systems',
        breakdown_counts: { document_name: { delayed: 3 }, cover_page_no: { delayed: 2 } },
        panel: 'Systems',
        ata: '27, 28',
        analytics: dashboardAnalytics()
      }
    ],
    panels: [
      { id: 'panel-1', panel: 'Systems', ata: '27', analytics: dashboardAnalytics(1, 3) },
      { id: 'panel-2', panel: 'Systems', ata: '28', analytics: dashboardAnalytics(2, 17) }
    ]
  }
}

export function dashboardRiskPage(
  rows: DashboardRiskPriority[],
  {
    page = 1,
    level,
    pageSize = 25
  }: { page?: number; level?: string | null; pageSize?: number } = {}
): DashboardRiskPage {
  const matches = rows.filter((row) => !level || row.level === level)
  const start = (page - 1) * pageSize
  return {
    page,
    page_size: pageSize,
    count: matches.length,
    results: matches.slice(start, start + pageSize)
  }
}
