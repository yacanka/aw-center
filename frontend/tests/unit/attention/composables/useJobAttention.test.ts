// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, ref, type VNode } from 'vue'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import {
  provideJobAttention,
  watchJobChanges
} from '@/features/attention/composables/useJobAttention'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const push = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
const cleanup: (() => void)[] = []
const event = (event_id: number) => ({
  event_id,
  job_id: '00000000-0000-0000-0000-' + String(event_id).padStart(12, '0'),
  status: 'failed',
  code: 'JOB_TIMEOUT'
})
const result = (cursor: number, ids: number[] = [], more = false) => ({
  data: { account: 71, baseline: 10, cursor, more, items: ids.map(event) }
})
let focused = true
beforeEach(() => {
  vi.resetAllMocks()
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  focused = true
  vi.spyOn(document, 'hasFocus').mockImplementation(() => focused)
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  vi.stubGlobal('BroadcastChannel', undefined)
})
afterEach(() => {
  cleanup.splice(0).forEach((stop) => stop())
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('retains the last cursor on outage and catches a late commit without replaying its neighbours', async () => {
  const changed = vi.fn()
  http.get
    .mockResolvedValueOnce(result(42, [42]))
    .mockRejectedValueOnce(new Error('Offline'))
    .mockResolvedValueOnce(result(45, [41, 42, 45], true))
    .mockResolvedValueOnce(result(60, [41, 42, 45]))
  cleanup.push(watchJobChanges(71, changed))
  await flushPromises()
  const first = http.get.mock.calls[0][1].params
  expect(first).toEqual({ elapsed_ms: expect.any(Number) })
  expect(changed).toHaveBeenCalledWith([event(42)])
  await vi.advanceTimersByTimeAsync(12000)
  expect(changed).toHaveBeenCalledOnce()
  window.dispatchEvent(new Event('online'))
  await flushPromises()
  expect(http.get.mock.lastCall![1].params).toEqual({ after: 26 })
  expect(changed).toHaveBeenLastCalledWith([event(41), event(45)])
  await vi.advanceTimersByTimeAsync(500)
  expect(http.get).toHaveBeenCalledTimes(4)
  expect(changed).toHaveBeenCalledTimes(2)
  expect(http.post).not.toHaveBeenCalled()
})

it('stops reads on blur, ignores stale replies and drops responses for another account', async () => {
  const changed = vi.fn()
  let resolve!: (value: unknown) => void
  http.get
    .mockReturnValueOnce(
      new Promise((accept) => {
        resolve = accept
      })
    )
    .mockResolvedValueOnce({ data: { ...result(30, [30]).data, account: 72 } })
  cleanup.push(watchJobChanges(71, changed))
  focused = false
  window.dispatchEvent(new Event('blur'))
  expect(http.get.mock.calls[0][1].signal.aborted).toBe(true)
  resolve(result(29, [29]))
  await vi.advanceTimersByTimeAsync(24000)
  expect(http.get).toHaveBeenCalledOnce()
  focused = true
  window.dispatchEvent(new Event('focus'))
  await vi.advanceTimersByTimeAsync(24000)
  expect(http.get).toHaveBeenCalledTimes(2)
  expect(changed).not.toHaveBeenCalled()
})

it('shares only positions so another focused tab does not repeat the same notice', async () => {
  const channels: Channel[] = []
  const messages: unknown[] = []
  class Channel {
    onmessage?: (value: { data: unknown }) => void
    constructor() {
      channels.push(this)
    }
    postMessage(data: unknown) {
      messages.push(data)
      channels.forEach((other) => {
        if (other !== this) other.onmessage?.({ data })
      })
    }
    close() {}
  }
  vi.stubGlobal('BroadcastChannel', Channel)
  const first = vi.fn(),
    second = vi.fn()
  http.get.mockResolvedValue(result(55, [55]))
  cleanup.push(watchJobChanges(71, first))
  await flushPromises()
  expect(first).toHaveBeenCalledOnce()
  cleanup.push(watchJobChanges(71, second))
  await flushPromises()
  expect(second).not.toHaveBeenCalled()
  expect(messages.filter(Boolean)).toEqual(
    expect.arrayContaining([{ baseline: 10, cursor: 55, seen: [55] }])
  )
  expect(http.get.mock.lastCall![1].params).toEqual({ after: 39 })
  expect(JSON.stringify(messages)).not.toContain(event(55).job_id)
  expect(JSON.stringify(messages)).not.toContain('JOB_TIMEOUT')
})

it('suppresses a visible job and links one notification to the job or several to the complete filter', async () => {
  const account = ref<number>()
  const destroy = vi.fn()
  const warning = vi.fn().mockReturnValue({ destroy })
  window.$notification = { warning } as unknown as typeof window.$notification
  http.get
    .mockResolvedValueOnce(result(31, [31]))
    .mockResolvedValueOnce(result(32, [31, 32]))
    .mockResolvedValueOnce(result(34, [31, 32, 33, 34]))
  const wrapper = mount(
    defineComponent({
      setup() {
        provideJobAttention(() => account.value)
      },
      template: '<aside data-attention-job="' + event(31).job_id + '"></aside>'
    }),
    { attachTo: document.body }
  )
  cleanup.push(() => wrapper.unmount())
  vi.spyOn(wrapper.element, 'getBoundingClientRect').mockReturnValue(new DOMRect(2, 2, 100, 20))
  account.value = 71
  await flushPromises()
  expect(warning).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(12000)
  expect(warning).toHaveBeenCalledOnce()
  const single = warning.mock.lastCall![0]
  const action = single.action() as VNode
  action.props!.onClick()
  expect(push).toHaveBeenCalledWith({ name: 'jobs', query: { job: event(32).job_id } })
  single.onAfterLeave()
  await vi.advanceTimersByTimeAsync(12000)
  expect(warning).toHaveBeenCalledTimes(2)
  const multiple = warning.mock.lastCall![0].action() as VNode
  multiple.props!.onClick()
  expect(push).toHaveBeenLastCalledWith({ name: 'jobs', query: { status: 'attention' } })
  account.value = undefined
  expect(destroy).toHaveBeenCalled()
  multiple.props!.onClick()
  await vi.advanceTimersByTimeAsync(24000)
  expect(push).toHaveBeenCalledTimes(2)
  expect(http.get).toHaveBeenCalledTimes(3)
  expect(http.post).not.toHaveBeenCalled()
})
