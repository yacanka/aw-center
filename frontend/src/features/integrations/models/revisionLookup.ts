import type { DocumentIssue } from '../api/teamcenter'
import {
  failureReason,
  lookupIssue,
  readRevisions,
  summarizeRevisions,
  type IssueProvider,
  type IssueResult
} from '../api/issueLookup'

const maxDocuments = 100
export type ConnectionProblem = 'Connection required' | 'Setup required' | 'Access required'
type Revision = Pick<IssueResult, 'issue' | 'inWork' | 'releasedAt'> & {
  error?: IssueResult['error'] | ConnectionProblem
}
export interface RevisionRow {
  query: string
  number?: string
  name?: string
  candidates?: string[]
  docproof?: Revision
  teamcenter?: Revision
  details: DocumentIssue[]
}

/** Only a single identifier with a digit qualifies for an automatic lookup. */
export function isDocumentNumber(input: string) {
  const value = input.trim()
  return value.length <= 128 && /\d/.test(value) && /^[\p{L}\d]+(?:[-._/][\p{L}\d]+)*$/u.test(value)
}

export function parseDocuments(input: string) {
  const documents = [
    ...new Set(
      input
        .split(/[\r\n\t]+/)
        .map((value) => value.trim())
        .filter(Boolean)
    )
  ]
  let error = ''
  if (documents.length > maxDocuments)
    error = 'Check up to ' + maxDocuments + ' documents at a time.'
  else if (documents.some((value) => value.length > 128))
    error = 'Each name or number must be 128 characters or fewer.'
  return { documents, error }
}

function unavailable(error: Revision['error'] = 'Connection required'): Revision {
  return { issue: null, inWork: [], error }
}

interface SearchResult {
  hits: DocumentIssue[] | null
  error?: Revision['error']
}

async function findRevisions(value: string, signal: AbortSignal): Promise<SearchResult> {
  try {
    return { hits: await readRevisions(value, signal) }
  } catch (error) {
    if (signal.aborted) throw error
    return { hits: null, error: failureReason(error) }
  }
}

function exactNumbers(query: string, hits: DocumentIssue[]) {
  if (hits.some((hit) => hit.document_number.trim() === query)) return [query]
  const name = query.toLowerCase()
  return [
    ...new Set(
      hits
        .filter((hit) => hit.name.trim().toLowerCase() === name)
        .map((hit) => hit.document_number.trim())
        .filter(Boolean)
    )
  ]
}

/** Query both sources for identifiers. Resolve titles to a unique ID before comparing revisions. */
export async function checkRevisions(
  query: string,
  signal: AbortSignal,
  blocked: ReadonlyMap<IssueProvider, ConnectionProblem>,
  previous?: RevisionRow
): Promise<RevisionRow> {
  const published = (number: string) => {
    if (
      previous?.docproof &&
      previous.docproof.error !== 'Connection required' &&
      number === (previous.number ?? previous.query)
    )
      return previous.docproof
    return blocked.has('docproof')
      ? unavailable(blocked.get('docproof'))
      : lookupIssue('docproof', number, signal)
  }
  if (previous && previous.teamcenter?.error !== 'Connection required') {
    return { ...previous, docproof: await published(previous.number ?? query) }
  }
  if (blocked.has('teamcenter')) {
    return {
      query,
      details: [],
      teamcenter: unavailable(blocked.get('teamcenter')),
      docproof: await published(query)
    }
  }

  // Names with spaces usually require a number first. Keep the number fallback for both formats.
  const [initial, direct] = await Promise.all([
    findRevisions(query, signal),
    /\s/.test(query) ? undefined : published(query)
  ])
  signal.throwIfAborted()
  const candidates = exactNumbers(query, initial.hits ?? [])
  if (candidates.length > 1) return { query, candidates, details: initial.hits ?? [] }
  const number = candidates[0] ?? query
  // Search again by ID because earlier issues may have different titles.
  const [search, docproof] = await Promise.all([
    number === query ? initial : findRevisions(number, signal),
    number === query && direct ? direct : published(number)
  ])
  signal.throwIfAborted()
  const details = search.hits ?? []
  const name = details.find((hit) => hit.document_number.trim() === number)?.name
  return {
    query,
    number,
    name,
    details,
    docproof,
    teamcenter: search.error ? unavailable(search.error) : summarizeRevisions(search.hits, number)
  }
}
