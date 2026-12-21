import { effectScope } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import { usePolling } from '@/shared/composables/usePolling'

afterEach(() => vi.useRealTimers())

it('keeps a single pending read and cannot be rearmed after disposal', async () => {
  vi.useFakeTimers()
  const scope = effectScope()
  const read = vi.fn(async () => {})
  const polling = scope.run(() => usePolling(read, 10))!
  polling.schedule(true)
  polling.schedule(true)
  await vi.advanceTimersByTimeAsync(30)
  expect(read).toHaveBeenCalledTimes(1)
  polling.schedule(true)
  polling.schedule(false)
  await vi.advanceTimersByTimeAsync(10)
  expect(read).toHaveBeenCalledTimes(1)
  polling.schedule(true)
  scope.stop()
  polling.schedule(true)
  await vi.advanceTimersByTimeAsync(10)
  expect(read).toHaveBeenCalledTimes(1)
})
