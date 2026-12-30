import type { Job } from '@/features/jobs/api/jobs'
import { compdocCollectionPath } from '@/shared/api/apiPaths'
import { apiClient } from '@/shared/api/http'

export const doorsExportActions = [
  'unchanged',
  'update',
  'remove',
  'create',
  'protected',
  'conflict'
] as const
export type DoorsExportAction = (typeof doorsExportActions)[number]
export type DoorsExportCounts = Record<DoorsExportAction, number>

export interface DoorsExportAvailability {
  allowed: boolean
  available: boolean
  unavailable_reason?: 'target' | 'worker'
  module_path_editable?: boolean
  default_module_path?: string
}

export interface DoorsExportChange {
  field: string
  before: string | number | boolean | null
  after: string | number | boolean | null
}

export interface DoorsExportRow {
  action: DoorsExportAction
  document: string
  document_id?: string | null
  object_number?: number | null
  changes?: DoorsExportChange[]
  reason?: string | null
  link_existing?: boolean
  candidates?: { object_number: number; document: string }[]
}

export interface DoorsExportMatch {
  document_id: string
  object_number: number
}

export interface DoorsExportPreview {
  type: 'compliance_doors_export_preview'
  module_path: string
  create_module: boolean
  attributes_to_create?: { name: string; type: string }[]
  counts: DoorsExportCounts
  rows: DoorsExportRow[]
  can_apply: boolean
}

export interface DoorsExportResult {
  type: 'compliance_doors_export_result'
  module_path: string
  counts: DoorsExportCounts
}

function exportPath(project: string) {
  return `${compdocCollectionPath(project)}exports/doors/`
}

export async function getDoorsExportAvailability(project: string, signal?: AbortSignal) {
  const { data } = await apiClient.get<DoorsExportAvailability>(
    `${exportPath(project)}availability/`,
    {
      signal
    }
  )
  return {
    allowed: data.allowed === true,
    available: data.available === true,
    unavailable_reason: data.unavailable_reason,
    module_path_editable: data.module_path_editable !== false,
    default_module_path:
      typeof data.default_module_path === 'string' ? data.default_module_path : ''
  }
}

export async function queueDoorsExportPreview(
  project: string,
  path: string,
  key: string,
  matches: DoorsExportMatch[] = []
) {
  const { data } = await apiClient.post<Job>(
    `${exportPath(project)}preview/`,
    { module_path: path, ...(matches.length ? { matches } : {}) },
    { headers: { 'Idempotency-Key': key } }
  )
  return data
}

export async function queueDoorsExportApply(project: string, previewJob: string, key: string) {
  const { data } = await apiClient.post<Job>(
    `${exportPath(project)}apply/`,
    { preview_job_id: previewJob },
    { headers: { 'Idempotency-Key': key } }
  )
  return data
}

export async function checkDoorsExportSubmission(project: string, previewJob: string) {
  const { data } = await apiClient.get<{ job: Job | null }>(`${exportPath(project)}apply/`, {
    params: { preview_job_id: previewJob }
  })
  return data.job
}

export async function readDoorsExportPreview(job: Job): Promise<DoorsExportPreview> {
  const data = await readArtifact<DoorsExportPreview>(job, 'compliance_doors_export_preview')
  if (
    typeof data.create_module !== 'boolean' ||
    typeof data.can_apply !== 'boolean' ||
    !Array.isArray(data.rows) ||
    !data.rows.every(
      (row) =>
        row &&
        doorsExportActions.includes(row.action) &&
        typeof row.document === 'string' &&
        (row.changes === undefined || Array.isArray(row.changes))
    ) ||
    (data.attributes_to_create !== undefined && !Array.isArray(data.attributes_to_create))
  ) {
    throw new Error('The DOORS export preview is invalid.')
  }
  return data
}

export function readDoorsExportResult(job: Job) {
  return readArtifact<DoorsExportResult>(job, 'compliance_doors_export_result')
}

async function readArtifact<T extends DoorsExportPreview | DoorsExportResult>(
  job: Job,
  type: T['type']
): Promise<T> {
  if (job.status !== 'succeeded' || !job.download_url) {
    throw new Error('The DOORS export result is unavailable.')
  }
  const { data } = await apiClient.get<T>(job.download_url, { responseType: 'json' })
  if (
    data?.type !== type ||
    typeof data.module_path !== 'string' ||
    !data.module_path ||
    !data.counts ||
    !doorsExportActions.every((action) => {
      const count = data.counts[action]
      return Number.isSafeInteger(count) && count >= 0
    })
  ) {
    throw new Error('The DOORS export result is invalid.')
  }
  return data
}
