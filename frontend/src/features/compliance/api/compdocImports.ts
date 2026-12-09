import { apiClient as axios } from '@/shared/api/http'

export interface ImportMappingRow {
  source: string
  target: string
}

interface DoorsObjectReference {
  absolute_number: number | null
  identifier: string | null
}

export interface ImportDiagnostic {
  row?: number | null
  source_rows?: number[]
  positions?: Array<{ row: number; line: number }>
  doors_object?: DoorsObjectReference
  doors_objects?: DoorsObjectReference[]
  document_name?: string
  document_no?: string
  name?: string
  code: string
  detail?: string
  fields?: Record<string, unknown>
}

export interface ImportPanelChange {
  ata: string
  old_name: string | null
  new_name: string
  action: 'create' | 'update'
}

export interface ImportWarning extends ImportDiagnostic {
  row: number
  fields: Record<string, unknown>
}

export interface ImportCounts {
  total_rows: number
  created_count: number
  updated_count: number
  unchanged_count: number
  rejected_count: number
}

export interface ImportPreview extends ImportCounts {
  warnings?: ImportWarning[]
  warning_count?: number
  status_changes?: Array<{ value: string; label: string }>
  unknown_status_rows?: number[]
  source_columns?: string[]
  target_fields?: DoorsImportTargetField[]
  header_row: number | null
  mapped_columns: ImportMappingRow[]
  unmapped_columns: string[]
  missing_columns: string[]
  invalid_documents: ImportDiagnostic[]
  panel_changes: ImportPanelChange[]
  confirmation_token: string
  database_state_protected: boolean
}

export interface ImportResult extends ImportCounts {
  warnings?: ImportWarning[]
  warning_count?: number
  detail: string
  code: string
  audit_id: string
  status: 'success' | 'partial' | 'failed'
  panel_changes: ImportPanelChange[]
  invalid_documents: ImportDiagnostic[]
}

export interface DoorsImportTargetField {
  key: string
  label: string
  required: boolean
}

export interface DoorsImportSource {
  job_id: string
  module_path: string
  row_count: number
  columns: string[]
  column_summaries?: Record<string, { populated_count: number; examples: string[] }>
  default_mapping: Record<string, string>
  target_fields: DoorsImportTargetField[]
}

export interface DoorsImportPreview extends ImportPreview {
  job_id: string
  module_path: string
}

/** Inspect one workbook without changing compliance-document persistence. */
export async function previewCompdocImport(
  collectionPath: string,
  file: File,
  mapping?: Record<string, string>
) {
  const response = await axios.post<ImportPreview>(
    `${collectionPath}imports/preview/`,
    formData(file, undefined, mapping)
  )
  return response.data
}

/** Apply only the exact workbook approved by its signed preview token. */
export async function confirmCompdocImport(
  collectionPath: string,
  file: File,
  confirmationToken: string,
  mapping?: Record<string, string>
) {
  const response = await axios.post<ImportResult>(
    `${collectionPath}imports/confirm/`,
    formData(file, confirmationToken, mapping)
  )
  return response.data
}

/** Restore the latest successful module path within the authorized project. */
export async function fetchDoorsImportSettings(collectionPath: string) {
  return (await axios.get<{ module_path: string }>(`${collectionPath}imports/doors/settings/`)).data
}

/** Load verified DOORS source metadata without exposing its private job artifact. */
export async function fetchDoorsImportSource(collectionPath: string, jobId: string) {
  const response = await axios.get<DoorsImportSource>(
    `${collectionPath}imports/doors/sources/${jobId}/`
  )
  return response.data
}

/** Apply the canonical compliance validations to one DOORS field mapping. */
export async function previewDoorsImport(
  collectionPath: string,
  jobId: string,
  mapping: Record<string, string>
) {
  const response = await axios.post<DoorsImportPreview>(`${collectionPath}imports/doors/preview/`, {
    job_id: jobId,
    mapping
  })
  return response.data
}

/** Confirm only the DOORS source, mapping, and database state shown in preview. */
export async function confirmDoorsImport(
  collectionPath: string,
  jobId: string,
  mapping: Record<string, string>,
  confirmationToken: string
) {
  const response = await axios.post<ImportResult>(`${collectionPath}imports/doors/confirm/`, {
    job_id: jobId,
    mapping,
    confirmation_token: confirmationToken
  })
  return response.data
}

function formData(file: File, confirmationToken?: string, mapping?: Record<string, string>) {
  const data = new FormData()
  data.append('file', file)
  if (mapping !== undefined) data.append('mapping', JSON.stringify(mapping))
  if (confirmationToken) data.append('confirmation_token', confirmationToken)
  return data
}
