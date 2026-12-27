import { beforeEach, expect, it, vi } from 'vitest'
import {
  checkRevisions,
  isDocumentNumber,
  parseDocuments
} from '@/features/integrations/models/revisionLookup'
import { findDocumentIssues } from '@/features/integrations/api/teamcenter'
import { searchDocproof } from '@/features/integrations/api/docproof'

vi.mock('@/features/integrations/api/teamcenter', () => ({ findDocumentIssues: vi.fn() }))
vi.mock('@/features/integrations/api/docproof', () => ({ searchDocproof: vi.fn() }))
const tc = vi.mocked(findDocumentIssues)
const dp = vi.mocked(searchDocproof)
const hit = { document_number: 'ID-1', name: 'Test manual', issue: '5', statuses: ['Released'] }
const lookup = (input: string) => checkRevisions(input, new AbortController().signal, new Map())
beforeEach(() => {
  vi.resetAllMocks()
  tc.mockResolvedValue({ results: [hit], next_start: null })
  dp.mockResolvedValue(5)
})

it('keeps Excel and multiline entries in order, ignoring repeated and blank cells', () => {
  expect(parseDocuments(' ID-1 \tTest manual\r\n \rID-1\nID-3\t')).toEqual({
    documents: ['ID-1', 'Test manual', 'ID-3'],
    error: ''
  })
  expect(parseDocuments('a'.repeat(129)).error).toBeTruthy()
  expect(parseDocuments('a'.repeat(128)).error).toBe('')
  expect(
    parseDocuments(Array.from({ length: 101 }, (_, i) => String(i)).join('\n')).error
  ).toBeTruthy()
})

it('limits automatic checks to one complete number', () => {
  for (const number of ['321', ' DOC-12\n', 'AB.13_4-2', 'X/4'])
    expect(isDocumentNumber(number)).toBe(true)
  for (const value of [
    'Name',
    'DOC-',
    'DOC-1\nDOC-2',
    'DOC-1\tDOC-2',
    'Volume 3',
    '0'.repeat(129),
    'https://example.com/1'
  ])
    expect(isDocumentNumber(value)).toBe(false)
})

it('dispatches both sources in parallel for a number', async () => {
  const row = lookup('ID-1')
  expect(dp).toHaveBeenCalledTimes(1)
  expect(tc).toHaveBeenCalledTimes(1)
  expect(await row).toMatchObject({
    number: 'ID-1',
    name: 'Test manual',
    docproof: { issue: '5' },
    teamcenter: { issue: '5' }
  })
})

it('resolves exact titles, rechecks by number and includes issues with earlier titles', async () => {
  tc.mockResolvedValueOnce({ results: [hit], next_start: null }).mockResolvedValueOnce({
    results: [hit, { ...hit, name: 'Former title', issue: '6' }],
    next_start: null
  })
  expect(await lookup('test manual')).toMatchObject({
    number: 'ID-1',
    docproof: { issue: '5' },
    teamcenter: { issue: '6' }
  })
  expect(tc.mock.calls.map(([q]) => q)).toEqual(['test manual', 'ID-1'])
  expect(dp.mock.calls.map(([q]) => q)).toEqual(['ID-1'])
})

it('never selects an ambiguous name even when matches span multiple pages', async () => {
  tc.mockResolvedValueOnce({ results: [hit], next_start: 5 }).mockResolvedValueOnce({
    results: [{ ...hit, document_number: 'ID-2' }],
    next_start: null
  })
  const row = await lookup('Test manual')
  expect(row.candidates).toEqual(['ID-1', 'ID-2'])
  expect(row.docproof).toBeUndefined()
  expect(dp).not.toHaveBeenCalled()
})

it('does not compare fuzzy matches and preserves results from a healthy provider', async () => {
  expect(await lookup('ID-10')).toMatchObject({
    docproof: { issue: '5' },
    teamcenter: { error: 'Document not found' }
  })
  tc.mockRejectedValue(new Error('Unavailable'))
  expect(await lookup('ID-2')).toMatchObject({
    docproof: { issue: '5' },
    teamcenter: { error: 'Lookup failed' }
  })
  tc.mockClear()
  expect(
    await checkRevisions(
      'ID-2',
      new AbortController().signal,
      new Map([['teamcenter', 'Connection required']])
    )
  ).toMatchObject({ docproof: { issue: '5' }, teamcenter: { error: 'Connection required' } })
  expect(tc).not.toHaveBeenCalled()
})

it('does not launch a second search after cancellation', async () => {
  const controller = new AbortController()
  const result = checkRevisions('Test manual', controller.signal, new Map())
  controller.abort()
  await expect(result).rejects.toMatchObject({ name: 'AbortError' })
  expect(tc).toHaveBeenCalledTimes(1)
  expect(dp).not.toHaveBeenCalled()
})
