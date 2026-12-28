import { afterEach, expect, it, vi } from 'vitest'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { errorText, registerErrorLanguage } from '@/shared/api/errorLanguage'
import { cancelPendingReads, readWithRetry } from '@/shared/api/readWithRetry'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('uses the browser before sign-in, then the current account, without changing preferences', () => {
  vi.stubGlobal('window', { navigator: { language: 'tr-TR' } })
  let preference: string | undefined
  const clear = registerErrorLanguage(() => preference)
  try {
    const error = {
      code: 'JIRA_SESSION_INVALID',
      detail: 'JIRA session expired.',
      recovery_hint: 'Reconnect.'
    }
    expect(formatApiErrorFeedback(error)).toMatchObject({ hint: expect.stringMatching(/bağlan/i) })
    preference = 'en'
    expect(formatApiErrorFeedback(error)).toEqual({
      detail: error.detail,
      hint: error.recovery_hint
    })
    preference = 'tr'
    expect(
      formatApiErrorFeedback({ code: 'FORBIDDEN', reason: 'csrf', detail: 'Denied' })
    ).toMatchObject({ detail: expect.stringMatching(/oturum/i) })
    expect(errorText('Retry', 'Tekrar dene')).toBe('Tekrar dene')
    expect(
      JSON.stringify(formatApiErrorFeedback({ code: 'UNMAPPED', detail: 'unexpected debug text' }))
    ).not.toContain('unexpected')
  } finally {
    clear()
  }
})

it('hides diagnostics even if the gateway supplies a standard-looking payload', () => {
  for (const source of [
    new Error('Traceback (most recent call last): private'),
    { code: 'ERROR', detail: '<html>private</html>' },
    { code: 'ERROR', detail: 'Authorization: Bearer private' },
    new Error('C:\\data\\private.xlsx')
  ]) {
    expect(JSON.stringify(formatApiErrorFeedback(source))).not.toContain('private')
  }
})

it('only retries temporary read failures, backs off, and stops on recovery', async () => {
  vi.useFakeTimers()
  const read = vi
    .fn()
    .mockRejectedValueOnce({ response: { status: 503 } })
    .mockRejectedValueOnce({ code: 'ERR_NETWORK' })
    .mockResolvedValue('ok')
  const pending = readWithRetry(read)
  await vi.advanceTimersByTimeAsync(999)
  expect(read).toHaveBeenCalledTimes(1)
  await vi.advanceTimersByTimeAsync(3000)
  expect(read).toHaveBeenCalledTimes(2)
  await vi.advanceTimersByTimeAsync(1)
  await expect(pending).resolves.toBe('ok')
  expect(read).toHaveBeenCalledTimes(3)
})

it.each([400, 401, 403, 404, 409, 429, 500])(
  'does not retry %i without explicit permission',
  async (status) => {
    const problem = { response: { status } }
    const read = vi.fn().mockRejectedValue(problem)
    await expect(readWithRetry(read)).rejects.toBe(problem)
    expect(read).toHaveBeenCalledTimes(1)
  }
)

it('honors Retry-After, cancellation, and the retry budget', async () => {
  vi.useFakeTimers()
  const controller = new AbortController()
  const read = vi
    .fn()
    .mockRejectedValue({ response: { status: 503, headers: { 'retry-after': '4' } } })
  const result = expect(readWithRetry(read, controller.signal)).rejects.toMatchObject({
    name: 'AbortError'
  })
  await vi.advanceTimersByTimeAsync(3999)
  expect(read).toHaveBeenCalledTimes(1)
  controller.abort()
  await result
  await vi.runAllTimersAsync()
  expect(read).toHaveBeenCalledTimes(1)
  const failed = expect(readWithRetry(read)).rejects.toMatchObject({ response: { status: 503 } })
  await vi.runAllTimersAsync()
  await failed
  expect(read).toHaveBeenCalledTimes(4)
})

it('cancels pending reads on account changes and never repeats writes or downloads', async () => {
  vi.useFakeTimers()
  const read = vi.fn().mockRejectedValue({ response: { status: 502 } })
  const pending = expect(readWithRetry(read)).rejects.toMatchObject({ name: 'AbortError' })
  await vi.advanceTimersByTimeAsync(300)
  cancelPendingReads()
  await pending
  await vi.runAllTimersAsync()
  expect(read).toHaveBeenCalledOnce()
  for (const config of [
    { method: 'get', responseType: 'blob' },
    { method: 'post' },
    { method: 'patch' },
    { method: 'delete' }
  ]) {
    const error = { response: { status: 503 }, config }
    const operation = vi.fn().mockRejectedValue(error)
    await expect(readWithRetry(operation)).rejects.toBe(error)
    expect(operation).toHaveBeenCalledOnce()
  }
})
