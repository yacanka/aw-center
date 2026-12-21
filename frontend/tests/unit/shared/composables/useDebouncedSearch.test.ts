import { effectScope, ref } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import { useDebouncedSearch } from '@/shared/composables/useDebouncedSearch'

afterEach(() => vi.useRealTimers())

it('invalidates pending reads synchronously and applies the latest filters only once', async () => {
  vi.useFakeTimers()
  const scope = effectScope()
  const name = ref('')
  const title = ref('')
  const invalidate = vi.fn()
  const search = vi.fn()
  const cancel = scope.run(() => useDebouncedSearch([name, title], search, { invalidate }))!
  name.value = 'one'
  expect(invalidate).toHaveBeenCalledOnce()
  await vi.advanceTimersByTimeAsync(200)
  title.value = 'two'
  await vi.advanceTimersByTimeAsync(249)
  expect(search).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(1)
  expect(search).toHaveBeenCalledOnce()
  name.value = 'three'
  cancel()
  await vi.advanceTimersByTimeAsync(300)
  expect(search).toHaveBeenCalledOnce()
  name.value = 'four'
  scope.stop()
  expect(vi.getTimerCount()).toBe(0)
})
