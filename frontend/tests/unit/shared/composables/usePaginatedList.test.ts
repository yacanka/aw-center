import { effectScope, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { usePaginatedList } from '@/shared/composables/usePaginatedList'

const invalidPage = {
  response: { status: 404, data: { code: 'NOT_FOUND', detail: 'Invalid page.' } }
}

describe('usePaginatedList', () => {
  it('retries one invalid page, keeping loading and errors owned by the newest request', async () => {
    const scope = effectScope()
    let reject!: (error: unknown) => void
    const delayed = new Promise<never>((_resolve, fail) => {
      reject = fail
    })
    const fetchPage = vi
      .fn()
      .mockRejectedValueOnce(invalidPage)
      .mockReturnValueOnce(delayed)
      .mockResolvedValueOnce({ results: ['current'], count: 12, previous: '?page=1' })
    const onError = vi.fn()
    const list = scope.run(() => usePaginatedList(fetchPage, { pageSize: 10, onError }))!
    list.currentPage.value = 3
    const first = list.load()
    await vi.waitFor(() => expect(fetchPage).toHaveBeenCalledTimes(2))
    expect(fetchPage).toHaveBeenLastCalledWith(1, 10)
    expect(list.loading.value).toBe(true)
    list.currentPage.value = 2
    await list.load()
    reject(invalidPage)
    await first
    expect(list.currentPage.value).toBe(2)
    expect(list.items.value).toEqual(['current'])
    expect(list.pagination.value).toEqual({ count: 12, next: null, previous: '?page=1' })
    expect(list.loading.value).toBe(false)
    expect(onError).not.toHaveBeenCalled()
    scope.stop()
  })

  it('clamps an empty page and reports an unrelated 404 only once, then recovers', async () => {
    const scope = effectScope()
    const errorMessage = ref('')
    const fetchPage = vi
      .fn()
      .mockResolvedValueOnce({ results: [], count: 11 })
      .mockResolvedValueOnce({ results: ['last'], count: 11 })
      .mockRejectedValueOnce({
        response: { status: 404, data: { code: 'NOT_FOUND', detail: 'Missing project.' } }
      })
      .mockResolvedValueOnce({ results: ['later'], count: 11 })
    const list = scope.run(() => usePaginatedList(fetchPage, { errorMessage }))!
    list.currentPage.value = 4
    await list.load()
    expect(fetchPage.mock.calls).toEqual([
      [4, 10],
      [2, 10]
    ])
    expect(list.currentPage.value).toBe(2)
    expect(list.total.value).toBe(11)
    expect(list.items.value).toEqual(['last'])
    await list.load()
    expect(fetchPage).toHaveBeenCalledTimes(3)
    expect(errorMessage.value).toEqual('Missing project.')
    expect(list.loading.value).toBe(false)
    await list.load()
    expect(errorMessage.value).toEqual('')
    expect(list.items.value).toEqual(['later'])
    scope.stop()
  })

  it('invalidates pending reads on reset and stops requesting pages after disposal', async () => {
    const scope = effectScope()
    const fetchPage = vi.fn(async () => ({ results: [5], count: 12 }))
    const list = scope.run(() => usePaginatedList(fetchPage))!
    list.currentPage.value = 2
    const loading = list.load()
    list.clear()
    await loading
    expect(list.items.value).toEqual([])
    expect(list.total.value).toBe(0)
    expect(list.loading.value).toBe(false)
    expect(list.currentPage.value).toBe(1)
    scope.stop()
    await list.load()
    expect(fetchPage).toHaveBeenCalledTimes(1)
  })
})
