import { createUuid } from '@/shared/utils/uuid'
import { apiClient as axios } from '@/shared/api/http'
import { isAxiosError, type AxiosRequestConfig } from 'axios'
import { PendingImportReceipt } from './importReceipt'

const IMPORT_TIMEOUT_MS = 10 * 60 * 1000
const PROGRESS_POLL_MS = 750

export interface ImportProgress {
  phase:
    | 'uploading'
    | 'reading'
    | 'matching'
    | 'validating'
    | 'checking'
    | 'saving'
    | 'finalizing'
    | 'complete'
    | 'failed'
    | 'doors_queued'
    | 'doors_export'
    | 'doors_fields'
  percentage: number
  processed?: number
  total?: number
}

type ProgressObserver = (progress: ImportProgress) => void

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
  company?: string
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
  skipped_count?: number
  skipped_summary?: ImportDiagnostic[]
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
  mapping?: Record<string, string>,
  onProgress?: ProgressObserver,
  signal?: AbortSignal
) {
  return postImport<ImportPreview>(
    collectionPath,
    'preview/',
    (id) => formData(file, undefined, mapping, id),
    onProgress,
    signal,
    true
  )
}

/** Apply only the exact workbook approved by its signed preview token. */
export async function confirmCompdocImport(
  collectionPath: string,
  file: File,
  confirmationToken: string,
  mapping?: Record<string, string>,
  onProgress?: ProgressObserver,
  signal?: AbortSignal
) {
  return postImport<ImportResult>(
    collectionPath,
    'confirm/',
    (id) => formData(file, confirmationToken, mapping, id),
    onProgress,
    signal,
    true
  )
}

/** Restore the latest successful module path within the authorized project. */
export async function fetchDoorsImportSettings(collectionPath: string, signal?: AbortSignal) {
  return (
    await axios.get<{
      module_path: string
      default_module_path?: string
      module_path_editable?: boolean
    }>(`${collectionPath}imports/doors/settings/`, { signal })
  ).data
}

/** Load verified DOORS source metadata without exposing its private job artifact. */
export async function fetchDoorsImportSource(
  collectionPath: string,
  jobId: string,
  signal?: AbortSignal
) {
  const response = await axios.get<DoorsImportSource>(
    `${collectionPath}imports/doors/sources/${jobId}/`,
    { timeout: IMPORT_TIMEOUT_MS, signal }
  )
  return response.data
}

/** Apply the canonical compliance validations to one DOORS field mapping. */
export async function previewDoorsImport(
  collectionPath: string,
  jobId: string,
  mapping: Record<string, string>,
  onProgress?: ProgressObserver,
  signal?: AbortSignal
) {
  return postImport<DoorsImportPreview>(
    collectionPath,
    'doors/preview/',
    (progress_id) => ({ job_id: jobId, mapping, progress_id }),
    onProgress,
    signal
  )
}

/** Confirm only the DOORS source, mapping, and database state shown in preview. */
export async function confirmDoorsImport(
  collectionPath: string,
  jobId: string,
  mapping: Record<string, string>,
  confirmationToken: string,
  onProgress?: ProgressObserver,
  signal?: AbortSignal
) {
  return postImport<ImportResult>(
    collectionPath,
    'doors/confirm/',
    (progress_id) => ({
      job_id: jobId,
      mapping,
      confirmation_token: confirmationToken,
      progress_id
    }),
    onProgress,
    signal
  )
}

async function postImport<T>(
  collectionPath: string,
  action: string,
  data: (progressId?: string) => FormData | object,
  onProgress?: ProgressObserver,
  signal?: AbortSignal,
  isUpload = false
): Promise<T> {
  const url = `${collectionPath}imports/`
  const config: AxiosRequestConfig = { timeout: IMPORT_TIMEOUT_MS, signal }
  signal?.throwIfAborted()
  if (!onProgress) return (await axios.post<T>(url + action, data(), config)).data

  const id = createUuid()
  const polling = new AbortController()
  let timer: ReturnType<typeof setTimeout>
  let latest: ImportProgress = { phase: isUpload ? 'uploading' : 'reading', percentage: 0 }
  let serverStarted = false
  onProgress(latest)

  function stopPolling() {
    clearTimeout(timer)
    polling.abort()
  }

  function update(progress: ImportProgress) {
    if (polling.signal.aborted || progress.percentage < latest.percentage) return
    latest = progress
    onProgress?.(progress)
  }

  async function poll() {
    try {
      const response = await axios.get<{ progress: ImportProgress | null }>(
        `${url}progress/${id}/`,
        {
          signal: polling.signal
        }
      )
      const progress = response.data.progress
      if (progress) {
        serverStarted = true
        update(progress)
      }
    } catch {
      // Polling is advisory. The import request owns errors and its final result.
    } finally {
      if (!polling.signal.aborted) timer = setTimeout(poll, PROGRESS_POLL_MS)
    }
  }

  if (isUpload) {
    config.onUploadProgress = ({ loaded, total }) => {
      if (serverStarted || !total) return
      update({
        phase: loaded >= total ? 'reading' : 'uploading',
        percentage: Math.min(10, Math.floor((10 * loaded) / total))
      })
    }
  }
  timer = setTimeout(poll, PROGRESS_POLL_MS)
  signal?.addEventListener('abort', stopPolling, { once: true })
  try {
    const response = await axios.post<T>(url + action, data(id), config)
    update({ phase: 'complete', percentage: 100 })
    return response.data
  } catch (error) {
    if (
      action.endsWith('confirm/') &&
      !signal?.aborted &&
      isAxiosError(error) &&
      (!error.response || error.response.status >= 500 || error.response.status === 408)
    ) {
      throw new PendingImportReceipt(`${url}progress/${id}/`)
    }
    throw error
  } finally {
    signal?.removeEventListener('abort', stopPolling)
    stopPolling()
  }
}

function formData(
  file: File,
  confirmationToken?: string,
  mapping?: Record<string, string>,
  progressId?: string
) {
  const data = new FormData()
  data.append('file', file)
  if (mapping !== undefined) data.append('mapping', JSON.stringify(mapping))
  if (confirmationToken) data.append('confirmation_token', confirmationToken)
  if (progressId) data.append('progress_id', progressId)
  return data
}
