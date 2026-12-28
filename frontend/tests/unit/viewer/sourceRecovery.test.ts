// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { readSource } from '@/viewer/api'

afterEach(() => {
  document.head.querySelector('meta[name="dashboard-session"]')?.remove()
  vi.unstubAllGlobals()
})

it('keeps arbitrary source details out of both errors and last-known-source warnings', async () => {
  const session = document.createElement('meta')
  session.name = 'dashboard-session'
  session.content = 'fixture'
  document.head.append(session)
  const detail = 'private/database/path'
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ detail }, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ projects: [], warning: detail }))
  vi.stubGlobal('fetch', fetch)
  const signal = new AbortController().signal
  await expect(readSource(signal, true)).rejects.toThrow('Kaynağı yenileyin')
  const result = await readSource(signal)
  expect(result.warning).not.toContain(detail)
  expect(result.warning).toContain('Kaynağı yenileyin')
  expect(fetch).toHaveBeenCalledTimes(2)
})
