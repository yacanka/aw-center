import { expect, it, vi } from 'vitest'
import { fetchMailDraft, mailDraftLink, type MailDraft } from '@/features/compliance/api/mailDraft'

const get = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/http', () => ({ apiClient: { get } }))

const draft: MailDraft = {
  to: ['test+one@example.test', 'next@example.test'],
  cc: ['other@example.test'],
  subject: 'Örnek & deneme #1',
  body: 'İlk satır\nİkinci &bcc=not-a-header@example.test',
  overdue: true,
  warnings: []
}

it('encodes the draft as plain text and preserves recipient boundaries', () => {
  const url = new URL(mailDraftLink(draft)!)
  expect(url.protocol).toBe('mailto:')
  expect(url.pathname).toBe('test%2Bone@example.test,next@example.test')
  expect(url.searchParams.size).toBe(3)
  expect(url.searchParams.get('cc')).toBe('other@example.test')
  expect(url.searchParams.get('subject')).toBe(draft.subject)
  expect(url.searchParams.get('body')).toBe(draft.body.replace('\n', '\r\n'))
  expect(url.searchParams.has('bcc')).toBe(false)
  expect(mailDraftLink({ ...draft, to: [], cc: [] })).toMatch(/^mailto:\?subject=/)
  expect(mailDraftLink({ ...draft, body: 'ğ'.repeat(400) })).toBeUndefined()
})

it('requests a fresh draft scoped to the document and rejects injected headers', async () => {
  const signal = new AbortController().signal
  const target = { project: 'sample', document_id: 'd' }
  get.mockResolvedValueOnce({ data: draft })
  await expect(fetchMailDraft(target, signal)).resolves.toEqual(draft)
  expect(get).toHaveBeenCalledWith('projects/sample/compliance-documents/d/mail-draft/', { signal })
  for (const change of [
    { subject: 'Test\r\nCC: x' },
    { to: ['one@example.test,two@example.test'] },
    { cc: null }
  ]) {
    get.mockResolvedValueOnce({ data: { ...draft, ...change } })
    await expect(fetchMailDraft(target, signal)).rejects.toThrow('Invalid mail draft.')
  }
})
