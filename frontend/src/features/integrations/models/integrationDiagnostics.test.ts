import { describe, expect, it } from 'vitest'
import type { IntegrationItem } from '../api/integrationHub'
import { integrationDiagnostic } from './integrationDiagnostics'

function item(id: string, overrides: Partial<IntegrationItem> = {}): IntegrationItem {
  return {
    id,
    name: id,
    category: 'external',
    configured: false,
    status: 'attention',
    description: '',
    capabilities: [],
    platform: 'cross-platform',
    route: null,
    ...overrides
  }
}

describe('Integration Hub fault paths', () => {
  it.each([
    ['jira', 'Setup'],
    ['teamcenter', 'Setup'],
    ['doors', 'Setup'],
    ['docproof', 'Setup'],
    ['numarator', 'Setup'],
    ['ai-chat', 'Setup'],
    ['office', 'Parsers'],
    ['ai', 'Local AI'],
    ['media', 'FFmpeg']
  ])('identifies the setup dependency for %s before live checks', (id, stage) => {
    expect(integrationDiagnostic(item(id))).toMatchObject({ stage, detail: expect.any(String) })
  })

  it('uses the measured AI dependency when the catalog only reports incomplete setup', () => {
    const health = {
      status: 'not_configured',
      stage: 'Models',
      detail: 'One or more local AI models are missing.',
      checked_at: null,
      latency_ms: null,
      source: 'live'
    } as const
    expect(integrationDiagnostic(item('ai', { health }))).toEqual({
      stage: 'Models',
      detail: health.detail
    })
  })

  it('leaves a configured chat service without a live probe clear of fault markers', () => {
    expect(
      integrationDiagnostic(item('ai-chat', { configured: true, status: 'ready' }))
    ).toBeUndefined()
  })
})
