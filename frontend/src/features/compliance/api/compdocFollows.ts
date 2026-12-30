import { apiClient } from '@/shared/api/http'
import { compdocDocumentPath } from '@/shared/api/apiPaths'
import { fetchAllPages } from '@/shared/services/pagination'
import type { IssueProvider, IssueResult } from './issueLookup'

interface Follow {
  project: string
  can_integrate: boolean
  issue_check_providers: IssueProvider[]
  id: string
  document_no: string | null
  cover_page_no: string | null
}

export interface FollowTarget {
  project: string
  providers: IssueProvider[]
  follow_id: string
  target: 'document' | 'cover'
  number: string
}

interface RevisionCheck {
  number: string
  issue: string | null
  in_work: string[]
  released_at: string | null
  checked_at: string | null
  error: IssueResult['error'] | null
}

function followPath(project: string, documentId: string) {
  return compdocDocumentPath(project, documentId) + '/follow/'
}

export async function fetchFollowing(project: string, documentId: string): Promise<boolean> {
  const { data } = await apiClient.get<{ following: boolean }>(followPath(project, documentId))
  if (typeof data?.following !== 'boolean') throw new Error('Invalid follow status.')
  return data.following
}

/** Only the current session's preference changes. Document versions are unaffected. */
export async function setFollowing(project: string, documentId: string, following: boolean) {
  const path = followPath(project, documentId)
  if (following) await apiClient.put(path, {})
  else await apiClient.delete(path)
}

export function followKey(project: string, number: string) {
  return project + ':' + number
}

/** A number or shared cover belongs to one project, even when other projects reuse it. */
export async function fetchFollowTargets(signal: AbortSignal) {
  const follows = await fetchAllPages<Follow>(
    async (page) => {
      const { data } = await apiClient.get('compliance/follows/', {
        params: { page, page_size: 200 },
        signal
      })
      return data
    },
    () => !signal.aborted
  )
  const targets = new Map<string, FollowTarget>()
  for (const follow of follows) {
    if (!follow.project || !follow.can_integrate || !follow.issue_check_providers?.length) continue
    for (const target of ['document', 'cover'] as const) {
      const number = (target === 'document' ? follow.document_no : follow.cover_page_no)?.trim()
      if (!number) continue
      const key = followKey(follow.project, number)
      if (!targets.has(key))
        targets.set(key, {
          project: follow.project,
          providers: follow.issue_check_providers,
          follow_id: follow.id,
          target,
          number
        })
    }
  }
  return { targets, hasFollows: follows.length > 0 }
}

export async function checkFollowTarget(
  target: FollowTarget,
  provider: IssueProvider,
  manual: boolean,
  signal: AbortSignal
): Promise<IssueResult> {
  const { data } = await apiClient.post<RevisionCheck>(
    'compliance/follows/check/',
    { follow_id: target.follow_id, target: target.target, number: target.number, provider, manual },
    { signal, timeout: 120_000 }
  )
  if (data.number !== target.number || !Array.isArray(data.in_work))
    throw new Error('Invalid revision check.')
  return {
    issue: data.issue,
    inWork: data.in_work,
    releasedAt: data.released_at,
    checkedAt: data.checked_at ? Date.parse(data.checked_at) : Date.now(),
    error: data.error ?? undefined
  }
}
