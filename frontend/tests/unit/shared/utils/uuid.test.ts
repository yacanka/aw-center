import { afterEach, expect, it, vi } from 'vitest'
import { createUuid } from '@/shared/utils/uuid'

afterEach(() => vi.unstubAllGlobals())

it('prefers the browser UUID implementation', () => {
  vi.stubGlobal('crypto', { randomUUID: () => 'native-result' })
  expect(createUuid()).toBe('native-result')
})

it('uses cryptographic bytes and sets the version and variant on HTTP LAN origins', () => {
  const getRandomValues = vi.fn((bytes: Uint8Array) => bytes.fill(255))
  vi.stubGlobal('crypto', { getRandomValues })
  expect(createUuid()).toBe('ffffffff-ffff-4fff-bfff-ffffffffffff')
  getRandomValues.mockImplementation((bytes) => bytes.fill(0))
  expect(createUuid()).toBe('00000000-0000-4000-8000-000000000000')
  expect(getRandomValues).toHaveBeenCalledTimes(2)
})

it('never falls back to weak randomness', () => {
  vi.stubGlobal('crypto', {})
  expect(createUuid).toThrow()
})
