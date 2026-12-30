import { effectScope, ref } from 'vue'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createFollowMonitor } from '@/features/compliance/composables/useFollowMonitor'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
const project = {
  project: 'alpha',
  can_integrate: true,
  issue_check_providers: ['docproof', 'teamcenter']
}
const first = { ...project, id: 'one', document_no: 'D-01', cover_page_no: 'C-1' }
const second = { ...project, id: 'two', document_no: 'D-02', cover_page_no: 'C-1' }
const page = (results: unknown[], next: string | null = null, count = results.length) => ({
  data: { results, count, next, previous: null }
})
const scope = () => {
  const user = ref<number>()
  const session = effectScope()
  const monitor = session.run(() => createFollowMonitor(() => user.value))!
  return { user, monitor, session }
}
const result = (number: string) => ({
  data: { number, issue: 'A', in_work: ['B'], checked_at: '2026-11-24T09:00:00Z', error: null }
})
beforeEach(() => {
  vi.resetAllMocks()
  vi.useFakeTimers()
  http.get.mockResolvedValue(page([first]))
  http.post.mockImplementation(async (_, target) => result(target.number))
})
afterEach(() => vi.useRealTimers())

it('isolates identical numbers by project and scans only the enabled providers', async () => {
  http.get.mockResolvedValue(
    page([
      { ...first, issue_check_providers: ['docproof'] },
      { ...first, id: 'two', project: 'beta', issue_check_providers: ['teamcenter'] },
      { ...first, id: 'three', project: 'closed', issue_check_providers: [] }
    ])
  )
  const { user, monitor, session } = scope()
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  const calls = http.post.mock.calls.map(
    ([, request]) => request.follow_id + ':' + request.provider
  )
  expect(calls.sort()).toEqual(['one:docproof', 'one:docproof', 'two:teamcenter', 'two:teamcenter'])
  const signal = new AbortController().signal
  expect(await monitor.manual('beta', 'docproof', 'D-01', signal)).toBeUndefined()
  expect(await monitor.manual('beta', 'teamcenter', 'D-01', signal)).toMatchObject({ issue: 'A' })
  expect(http.post.mock.calls.at(-1)?.[1].follow_id).toBe('two')
  session.stop()
})

it('identifies the disconnected provider once and forgets it on account change', async () => {
  http.post.mockImplementation(async (_, target) => ({
    data: {
      ...result(target.number).data,
      error: target.provider === 'teamcenter' ? 'Connection required' : null
    }
  }))
  const { user, monitor, session } = scope()
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  expect(monitor.status('alpha', ['docproof', 'teamcenter']).disconnectedProviders).toEqual([
    'teamcenter'
  ])
  expect(monitor.status('alpha', ['docproof', 'teamcenter']).unavailable).toBe(true)
  expect(monitor.status('alpha', ['docproof']).unavailable).toBe(false)
  expect(monitor.status('alpha', []).disconnectedProviders).toEqual([])
  expect(monitor.status('beta', ['teamcenter']).unavailable).toBe(false)
  user.value = undefined
  expect(monitor.status('alpha', ['docproof', 'teamcenter']).disconnectedProviders).toEqual([])
  session.stop()
})

it('only scans signed-in eligible accounts, deduplicates covers across pages, and stops on logout', async () => {
  http.get
    .mockResolvedValueOnce(page([first], 'next', 2))
    .mockResolvedValueOnce(page([second], null, 2))
  const { user, monitor, session } = scope()
  expect(http.get).not.toHaveBeenCalled()
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  expect(http.get).toHaveBeenCalledTimes(2)
  const requests = http.post.mock.calls.map(([, request]) => request)
  expect(requests).toHaveLength(6)
  expect(requests.filter((item) => item.target === 'cover')).toEqual(
    ['docproof', 'teamcenter'].map((provider) => ({
      follow_id: 'one',
      target: 'cover',
      number: 'C-1',
      provider,
      manual: false
    }))
  )
  expect(monitor.attentionVersion.value).toBe(1)
  await vi.advanceTimersByTimeAsync(30 * 60 * 1000 - 1)
  expect(http.get).toHaveBeenCalledTimes(2)
  await vi.advanceTimersByTimeAsync(1)
  expect(http.get).toHaveBeenCalledTimes(3)
  user.value = undefined
  await vi.advanceTimersByTimeAsync(30 * 60 * 1000)
  expect(http.get).toHaveBeenCalledTimes(3)
  expect(
    await monitor.manual('alpha', 'docproof', 'D-01', new AbortController().signal)
  ).toBeUndefined()
  session.stop()
})

it('uses a personal check only on a matching number and keeps other providers working after failure', async () => {
  http.post.mockRejectedValueOnce(new Error('Service unavailable'))
  const { user, monitor, session } = scope()
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  expect(monitor.status('alpha', ['docproof', 'teamcenter']).unavailable).toBe(true)
  expect(http.post).toHaveBeenCalledTimes(4)
  const signal = new AbortController().signal
  expect(await monitor.manual('alpha', 'docproof', 'other', signal)).toBeUndefined()
  const releasedAt = '2026-10-25T23:05:00-04:00'
  http.post.mockResolvedValueOnce({
    data: { number: 'D-01', issue: 'A', in_work: ['B'], released_at: releasedAt }
  })
  const result = await monitor.manual('alpha', 'teamcenter', 'D-01', signal)
  expect(http.post).toHaveBeenLastCalledWith(
    'compliance/follows/check/',
    { follow_id: 'one', target: 'document', number: 'D-01', provider: 'teamcenter', manual: true },
    expect.objectContaining({ signal })
  )
  expect(result).toMatchObject({ issue: 'A', inWork: ['B'], releasedAt })
  session.stop()
})

it('fences a late follow list when the signed-in account changes', async () => {
  const pending = Promise.withResolvers<unknown>()
  http.get.mockReturnValueOnce(pending.promise).mockResolvedValueOnce(page([]))
  const { user, monitor, session } = scope()
  user.value = 1
  const signal = http.get.mock.calls[0][1].signal
  user.value = 2
  expect(signal.aborted).toBe(true)
  pending.resolve(page([first]))
  await vi.advanceTimersByTimeAsync(0)
  expect(http.post).not.toHaveBeenCalled()
  expect(
    await monitor.manual('alpha', 'docproof', 'D-01', new AbortController().signal)
  ).toBeUndefined()
  session.stop()
})

it('shares a pending scheduled lookup with a simultaneous manual check', async () => {
  const pending = Promise.withResolvers<unknown>()
  http.post.mockReturnValueOnce(pending.promise)
  const { user, monitor, session } = scope()
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  const manual = monitor.manual('alpha', 'docproof', 'D-01', new AbortController().signal)
  expect(http.post).toHaveBeenCalledTimes(4)
  pending.resolve(result('D-01'))
  expect(await manual).toMatchObject({ issue: 'A' })
  expect(http.post).toHaveBeenCalledTimes(4)
  session.stop()
})

it('refreshes delivery alerts for a numberless follow without contacting a vendor', async () => {
  const { user, monitor, session } = scope()
  http.get.mockResolvedValue(page([{ id: 'one', document_no: null, cover_page_no: '' }]))
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  expect(monitor.attentionVersion.value).toBe(1)
  http.get.mockResolvedValue(page([]))
  await monitor.refresh()
  expect(monitor.attentionVersion.value).toBe(2)
  expect(http.post).not.toHaveBeenCalled()
  session.stop()
})

it('retries failed list requests on the next poll and allows direct lookups meanwhile', async () => {
  const { user, monitor, session } = scope()
  http.get.mockRejectedValueOnce(new Error('List unavailable'))
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  expect(monitor.status('alpha', ['docproof', 'teamcenter']).unavailable).toBe(true)
  expect(
    await monitor.manual('alpha', 'docproof', 'D-01', new AbortController().signal)
  ).toBeUndefined()
  await vi.advanceTimersByTimeAsync(30 * 60 * 1000)
  expect(monitor.status('alpha', ['docproof', 'teamcenter']).unavailable).toBe(false)
  expect(http.post).toHaveBeenCalledTimes(4)
  session.stop()
})

it('discards results of a manual lookup when the account changes', async () => {
  const { user, monitor, session } = scope()
  user.value = 1
  await vi.advanceTimersByTimeAsync(0)
  const pending = Promise.withResolvers<unknown>()
  http.post.mockReturnValueOnce(pending.promise)
  const manual = monitor.manual('alpha', 'docproof', 'D-01', new AbortController().signal)
  user.value = undefined
  pending.resolve(result('D-01'))
  expect(await manual).toMatchObject({ issue: null, error: 'Lookup failed' })
  expect(monitor.attentionVersion.value).toBe(1)
  session.stop()
})
