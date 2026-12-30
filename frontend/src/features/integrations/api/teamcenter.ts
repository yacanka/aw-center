import { API_PATHS } from '@/shared/api/apiPaths'
import { apiClient } from '@/shared/api/http'
import { saveBlobAsFile } from '@/shared/services/download'
import type { Job } from '@/features/jobs/api/jobs'

export interface TeamcenterStatus {
  configured: boolean
  dataset_downloads?: boolean
  auth_mode: string
  service_root: string
  tls_verification_enabled: boolean
}

interface WorkflowValue {
  uid: string
  label: string
}

export interface TeamcenterWorkflow {
  stages: WorkflowValue[]
  release_statuses: WorkflowValue[]
}

export interface TeamcenterObjectReference {
  uid: string
  type?: string
}

export interface TeamcenterPropertyUpdate {
  object: TeamcenterObjectReference
  properties: Record<string, string[]>
}

export interface TeamcenterHit extends TeamcenterObjectReference {
  released_at?: string | null
  name: string
  description: string
  revision: string
  statuses: string[]
  cells: Record<string, string>
}

export interface TeamcenterPage {
  results: TeamcenterHit[]
  start: number
  total: number | null
  next_start: number | null
}

export interface TeamcenterComparison {
  property: string
  left: string[] | null
  right: string[] | null
  changed: boolean | null
}

interface TeamcenterProbe {
  connected: boolean
  server_version: string
  service_root: string
}

async function read<T>(path: string, body: object, signal?: AbortSignal): Promise<T> {
  return (
    await apiClient.post<T>(`${API_PATHS.teamcenter}/${path}/`, body, { timeout: 90000, signal })
  ).data
}

export function searchTeamcenter(text: string, start = 0, limit = 25) {
  return read<TeamcenterPage>('search', { text, start, limit })
}

export function getTeamcenterWorkflow(object: TeamcenterObjectReference) {
  return read<TeamcenterWorkflow>('objects/workflow-status', object)
}

export async function downloadTeamcenterDataset(
  dataset: TeamcenterObjectReference,
  fileUid: string
) {
  const response = await apiClient.post<Blob>(
    `${API_PATHS.teamcenter}/datasets/download/`,
    { dataset, file_uid: fileUid },
    { responseType: 'blob', timeout: 90000 }
  )
  const disposition = response.headers['content-disposition'] || ''
  const encoded = /filename\*=utf-8''([^;]+)/i.exec(disposition)?.[1]
  const filename = encoded
    ? decodeURIComponent(encoded)
    : /filename="([^"]+)"/i.exec(disposition)?.[1]
  if (!filename || /[\\/]/.test(filename) || response.data.type !== 'application/octet-stream')
    throw new Error('Invalid Teamcenter download response')
  saveBlobAsFile(response.data, filename)
}

export function relatedTeamcenterObjects(
  object: TeamcenterObjectReference,
  relation: string,
  start = 0
) {
  return read<TeamcenterPage>('objects/related', { object, relation, start })
}

export function compareTeamcenterObjects(
  objects: TeamcenterObjectReference[],
  properties: string[]
) {
  return read<{ rows: TeamcenterComparison[] }>('objects/compare', { objects, properties })
}

export function getTeamcenterProperties(
  objects: TeamcenterObjectReference[],
  properties: string[]
) {
  return read<Record<string, unknown>>('objects/properties', { objects, properties })
}

export function whereUsedTeamcenter(objects: TeamcenterObjectReference[], levels = 1) {
  return read<Record<string, unknown>>('objects/where-used', { objects, levels })
}

export function resolveTeamcenterItem(itemId: string, revision: string) {
  return read<Record<string, unknown>>('items/resolve', { item_id: itemId, revision })
}

export function executeTeamcenterQuery(queryUid: string, entries: string[], values: string[]) {
  return read<Record<string, unknown>>('saved-queries/execute', {
    query_uid: queryUid,
    entries,
    values
  })
}

/** Returns non-secret Teamcenter integration readiness. */
export async function fetchTeamcenterStatus(): Promise<TeamcenterStatus> {
  return (await apiClient.get<TeamcenterStatus>(`${API_PATHS.teamcenter}/status/`)).data
}

/** Verifies the connected Teamcenter account and web-tier connection. */
export function probeTeamcenter(): Promise<TeamcenterProbe> {
  return read<TeamcenterProbe>('probe', {})
}

/** Returns saved queries visible to the connected Teamcenter account. */
export async function fetchTeamcenterSavedQueries(): Promise<Record<string, unknown>> {
  return (
    await apiClient.get<Record<string, unknown>>(`${API_PATHS.teamcenter}/saved-queries/`, {
      timeout: 90000
    })
  ).data
}

/** Loads a bounded set of Teamcenter object UIDs. */
export async function loadTeamcenterObjects(uids: string[]): Promise<Record<string, unknown>> {
  return read<Record<string, unknown>>('objects/load', { uids })
}

/** Queue an administrator-approved external write with request idempotency. */
export async function enqueueTeamcenterPropertyUpdate(
  updates: TeamcenterPropertyUpdate[],
  idempotencyKey: string
): Promise<Job> {
  const response = await apiClient.post<Job>(
    `${API_PATHS.teamcenter}/property-update-jobs/`,
    { updates },
    { headers: { 'Idempotency-Key': idempotencyKey } }
  )
  return response.data
}

export async function fetchTeamcenterProposal(jobId: string): Promise<TeamcenterPropertyUpdate[]> {
  const { data } = await apiClient.get<{ updates: TeamcenterPropertyUpdate[] }>(
    `${API_PATHS.teamcenter}/property-update-jobs/${encodeURIComponent(jobId)}/proposal/`
  )
  return data.updates
}

export interface TeamcenterReviewRow {
  uid: string
  field: string
  current: string[] | null
  proposed: string[]
}

export async function reviewTeamcenterUpdates(
  updates: TeamcenterPropertyUpdate[]
): Promise<TeamcenterReviewRow[]> {
  const objects = updates.map((update) => update.object)
  const properties = [...new Set(updates.flatMap((update) => Object.keys(update.properties)))]
  const rows = updates.flatMap((update) =>
    Object.entries(update.properties).map(([field, proposed]): TeamcenterReviewRow => ({
      uid: update.object.uid,
      field,
      current: null,
      proposed
    }))
  )
  for (let offset = 0; offset < properties.length; offset += 100) {
    const fields = properties.slice(offset, offset + 100)
    type Model = { props?: Record<string, { dbValues?: unknown }> }
    type Data = { modelObjects?: Record<string, Model> }
    const data: Data & { ServiceData?: Data; serviceData?: Data } = await getTeamcenterProperties(
      objects,
      fields
    )
    const models = (data.ServiceData ?? data.serviceData ?? data).modelObjects
    for (const row of rows) {
      if (!fields.includes(row.field)) continue
      const values = models?.[row.uid]?.props?.[row.field]?.dbValues
      if (Array.isArray(values) && values.every((value) => typeof value === 'string'))
        row.current = values
    }
  }
  return rows
}

export interface DocumentIssue {
  released_at?: string | null
  document_number: string
  name: string
  issue: string
  statuses: string[]
}

export function findDocumentIssues(
  documentNumber: string,
  start: number,
  signal?: AbortSignal,
  project?: string
) {
  return read<{ results: DocumentIssue[]; next_start: number | null }>(
    'document-issue',
    {
      document_number: documentNumber,
      ...(project ? { project_slug: project } : {}),
      start
    },
    signal
  )
}
