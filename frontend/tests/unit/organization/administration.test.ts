import { describe, expect, it } from 'vitest'
import {
  describePermissions,
  previewValues,
  renderPreview,
  validTemplate
} from '@/features/organization/models/administration'

describe('Contact administration', () => {
  it('combines direct, automatic and group permissions once in display order', () => {
    expect(describePermissions(['integrate', 'read', 'edit', 'read', 'delete', 'add'])).toBe(
      'Read, Edit, Add, Delete, Integrate'
    )
    expect(describePermissions([])).toBe('None')
  })
  it('renders only approved fields once and preserves document data literally', () => {
    const values = previewValues('{company}')
    expect(renderPreview('{project} · {company} · {target_date} · {unknown}', values)).toBe(
      '{company} · Example Aviation · 14.04.2027 · {unknown}'
    )
    expect(
      validTemplate({
        subject: '{document_name} / {document_issue}',
        body: '{project}\n{target_date} {document_no} {company}'
      })
    ).toBe(true)
  })
  it.each([
    '  ',
    '{unsupported}',
    '{company',
    '{company}}',
    '{{company}}',
    '{constructor}',
    'a\nb',
    'a\u2029b',
    'a'.repeat(256)
  ])('rejects invalid subjects', (subject) => {
    expect(validTemplate({ subject, body: 'Body' })).toBe(false)
  })
  it('accepts boundary lengths and rejects invalid bodies', () => {
    expect(validTemplate({ subject: 'a'.repeat(255), body: 'a'.repeat(5000) })).toBe(true)
    for (const body of ['{bad}', ' ', 'a'.repeat(5001)])
      expect(validTemplate({ subject: 'Subject', body })).toBe(false)
  })
})
