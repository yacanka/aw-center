import { describe, expect, it } from 'vitest'
import { readCommand } from '@/features/mermaid/renderer/commands'

const parent = {} as Window
const origin = 'https://aw.example'
const channel = 'renderer'
const render = { type: 'render', revision: 4, theme: 'studio', code: 'graph LR' }
const invalidate = { type: 'invalidate', revision: 4, clear: true }
const download = {
  type: 'export',
  revision: 4,
  requestId: 'request',
  format: 'png',
  factor: 2,
  transparent: false
}
function read(data: object, source = parent, from = origin) {
  return readCommand(
    { source, origin: from, data: { channel, ...data } },
    parent,
    origin,
    channel,
    4
  )
}

describe('renderer commands', () => {
  it('requires the expected parent, origin and channel together', () => {
    expect(read(render, {} as Window)).toBeNull()
    expect(read(render, parent, 'https://other.example')).toBeNull()
    expect(read({ ...render, channel: 'other' })).toBeNull()
  })

  it.each([render, invalidate])('accepts only current or newer $type revisions', (command) => {
    for (const revision of [3, '4', 4.5, Number.MAX_SAFE_INTEGER + 1])
      expect(read({ ...command, revision })).toBeNull()
    for (const revision of [4, 5])
      expect(read({ ...command, revision })).toMatchObject({ ...command, revision })
  })

  it('passes stale exports through for a correlated export-error response', () => {
    expect(read({ ...download, revision: 3 })).toMatchObject({ ...download, revision: 3 })
  })

  it.each(['in', 'out', 'fit', 'actual'])('accepts %s without a revision', (action) => {
    expect(read({ type: 'view', action })).toMatchObject({ type: 'view', action })
  })

  it.each([
    { ...render, code: 1 },
    { ...render, theme: 'other' },
    { ...download, requestId: 1 },
    { ...download, revision: '4' },
    { ...download, factor: 4 },
    { ...download, transparent: 0 },
    { ...download, format: 'jpeg' },
    { type: 'view', action: 'other' },
    { type: 'unknown' }
  ])('rejects malformed %o', (command) => {
    expect(read(command)).toBeNull()
  })
})
