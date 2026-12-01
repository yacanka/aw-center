import { apiClient as axios } from '@/shared/api/http'

export type AttentionSeverity = 'critical' | 'warning'
export const attentionLabels = {
  job: 'Job',
  import: 'Import',
  invitation: 'Invitation',
  jira_draft: 'JIRA draft',
  compliance_owner: 'Document owner',
  compliance_review: 'Review',
  compliance_approval: 'Approval',
  compliance_revision: 'DocProof revision',
  compliance_notification: 'Notification delivery'
} as const
export type AttentionKind = keyof typeof attentionLabels
export type AttentionDecisionAction = 'snooze' | 'dismiss'

export interface AttentionItem {
  id: string
  kind: AttentionKind
  severity: AttentionSeverity
  title: string
  detail: string
  guidance: string
  action_label: string
  action_path: string
  occurred_at: string
  due_at?: string | null
}

export interface AttentionSummary {
  total: number
  critical: number
  warning: number
}

export interface ActionCenterResponse {
  first_task?: { label: string; path: string } | null
  generated_at: string
  summary: AttentionSummary
  items: AttentionItem[]
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function localRoute(path: unknown): path is string {
  return typeof path === 'string' && path.startsWith('/') && !/^\/[/\\]/.test(path)
}

function isItem(value: unknown): value is AttentionItem {
  return (
    record(value) &&
    typeof value.kind === 'string' &&
    Object.hasOwn(attentionLabels, value.kind) &&
    (value.severity === 'warning' || value.severity === 'critical') &&
    ['id', 'title', 'detail', 'guidance', 'action_label', 'occurred_at'].every(
      (key) => typeof value[key] === 'string'
    ) &&
    (value.due_at == null || typeof value.due_at === 'string') &&
    localRoute(value.action_path)
  )
}

export function normalizeActionCenter(value: unknown): ActionCenterResponse {
  if (
    !record(value) ||
    typeof value.generated_at !== 'string' ||
    !Array.isArray(value.items) ||
    !value.items.every(isItem) ||
    !record(value.summary)
  )
    throw new Error('Invalid Action Center response.')
  const { total, critical, warning } = value.summary
  if (
    typeof total !== 'number' ||
    typeof critical !== 'number' ||
    typeof warning !== 'number' ||
    ![total, critical, warning].every((n) => Number.isSafeInteger(n) && n >= 0)
  )
    throw new Error('Invalid Action Center counts.')
  const task = value.first_task
  if (task != null && !(record(task) && typeof task.label === 'string' && localRoute(task.path)))
    throw new Error('Invalid first task.')
  return {
    generated_at: value.generated_at,
    summary: { total, critical, warning },
    items: value.items,
    first_task: task ? { label: String(task.label), path: String(task.path) } : null
  }
}

/** Return the current user's permission-aware cross-workflow attention queue. */
export async function fetchActionCenter(firstTask = false): Promise<ActionCenterResponse> {
  const response = await axios.get<unknown>('attention/', {
    params: { first_task: firstTask || undefined }
  })
  return normalizeActionCenter(response.data)
}

/** Temporarily snooze or permanently dismiss one authorized attention item. */
export async function updateAttentionDecision(
  itemId: string,
  action: AttentionDecisionAction
): Promise<void> {
  await axios.post('attention/decisions/', { item_id: itemId, action })
}
