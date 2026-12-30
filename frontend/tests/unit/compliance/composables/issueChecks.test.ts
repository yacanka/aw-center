import { beforeEach, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import { useCompdocIssueChecks } from '@/features/compliance/composables/issueChecks'
import { findDocumentIssues } from '@/features/integrations/api/teamcenter'
import { searchDocproof } from '@/features/integrations/api/docproof'
import type { IssueProvider } from '@/features/integrations/api/issueLookup'

vi.mock('@/features/integrations/api/teamcenter', () => ({ findDocumentIssues: vi.fn() }))
vi.mock('@/features/integrations/api/docproof', () => ({ searchDocproof: vi.fn() }))
const tc = vi.mocked(findDocumentIssues)
const dp = vi.mocked(searchDocproof)
const number = 'TD-1'
const hit = (issue: string, status = 'Released', document_number = number) => ({
  issue,
  document_number,
  statuses: [status],
  name: 'Example'
})
const rows = ref(
  [1, 2].map(() => ({ ...createEmptyCompdoc(), document_no: number, cover_page_no: 'CP-1' }))
)
const bothProviders: IssueProvider[] = ['docproof', 'teamcenter']
const checks = (providers = bothProviders) => useCompdocIssueChecks(rows, () => providers)
beforeEach(() => {
  vi.resetAllMocks()
  dp.mockResolvedValue(3)
})

it('checks the highest exact released issue across pages and keeps all distinct work in progress', async () => {
  tc.mockResolvedValueOnce({
    results: [hit('9'), hit('11', 'In Work'), hit('91', 'Released', 'TD-10')],
    next_start: 5
  })
    .mockResolvedValueOnce({ results: [], next_start: 10 })
    .mockResolvedValueOnce({
      results: [
        { ...hit('10', ' released '), released_at: '2026-12-31T22:15:00+01:00' },
        hit('2'),
        hit('11', 'IN WORK'),
        hit('12', 'In Work'),
        hit('99', 'Pre-Released')
      ],
      next_start: null
    })
  const c = checks()
  await c.checkOne(number, 'teamcenter')
  expect(tc.mock.calls.map((call) => call[1])).toEqual([0, 5, 10])
  expect(c.values.get(number)?.teamcenter).toMatchObject({
    issue: '10',
    releasedAt: '2026-12-31T22:15:00+01:00',
    inWork: ['12', '11']
  })
  expect(dp).not.toHaveBeenCalled()
})

it('does not promote a draft or an unstated status to Released', async () => {
  tc.mockResolvedValue({ results: [hit('A', ''), hit('B', 'In Work')], next_start: null })
  const c = checks()
  await c.checkOne(number, 'teamcenter')
  expect(c.values.get(number)?.teamcenter).toMatchObject({ issue: null, inWork: ['B'] })
})

it('does not publish partial results when paging stalls or fails', async () => {
  tc.mockResolvedValue({ results: [hit('5')], next_start: 5 })
  const c = checks()
  await c.checkOne(number, 'docproof')
  await c.checkOne(number, 'teamcenter')
  expect(c.values.get(number)?.teamcenter?.error).toBeTruthy()
  expect(c.values.get(number)?.teamcenter?.issue).toBeFalsy()
  expect(c.values.get(number)?.docproof?.issue).toBe('3')
  tc.mockRejectedValue({
    response: { data: { code: 'INTEGRATION_CONNECTION_REQUIRED', detail: 'Connect' } }
  })
  await c.checkOne(number, 'teamcenter')
  expect(c.values.get(number)?.teamcenter?.error).toBe('Connection required')
  expect(c.values.get(number)?.docproof?.issue).toBe('3')
})

it('bounds requests without labeling a partial release as the latest', async () => {
  tc.mockImplementation(async (_, start) => ({ results: [hit('1')], next_start: start + 5 }))
  const c = checks()
  await c.checkOne(number, 'teamcenter')
  expect(tc).toHaveBeenCalledTimes(20)
  expect(c.values.get(number)?.teamcenter).toMatchObject({
    issue: null,
    error: 'Incomplete results'
  })
})

it.each([
  ['DOCPROOF_INCOMPLETE_RESULTS', 'Incomplete results'],
  ['DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE', 'Published, revision unavailable'],
  ['AMBIGUOUS_COMPANY', 'Ambiguous company']
])('does not retry or publish a revision on %s', async (code, error) => {
  dp.mockRejectedValue({ response: { data: { code, detail: 'Cannot verify' } } })
  const c = checks()
  await c.checkOne(number, 'docproof')
  expect(dp).toHaveBeenCalledTimes(1)
  expect(c.values.get(number)?.docproof).toMatchObject({ issue: null, error })
})

it('keeps a valid Teamcenter result when DocProof has no published issue', async () => {
  dp.mockRejectedValue({
    response: { data: { code: 'DOCPROOF_UNPUBLISHED', detail: 'Unavailable' } }
  })
  tc.mockResolvedValue({ results: [hit('B2'), hit('B10')], next_start: null })
  const c = checks()
  await c.checkOne(number, 'docproof')
  await c.checkOne(number, 'teamcenter')
  expect(c.values.get(number)?.docproof?.error).toBe('Not published')
  expect(c.values.get(number)?.teamcenter?.issue).toBe('B10')
  expect(dp).toHaveBeenCalledTimes(1)
})

it('deduplicates bulk document and cover numbers, preserving results for the unselected source', async () => {
  tc.mockResolvedValue({ results: [hit('B'), hit('A')], next_start: null })
  const c = checks()
  await c.checkAll('teamcenter')
  expect(tc.mock.calls.map((call) => call[0])).toEqual([number, 'CP-1'])
  expect(dp).not.toHaveBeenCalled()
  await c.checkAll('docproof')
  expect(dp).toHaveBeenCalledTimes(2)
  expect(tc).toHaveBeenCalledTimes(2)
  expect(c.values.get(number)?.teamcenter?.issue).toBe('B')
  expect(c.values.get('CP-1')?.teamcenter?.issue).toBeNull()
  expect(c.values.get('CP-1')?.teamcenter?.error).toBe('Document not found')
  expect(c.progress.value).toMatchObject({ completed: 2, total: 2 })
})

it('never requests a provider outside the project selection', async () => {
  const c = checks(['docproof'])
  await c.checkOne(number, 'teamcenter')
  await c.checkAll('teamcenter')
  await c.checkOne(number, 'docproof')
  expect(tc).not.toHaveBeenCalled()
  expect(dp).toHaveBeenCalled()
})

it('shares pending lookups and prevents late results or further pages after scope reset', async () => {
  let finish!: (value: Awaited<ReturnType<typeof findDocumentIssues>>) => void
  tc.mockImplementation(
    () =>
      new Promise((resolve) => {
        finish = resolve
      })
  )
  const c = checks()
  const calls = [c.checkOne(number, 'teamcenter'), c.checkOne(number, 'teamcenter')]
  expect(tc).toHaveBeenCalledTimes(1)
  expect(dp).not.toHaveBeenCalled()
  c.reset()
  finish({ results: [hit('A')], next_start: 5 })
  await Promise.all(calls)
  expect(c.values.size).toBe(0)
  expect(tc).toHaveBeenCalledTimes(1)
})

it('routes followed numbers through a personal check and keeps ordinary manual lookups for other cells', async () => {
  const personal = vi.fn(async (_provider: string, requested: string) =>
    requested === number ? { issue: '4', inWork: [], checkedAt: 1 } : undefined
  )
  const c = useCompdocIssueChecks(
    rows,
    () => bothProviders,
    personal,
    undefined,
    () => 'sample'
  )
  await c.checkAll('docproof')
  expect(personal).toHaveBeenCalledTimes(2)
  expect(dp).toHaveBeenCalledExactlyOnceWith('CP-1', expect.any(AbortSignal), 'sample')
  expect(c.values.get(number)?.docproof?.issue).toBe('4')
  expect(c.values.get('CP-1')?.docproof?.issue).toBe('3')
})

const required = {
  response: { data: { code: 'INTEGRATION_CONNECTION_REQUIRED', detail: 'Connect' } }
}
it('uses the available source and resumes only missing reads after a manual connection', async () => {
  const connect = vi.fn(async () => true).mockResolvedValueOnce(false)
  tc.mockRejectedValueOnce(required).mockResolvedValue({ results: [hit('B')], next_start: null })
  const c = useCompdocIssueChecks(rows, () => bothProviders, undefined, connect)
  await c.checkOne(number, 'docproof')
  await c.checkOne(number, 'teamcenter')
  expect(connect).toHaveBeenCalledExactlyOnceWith('teamcenter')
  await c.connect('teamcenter', number)
  expect(tc).toHaveBeenCalledTimes(2)
  expect(dp).toHaveBeenCalledTimes(1)
  expect(c.values.get(number)?.teamcenter?.issue).toBe('B')
})

it('prompts only once for the selected bulk provider and never loops', async () => {
  const connect = vi.fn(async () => true)
  tc.mockRejectedValue(required)
  dp.mockRejectedValue(required)
  const c = useCompdocIssueChecks(rows, () => bothProviders, undefined, connect)
  await c.checkAll('docproof')
  expect(connect).toHaveBeenCalledExactlyOnceWith('docproof')
  expect(tc).not.toHaveBeenCalled()
  expect(dp).toHaveBeenCalledTimes(4)
  expect(c.missingProviders.value).toEqual(['docproof'])
})

it('does not retry a disconnected lookup when its scope changes during connection', async () => {
  const c = useCompdocIssueChecks(
    rows,
    () => ['docproof'],
    undefined,
    async () => {
      c.reset()
      return true
    }
  )
  dp.mockRejectedValue(required)
  await c.checkOne(number, 'docproof')
  expect(dp).toHaveBeenCalledTimes(1)
  expect(tc).not.toHaveBeenCalled()
  expect(c.values.size).toBe(0)
})
