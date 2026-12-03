export interface PanelAssignment {
  panel: number | null
  name: string
  ata_chapters: string[]
}

export interface ICompDoc {
  id?: string
  version?: number
  change_reason?: string
  project?: string
  panel: number | null
  panel_name: string
  panel_assignments?: PanelAssignment[]
  unassigned_ata_chapters?: string[]
  discipline?: string
  title?: string
  document_name: string
  signature_panel: string[]
  ata: string | null
  cover_page_no: string
  cover_page_issue: string
  cover_page_version?: number
  document_no: string
  document_issue: string
  responsible: string
  cat: string | null
  moc: string | null
  mom_no: string
  requirements: string[]
  status_flow: IStatusFlow[]
  status_label?: string
  status: string
  owner?: number | null
  owner_group?: number | null
  next_action_due_date?: string | null
  is_archived?: boolean
  archived_at?: string | null
  archive_reason?: string
  target_date: string | null
  revised_target_date: string | null
  release_date: string | null
  notes: string
  authority_sharing_number: string
  created_time: string
  created_at?: string | null
  updated_at?: string | null
  history?: IHistory[] | null
  [key: string]: unknown
}

export interface ICompDocFieldContract {
  key: string
  label: string
  required: boolean
  read_only: boolean
  filter_kind?: CompDocFilterKind
  sortable?: boolean
  choices?: ICompDocFieldChoice[]
  option_source?: string | null
}

export interface IStatusFlow {
  date: string
  status: string
  note?: string
}

export interface ICompDocFieldMetadata {
  key: string
  label: string
  type: string
  width: number
  filter_kind: CompDocFilterKind
  sortable: boolean
  default_visible: boolean
  ellipsis: boolean
  choices: ICompDocFieldChoice[]
  option_source: string | null
}

export interface ICompDocFieldsResponse {
  schema_version: number
  project: string
  fields: ICompDocFieldMetadata[]
}

export interface ICompDocFieldsContractResponse {
  schema_version: number
  project: string
  fields: ICompDocFieldContract[]
}

export interface IColumnSetting {
  key: string
  width: number
  sorter: boolean
  filter: boolean
  ellipsis: boolean
}

export type CompDocFilterKind = 'none' | 'text' | 'select' | 'date' | 'number' | 'boolean'

export interface ICompDocFieldChoice {
  value: string | number | boolean
  label: string
}

export interface IHistory {
  history_date: string
  history_type: string
  history_user: string
  [key: string]: unknown
}

export interface ICompDocActivity {
  type: 'workflow' | 'review' | 'approval' | 'history'
  occurred_at: string
  actor: string
  reason: string
  status?: string
  previous_status?: string
  changes?: Array<{
    field: string
    changed: boolean
    old?: unknown
    new?: unknown
  }>
}

export interface InvalidDocument {
  filename?: string
  reason?: string
  [key: string]: unknown
}
