import { API_PATHS } from '@/shared/api/apiPaths'
import { apiClient } from '@/shared/api/http'
import type { Job } from '@/features/jobs/api/jobs'

export interface TeamcenterStatus {
  configured: boolean
  auth_mode: string
  service_root: string
  tls_verification_enabled: boolean
}

export interface TeamcenterObjectReference {
  uid: string
  type?: string
}

export interface TeamcenterPropertyUpdate {
  object: TeamcenterObjectReference
  properties: Record<string, string[]>
}

/** Returns non-secret Teamcenter integration readiness. */
export async function fetchTeamcenterStatus(): Promise<TeamcenterStatus> {
  return (await apiClient.get<TeamcenterStatus>(`${API_PATHS.teamcenter}/status/`)).data
}

/** Verifies the configured Teamcenter account and web-tier connection. */
export async function probeTeamcenter(): Promise<{ connected: boolean }> {
  return (await apiClient.post<{ connected: boolean }>(`${API_PATHS.teamcenter}/probe/`)).data
}

/** Returns saved queries visible to the configured Teamcenter account. */
export async function fetchTeamcenterSavedQueries(): Promise<Record<string, unknown>> {
  return (await apiClient.get<Record<string, unknown>>(`${API_PATHS.teamcenter}/saved-queries/`))
    .data
}

/** Loads a bounded set of Teamcenter object UIDs. */
export async function loadTeamcenterObjects(uids: string[]): Promise<Record<string, unknown>> {
  return (
    await apiClient.post<Record<string, unknown>>(`${API_PATHS.teamcenter}/objects/load/`, { uids })
  ).data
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
    const { data } = await apiClient.post<Data & { ServiceData?: Data; serviceData?: Data }>(
      `${API_PATHS.teamcenter}/objects/properties/`,
      { objects, properties: fields }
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
