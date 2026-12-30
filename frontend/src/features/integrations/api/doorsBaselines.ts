import type { Job } from '@/features/jobs/api/jobs'
import { API_PATHS } from '@/shared/api/apiPaths'
import { apiClient } from '@/shared/api/http'

interface Baseline {
  version: string
  created_at: string | null
}

interface BaselineList {
  type: 'doors_baselines'
  module_path: string
  results: Baseline[]
}

interface SnapshotObject {
  absolute_number: number
  attributes: Record<string, string | null>
}

interface Change {
  absolute_number: number
  fields: Record<string, { before: string | null; after: string | null }>
}

export interface BaselineComparison {
  type: 'doors_baseline_comparison'
  module_path: string
  from_baseline: string
  to_baseline: string
  summary: Record<'added' | 'deleted' | 'changed' | 'unchanged' | 'before' | 'after', number>
  added: SnapshotObject[]
  deleted: SnapshotObject[]
  changed: Change[]
}

export type BaselineReport = BaselineList | BaselineComparison
export interface BaselineInput {
  module_path: string
  from_baseline: string
  to_baseline: string
  attributes: string[]
}

export async function enqueueBaselineRead(
  input: BaselineInput | { module_path: string },
  key: string
) {
  const operation = 'from_baseline' in input ? 'baseline-compare-jobs' : 'baseline-list-jobs'
  return (
    await apiClient.post<Job>(`${API_PATHS.doors}/${operation}/`, input, {
      headers: { 'Idempotency-Key': key }
    })
  ).data
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function text(value: unknown) {
  return typeof value === 'string' || value === null
}

function objectRow(value: unknown) {
  return (
    record(value) &&
    Number.isSafeInteger(value.absolute_number) &&
    Number(value.absolute_number) > 0
  )
}

function validObject(value: unknown) {
  return (
    record(value) &&
    objectRow(value) &&
    record(value.attributes) &&
    Object.values(value.attributes).every(text)
  )
}

function validChange(value: unknown) {
  return (
    record(value) &&
    objectRow(value) &&
    record(value.fields) &&
    Object.keys(value.fields).length > 0 &&
    Object.values(value.fields).every(
      (field) =>
        record(field) && text(field.before) && text(field.after) && field.before !== field.after
    )
  )
}

function validComparison(data: Record<string, unknown>) {
  const { added, changed, deleted, summary } = data
  if (
    !record(summary) ||
    ![summary.before, summary.after, summary.unchanged].every(
      (n) => Number.isSafeInteger(n) && Number(n) >= 0
    )
  )
    return false
  if (
    !Array.isArray(added) ||
    !Array.isArray(deleted) ||
    !Array.isArray(changed) ||
    !added.every(validObject) ||
    !deleted.every(validObject) ||
    !changed.every(validChange)
  )
    return false
  const rows = [...added, ...deleted, ...changed]
  return (
    data.complete === true &&
    new Set(rows.map((row) => row.absolute_number)).size === rows.length &&
    summary.added === added.length &&
    summary.deleted === deleted.length &&
    summary.changed === changed.length &&
    summary.before === Number(summary.unchanged) + changed.length + deleted.length &&
    summary.after === Number(summary.unchanged) + changed.length + added.length
  )
}

/** Only display complete reports matching the recorded worker operation and module. */
export function isBaselineReport(data: unknown): data is BaselineReport {
  if (!record(data) || data.schema_version !== 1 || !record(data.operation_result)) return false
  const { operation, code, input, outcome, schema_version } = data.operation_result
  if (
    schema_version !== 1 ||
    outcome !== 'success' ||
    !record(input) ||
    typeof data.module_path !== 'string' ||
    !data.module_path.trim() ||
    input.module_path !== data.module_path
  )
    return false
  if (data.type === 'doors_baselines') {
    const rows = data.results
    return (
      operation === 'list_baselines' &&
      code === 'LIST_BASELINES_DONE' &&
      Array.isArray(rows) &&
      rows.length <= 1000 &&
      rows.length === data.count &&
      rows.every(
        (row) =>
          record(row) &&
          typeof row.version === 'string' &&
          row.version.trim() &&
          text(row.created_at)
      ) &&
      new Set(rows.map((row) => row.version)).size === rows.length
    )
  }
  return (
    data.type === 'doors_baseline_comparison' &&
    operation === 'compare_baselines' &&
    code === 'COMPARE_BASELINES_DONE' &&
    typeof data.from_baseline === 'string' &&
    typeof data.to_baseline === 'string' &&
    data.from_baseline !== data.to_baseline &&
    input.from_baseline === data.from_baseline &&
    input.to_baseline === data.to_baseline &&
    validComparison(data)
  )
}

export async function fetchBaselineReport(job: Job): Promise<BaselineReport> {
  if (job.kind !== 'doors.run_dxl' || job.status !== 'succeeded' || !job.download_url)
    throw new Error('No baseline report is available.')
  const { data } = await apiClient.get<unknown>(job.download_url, { responseType: 'json' })
  if (!isBaselineReport(data)) throw new Error('Invalid or incomplete DOORS report.')
  return data
}
