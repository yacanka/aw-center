import { findDocumentIssues, type DocumentIssue } from '@/features/integrations/api/teamcenter'
import { searchDocproof } from '@/features/integrations/api/docproof'
import { getApiErrorCode } from '@/shared/api/apiError'

const MAX_PAGES = 20
const issueOrder = new Intl.Collator('en', { numeric: true, sensitivity: 'base' })

export const ISSUE_PROVIDER_LABELS = { docproof: 'DocProof', teamcenter: 'Teamcenter' } as const
export type IssueProvider = keyof typeof ISSUE_PROVIDER_LABELS
export interface IssueResult {
  issue: string | null
  releasedAt?: string | null
  inWork: string[]
  checkedAt: number
  error?:
    | 'Connection required'
    | 'Lookup failed'
    | 'Incomplete results'
    | 'Ambiguous company'
    | 'Published, revision unavailable'
    | 'Document not found'
    | 'Not published'
}

export function failureReason(error: unknown): IssueResult['error'] {
  switch (getApiErrorCode(error)) {
    case 'INTEGRATION_CONNECTION_REQUIRED':
    case 'TEAMCENTER_AUTH_FAILED':
      return 'Connection required'
    case 'DOCPROOF_NOT_FOUND':
      return 'Document not found'
    case 'DOCPROOF_UNPUBLISHED':
      return 'Not published'
    case 'DOCPROOF_INCOMPLETE_RESULTS':
      return 'Incomplete results'
    case 'DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE':
      return 'Published, revision unavailable'
    case 'AMBIGUOUS_COMPANY':
      return 'Ambiguous company'
    default:
      return 'Lookup failed'
  }
}

async function docproofIssue(number: string, signal: AbortSignal, project?: string) {
  try {
    return await searchDocproof(number, signal, project)
  } catch (error) {
    if (
      signal.aborted ||
      failureReason(error) !== 'Lookup failed' ||
      ['DOCPROOF_ACCESS_DENIED', 'PROJECT_ROLE_REQUIRED'].includes(getApiErrorCode(error) ?? '')
    )
      throw error
    await new Promise((resolve) => setTimeout(resolve, 600))
    signal.throwIfAborted()
    return searchDocproof(number, signal, project)
  }
}

/** Finder is full-text, unordered and paginated. Never compare a partial page as latest. */
export async function readRevisions(
  query: string,
  signal: AbortSignal,
  project?: string
): Promise<DocumentIssue[] | null> {
  const hits: DocumentIssue[] = []
  let start = 0
  for (let page = 0; page < MAX_PAGES; page++) {
    signal.throwIfAborted()
    const { results, next_start } = await findDocumentIssues(query, start, signal, project)
    hits.push(...results)
    if (next_start === null) return hits
    if (!Number.isSafeInteger(next_start) || next_start <= start) break
    start = next_start
  }
  return null
}

/** Select by revision label and keep its own release time, even if an older issue has a later date. */
export function summarizeRevisions(
  hits: DocumentIssue[] | null,
  number: string
): Omit<IssueResult, 'checkedAt'> {
  if (!hits) return { issue: null, inWork: [], error: 'Incomplete results' }
  const released = new Map<string, string | null>()
  const inWork = new Set<string>()
  let matched = false
  for (const hit of hits) {
    const issue = hit.issue.trim()
    if (!issue || hit.document_number.trim() !== number) continue
    matched = true
    const statuses = hit.statuses.map((status) => status.trim().toLowerCase())
    if (statuses.includes('released'))
      released.set(issue, released.get(issue) ?? hit.released_at ?? null)
    if (statuses.includes('in work')) inWork.add(issue)
  }
  if (!matched) return { issue: null, inWork: [], error: 'Document not found' }
  const issue = [...released.keys()].sort(issueOrder.compare).at(-1) ?? null
  return {
    issue,
    releasedAt: issue ? released.get(issue) : null,
    inWork: [...inWork].sort(issueOrder.compare).reverse()
  }
}

/** Each provider can fail independently without hiding the other result. */
export async function lookupIssue(
  provider: IssueProvider,
  number: string,
  signal: AbortSignal,
  project?: string
): Promise<IssueResult> {
  try {
    const result =
      provider === 'teamcenter'
        ? summarizeRevisions(await readRevisions(number, signal, project), number)
        : { issue: String(await docproofIssue(number, signal, project)), inWork: [] }
    return { ...result, checkedAt: Date.now() }
  } catch (error) {
    if (signal.aborted) throw error
    return { issue: null, inWork: [], checkedAt: Date.now(), error: failureReason(error) }
  }
}
