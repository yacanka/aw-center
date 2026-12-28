import { apiClient as axios } from '@/shared/api/http'
import type { MailTarget } from '@/features/compliance/api/mailDraft'

export type AttentionSeverity = 'critical' | 'warning'
export const attentionLabels = {
  job: 'Job',
  import: 'Import',
  invitation: 'Invitation',
  jira_draft: 'JIRA draft',
  compliance_revision: 'Revision mismatch',
  compliance_overdue: 'Overdue delivery'
} as const
export type AttentionKind = keyof typeof attentionLabels
export type AttentionDecisionAction = 'snooze' | 'dismiss'

export interface AttentionItem {
  id: string
  kind: AttentionKind
  severity: AttentionSeverity
  title: string
  detail: string
  code?: string
  guidance: string
  action_label: string
  action_path: string
  mail_target?: MailTarget
  occurred_at: string
  due_at?: string | null
}

export interface AttentionSummary {
  total: number
  critical: number
  warning: number
}

export interface ActionCenterResponse {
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
    (value.code === undefined ||
      (typeof value.code === 'string' && /^[A-Z][A-Z0-9_]{0,63}$/.test(value.code))) &&
    (value.mail_target === undefined ||
      (value.kind === 'compliance_overdue' &&
        record(value.mail_target) &&
        typeof value.mail_target.project === 'string' &&
        /^[\w-]+$/.test(value.mail_target.project) &&
        typeof value.mail_target.document_id === 'string' &&
        /^[a-f0-9-]{36}$/i.test(value.mail_target.document_id))) &&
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
  return {
    generated_at: value.generated_at,
    summary: { total, critical, warning },
    items: value.items
  }
}

/** Return the current user's permission-aware cross-workflow attention queue. */
export async function fetchActionCenter(): Promise<ActionCenterResponse> {
  const response = await axios.get<unknown>('attention/', { params: { include_codes: true } })
  return normalizeActionCenter(response.data)
}

/** Temporarily snooze or permanently dismiss one authorized attention item. */
export async function updateAttentionDecision(
  itemId: string,
  action: AttentionDecisionAction
): Promise<void> {
  await axios.post('attention/decisions/', { item_id: itemId, action })
}
