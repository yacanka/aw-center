import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { describe, expect, it, vi } from 'vitest'
import { describeChange, projectForm } from '@/features/projects/models/management'

vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getPreferences: { language: 'tr' } })
}))

describe('project features', () => {
  it('applies defaults only when creating a project', () => {
    const draft = projectForm()
    expect(draft.capabilities).toEqual(['certification', 'office'])
    const existing = { ...draft, version: 1, has_tc_certificate: false, capabilities: [] }
    const reopened = projectForm(existing)
    expect(reopened.capabilities).toEqual([])
    reopened.capabilities.push('teamcenter')
    expect(existing.capabilities).toEqual([])
  })

  it('translates features without changing unrelated project values', () => {
    const t = useInterfaceText()
    expect(describeChange(['certification'], 'capabilities', (key) => key)).toBe('Certification')
    expect(describeChange(['certification', 'teamcenter'], 'capabilities', t)).toBe(
      'Sertifikasyon, Teamcenter'
    )
    expect(describeChange(['office'], 'aliases', t)).toBe('office')
    expect(describeChange([], 'capabilities', t)).toBe('—')
  })
})
