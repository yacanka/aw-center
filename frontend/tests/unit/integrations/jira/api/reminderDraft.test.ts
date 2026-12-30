// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '@/shared/api/http'
import {
  fetchReminderDraft,
  type ReminderDraft
} from '@/features/integrations/jira/api/jiraRecords'
import type { IJiraTrackedIssue } from '@/features/integrations/jira/models/records'
import {
  openReminder,
  reminderLink
} from '@/features/integrations/jira/composables/reminderOutlook'
import { reminderEmail } from '@/features/integrations/jira/models/reminderEmail'

const draft: ReminderDraft = {
  to: ['first+project@example.invalid', 'second@example.invalid'],
  subject: '[A & B] CCB 142 · Açık Görev Hatırlatması',
  issue: 'TEST-1',
  title: 'Uçuş & <img onerror="unsafe">',
  jira_url: 'https://jira.example.invalid/browse/TEST-1',
  ccb_no: 142,
  due_date: '2027-01-08'
}
const signal = new AbortController().signal
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Watcher Outlook draft', () => {
  it('keeps a compact brand row and centers the footer even when Outlook merges styles', () => {
    const { html } = reminderEmail(draft, 'data:image/png;base64,AA==')
    const doc = new DOMParser().parseFromString(html, 'text/html')
    const logo = doc.querySelector('img')!
    expect(logo.width).toBe(28)
    expect(logo.height).toBe(28)
    expect(logo.closest('tr')!.textContent?.trim()).toBe('AW Center')
    expect(logo.closest('table')!.getAttribute('align')).toBe('center')
    const footer = Array.from(doc.querySelectorAll('p')).find((p) =>
      p.textContent?.startsWith('Bu ileti AW Center · Jira Watcher ile hazırlandı.')
    )!
    expect(footer.style.textAlign).toBe('center')
    expect(footer.closest('table')!.getAttribute('align')).toBe('center')
    expect(footer.closest('table')!.getAttribute('width')).toBe('324')
  })

  it('keeps the Jira link and arrow inline with source formatting in the last cell', () => {
    const { html } = reminderEmail(draft, 'data:image/png;base64,AA==')
    const doc = new DOMParser().parseFromString(html, 'text/html')
    const button = doc.querySelector('a')!
    expect(button.textContent).toBe('Jira’da aç\u00a0›')
    expect(button.style.display).not.toBe('block')
    expect(button.style.textDecoration).toBe('none')
    expect(button.style.color).toBe('rgb(7, 85, 167)')
    const buttonTable = button.closest('table')!
    expect(buttonTable.getAttribute('width')).toBe('112')
    expect(buttonTable.getAttribute('align')).toBe('right')
    const buttonCell = buttonTable.closest('td')!
    expect(buttonCell.getAttribute('align')).toBe('right')
    expect(buttonCell.getAttribute('valign')).toBe('bottom')
    const fields = buttonCell.closest('tr')!.cells
    expect(fields).toHaveLength(3)
    expect(fields[0].textContent).toContain('CCB toplantısı')
    expect(fields[1].textContent).toContain('Son kapatma tarihi')
    expect(fields[2]).toBe(buttonCell)
  })

  it('keeps the HTML out of mailto and encodes header delimiters', () => {
    expect(reminderLink(draft)).toBe(
      'mailto:first%2Bproject@example.invalid,second@example.invalid?subject=' +
        encodeURIComponent(draft.subject)
    )
  })

  it('never copies or launches a truncated list', async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    const to = Array.from({ length: 120 }, (_, i) => `assignee${i}@example.invalid`)
    expect(await openReminder({ ...draft, to }, signal)).toContain('sığmıyor')
    expect(click).not.toHaveBeenCalled()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('escapes Jira text, preserves calendar dates and omits a second signature', () => {
    const { html, text } = reminderEmail(draft, 'data:image/png;base64,AA==')
    expect(html).toContain('Uçuş &amp; &lt;img onerror=&quot;unsafe&quot;&gt;')
    expect(html).not.toContain(draft.title)
    expect(html).toContain('href="https://jira.example.invalid/browse/TEST-1"')
    expect(text).toContain(draft.title)
    for (const body of [html, text]) {
      expect(body).toContain('08.01.2027')
      expect(body).toContain('CCB 142')
      expect(body).toContain('tamamlayıp Jira’da kapatın')
      expect(body).not.toContain('Deniz Yılmaz')
      expect(body).not.toContain(draft.to[0])
    }
  })

  it.each([
    null,
    'javascript:alert(1)',
    'https://user:password@example.invalid/browse/TEST-1',
    'https://example.invalid/browse/OTHER-2'
  ])('rejects invalid Jira links', (jira_url) => {
    expect(() => reminderEmail({ ...draft, jira_url }, '')).toThrow()
  })

  it.each([
    { to: [] },
    { to: ['a@example.invalid,b@example.invalid'] },
    { subject: 'title\r\nBcc: x@example.invalid' },
    { issue: 'OTHER-2' },
    { ccb_no: 143 },
    { due_date: '2027-01-09' }
  ])('fails closed on mismatched or unsafe responses', async (fields) => {
    vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { ...draft, ...fields } })
    const record = { id: 'id', version: 1, issue: draft.issue } as IJiraTrackedIssue
    await expect(fetchReminderDraft(record, 142, draft.due_date, signal)).rejects.toThrow(
      'Invalid reminder draft'
    )
  })
})
