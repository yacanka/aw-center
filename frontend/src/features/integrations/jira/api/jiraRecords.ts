import { apiClient } from '@/shared/api/http'
import { readWithRetry } from '@/shared/api/readWithRetry'
import type { IJiraTrackedIssue } from '@/features/integrations/jira/models/records'
import {
  compactPaginationQuery,
  getPaginationMeta,
  type PaginatedResponse,
  type PaginationMeta,
  type PaginationQuery
} from '@/shared/services/pagination'

export interface JiraTrackedIssuePage {
  results: IJiraTrackedIssue[]
  pagination: PaginationMeta
}

export interface ReminderDraft {
  to: string[]
  subject: string
  issue: string
  title: string
  jira_url: string | null
  ccb_no: number
  due_date: string
}

/** Load one server-authorized DCC page without retaining route state globally. */
export async function fetchJiraTrackedIssues(
  query: PaginationQuery = {},
  signal?: AbortSignal
): Promise<JiraTrackedIssuePage> {
  const response = await readWithRetry(
    (scope) =>
      apiClient.get<PaginatedResponse<IJiraTrackedIssue>>('integrations/jira/records/', {
        signal: scope,
        params: compactPaginationQuery(query)
      }),
    signal
  )
  return {
    results: response.data.results,
    pagination: getPaginationMeta<IJiraTrackedIssue>(response.data) || {
      count: 0,
      next: null,
      previous: null
    }
  }
}

/** Resolve current assignees without creating a server-side delivery. */
export async function fetchReminderDraft(
  record: IJiraTrackedIssue,
  ccbNo: number,
  dueDate: string,
  signal: AbortSignal
): Promise<ReminderDraft> {
  const { data } = await apiClient.post<ReminderDraft>(
    `integrations/jira/records/${record.id}/reminder-draft/`,
    { version: record.version, ccb_no: ccbNo, due_date: dueDate },
    { signal }
  )
  if (
    data?.issue !== record.issue ||
    data.ccb_no !== ccbNo ||
    data.due_date !== dueDate ||
    typeof data.title !== 'string' ||
    typeof data.subject !== 'string' ||
    !data.subject.trim() ||
    /[\r\n]/.test(data.subject) ||
    !Array.isArray(data.to) ||
    !data.to.length ||
    data.to.some((address) => typeof address !== 'string' || !/^[^\s,;@]+@[^\s,;@]+$/.test(address))
  )
    throw new Error('Invalid reminder draft')
  return data
}
