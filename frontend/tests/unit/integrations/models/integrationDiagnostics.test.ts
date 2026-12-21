import { describe, expect, it } from 'vitest'
import type { IntegrationItem } from '@/features/integrations/api/integrationHub'
import {
  integrationCardState,
  integrationDiagnostic
} from '@/features/integrations/models/integrationDiagnostics'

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

describe('Integration Hub card state', () => {
  const jira = item('jira', { configured: true, status: 'ready', route: '/jira' })
  const health = { detail: '', checked_at: null, latency_ms: null, source: 'live' } as const

  it.each([
    ['checking', 'pending'],
    ['disconnected', 'pending'],
    ['connected', 'ready']
  ] as const)('maps a %s JIRA session to %s', (connection, status) => {
    expect(integrationCardState(jira, connection)).toMatchObject({
      status,
      openRoute: status === 'ready' ? '/jira' : null
    })
  })

  it('distinguishes missing account access from a service outage', () => {
    const docproof = item('docproof', {
      configured: true,
      status: 'ready',
      connection: { mode: 'personal', state: 'disconnected', version: 1, can_connect: false }
    })
    expect(integrationCardState(docproof, undefined).status).toBe('pending')
    expect(
      integrationCardState(
        {
          ...docproof,
          health: { ...health, status: 'unavailable' }
        },
        undefined
      ).status
    ).toBe('error')
  })

  it.each([
    ['not_configured', 'setup'],
    ['checking', 'pending'],
    ['degraded', 'error'],
    ['unavailable', 'error']
  ] as const)('blocks a connected session when health is %s', (status, expected) => {
    const result = integrationCardState({ ...jira, health: { ...health, status } }, 'connected')
    expect(result).toMatchObject({ status: expected, openRoute: null })
  })

  it('requires configuration even if the catalog includes a route and a saved session', () => {
    expect(integrationCardState({ ...jira, configured: false }, 'connected')).toMatchObject({
      status: 'setup',
      openRoute: null
    })
  })

  it('keeps a connected chat service ready without a destination or live check', () => {
    const chat = item('ai-chat', {
      configured: true,
      status: 'ready',
      connection: { mode: 'personal', state: 'disconnected', version: 1, can_connect: true }
    })
    expect(integrationCardState(chat, undefined).status).toBe('pending')
    expect(integrationCardState(chat, 'connected')).toMatchObject({
      status: 'ready',
      openRoute: null
    })
  })
})

describe('Integration Hub fault paths', () => {
  it.each([
    ['jira', 'Setup'],
    ['teamcenter', 'Setup'],
    ['doors', 'Setup'],
    ['docproof', 'Setup'],
    ['numarator', 'Setup'],
    ['ai-chat', 'Setup'],
    ['office', 'Parsers'],
    ['media', 'FFmpeg']
  ])('identifies the setup dependency for %s before live checks', (id, stage) => {
    expect(integrationDiagnostic(item(id))).toMatchObject({ stage, detail: expect.any(String) })
  })

  it('uses the measured parser dependency when the catalog only reports incomplete setup', () => {
    const health = {
      status: 'not_configured',
      stage: 'MSG parser',
      detail: 'The message parser is missing.',
      checked_at: null,
      latency_ms: null,
      source: 'live'
    } as const
    expect(integrationDiagnostic(item('office', { health }))).toEqual({
      stage: 'MSG parser',
      detail: health.detail
    })
  })

  it('leaves a configured chat service without a live probe clear of fault markers', () => {
    expect(
      integrationDiagnostic(item('ai-chat', { configured: true, status: 'ready' }))
    ).toBeUndefined()
  })
})
