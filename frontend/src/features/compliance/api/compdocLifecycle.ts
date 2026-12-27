import { apiClient as axios } from '@/shared/api/http'
import type { ICompDocActivity } from '@/features/compliance/models/compdocs'
import { compdocDocumentPath } from '@/shared/api/apiPaths'

export interface TransitionRequest {
  version: number
  status: string
  effective_date: string
  reason: string
}

interface ActivityResponse {
  next_cursor: string | null
  results: unknown[]
}

interface TransitionResponse {
  document_id: string
  version: number
  event_id: string
}

/** Load the bounded unified audit timeline for one document. */
export async function fetchCompdocActivity(
  project: string,
  documentId: string,
  cursor: string | null = null
): Promise<{ results: ICompDocActivity[]; nextCursor: string | null }> {
  const response = await axios.get<ActivityResponse>(
    `${compdocDocumentPath(project, documentId)}/activity/`,
    { params: { cursor: cursor || undefined } }
  )
  if (!Array.isArray(response.data.results)) {
    throw new Error('The compliance activity response is invalid.')
  }
  return {
    results: response.data.results.map(normalizeActivity),
    nextCursor: response.data.next_cursor || null
  }
}

function normalizeActivity(value: unknown): ICompDocActivity {
  if (!isRecord(value) || typeof value.type !== 'string' || typeof value.at !== 'string') {
    throw new Error('The compliance activity response is invalid.')
  }
  const data = isRecord(value.data) ? value.data : {}
  if (value.type === 'workflow') {
    return {
      type: 'workflow',
      occurred_at: value.at,
      actor: stringValue(data.actor),
      reason: stringValue(data.reason),
      status: stringValue(data.status),
      previous_status: stringValue(data.previous_status)
    }
  }
  if (value.type === 'history') {
    return {
      type: 'history',
      occurred_at: value.at,
      actor: stringValue(data.history_user),
      reason: stringValue(data.history_change_reason),
      status: stringValue(data.history_type)
    }
  }
  throw new Error('The compliance activity type is invalid.')
}

function stringValue(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Object.prototype.toString.call(value) === '[object Object]'
}

/** Append an actor-attributed lifecycle transition. */
export async function transitionCompdoc(
  project: string,
  documentId: string,
  request: TransitionRequest
): Promise<TransitionResponse> {
  const response = await axios.post<TransitionResponse>(
    `${compdocDocumentPath(project, documentId)}/transitions/`,
    request
  )
  return response.data
}
