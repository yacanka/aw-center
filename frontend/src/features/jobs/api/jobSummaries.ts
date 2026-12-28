export interface DccReadinessCheck {
  code: string
  title: string
  status: 'success' | 'warning' | 'info'
  detail: string
  recovery_hint: string
}

export interface JobResultSummary {
  type?: string
  issue_key?: string
  project?: string
  output_name?: string
  panel_count?: number
  presentation_id?: string | number
  template_ready?: boolean
  source_updated_at?: string
  missing_recommended_fields?: string[]
  warning_count?: number
  created_count?: number
  confirmed_count?: number
  failed_count?: number
  uncertain_count?: number
  skipped_count?: number
  skipped_rows?: Array<{ row: number; missing: string[] }>
  readiness_score?: number
  readiness_level?: 'ready' | 'review'
  readiness_checks?: DccReadinessCheck[]
  readiness_warning_codes?: string[]
  requires_readiness_acknowledgement?: boolean
}
