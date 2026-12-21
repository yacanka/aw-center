import { describe, expect, it, vi } from 'vitest'
import {
  clampPage,
  fetchAllPages,
  getPaginatedResults,
  isPaginatedResponse
} from '@/shared/services/pagination'

describe('canonical pagination contract', () => {
  it('accepts the bounded DRF response shape', () => {
    const payload = { count: 1, next: null, previous: null, results: [{ id: 1 }] }

    expect(isPaginatedResponse(payload)).toBe(true)
    expect(getPaginatedResults<{ id: number }>(payload)).toEqual([{ id: 1 }])
  })

  it('does not adapt a retired top-level list response', () => {
    expect(getPaginatedResults([{ id: 1 }])).toEqual([])
  })
})

describe('read complete catalogs', () => {
  const first = {
    count: 3,
    results: [1, 2],
    next: 'https://example.test/api/items/?page=2',
    previous: null
  }
  it('requests consecutive page numbers and returns complete ordered results', async () => {
    const fetchPage = vi
      .fn()
      .mockResolvedValueOnce(first)
      .mockResolvedValueOnce({
        count: 3,
        results: [3],
        next: null,
        previous: '?page=1'
      })
    await expect(fetchAllPages<number>(fetchPage)).resolves.toEqual([1, 2, 3])
    expect(fetchPage.mock.calls).toEqual([[1], [2]])
  })

  it.each([
    [],
    { ...first, next: null },
    { ...first, results: [] },
    { ...first, next: 3 },
    { ...first, count: -2 }
  ])('rejects malformed or incomplete results %#', async (payload) => {
    await expect(fetchAllPages(async () => payload)).rejects.toThrow()
  })

  it('rejects cyclic continuation links instead of looping', async () => {
    const fetchPage = vi.fn().mockResolvedValue({ ...first, count: 20 })
    await expect(fetchAllPages(fetchPage)).rejects.toThrow()
    expect(fetchPage).toHaveBeenCalledTimes(2)
  })

  it('stops before loading more results when the consumer is stale', async () => {
    let active = true
    const fetchPage = vi.fn(async () => {
      active = false
      return first
    })
    await expect(fetchAllPages(fetchPage, () => active)).rejects.toMatchObject({
      name: 'AbortError'
    })
    expect(fetchPage).toHaveBeenCalledTimes(1)
  })

  it('clamps to the last usable page after mutations including an empty list', () => {
    expect(clampPage(4, 20, 10)).toBe(2)
    expect(clampPage(1, 0, 10)).toBe(1)
    expect(clampPage(2, 21, 10)).toBe(2)
  })
})
