// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import source from '../../../fixtures/workflow-contract.json?raw'
import type { ApiErrorPayload } from '@/shared/api/apiError'
import type { ActionCenterResponse } from '@/features/attention/api/actionCenter'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import { attentionLabels, normalizeActionCenter } from '@/features/attention/api/actionCenter'
import ActionCenter from '@/features/attention/components/ActionCenter.vue'
const fixture = JSON.parse(source) as {
  attention: ActionCenterResponse & { first_task: { label: string; path: string } }
  integration_errors: Array<{ status: number; error: ApiErrorPayload }>
}
const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const push = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getUser: { id: 1 } })
}))
const Slot = {
  template:
    '<div><slot /><slot name="header" /><slot name="header-extra"/><slot name="action"/></div>'
}
const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ActionCenter, {
    global: {
      stubs: {
        NTag: Slot,
        NText: Slot,
        NSpin: Slot,
        NAlert: Slot,
        NList: Slot,
        NListItem: { template: '<section data-contract-row><slot /></section>' },
        NThing: Slot,
        NSpace: Slot,
        NFlex: Slot,
        NCard: Slot,
        NButton: { template: '<button><slot /></button>' },
        NSkeleton: true
      }
    }
  })
  wrappers.push(wrapper)
  return wrapper
}
beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  window.$message = { success: vi.fn(), error: vi.fn() } as unknown as typeof window.$message
  window.$dialog = { warning: vi.fn() } as unknown as typeof window.$dialog
})
afterEach(() => wrappers.splice(0).forEach((wrapper) => wrapper.unmount()))

it('renders every server-produced kind, opens its deep link, and posts both actions', async () => {
  const data = normalizeActionCenter(fixture.attention)
  http.get.mockResolvedValue({ data: fixture.attention })
  http.post.mockResolvedValue({})
  const wrapper = render()
  await flushPromises()
  expect(http.get.mock.lastCall![1].params.first_task).toBe(true)
  await wrapper
    .findAll('button')
    .find((b) => b.text() === data.first_task!.label)!
    .trigger('click')
  expect(push).toHaveBeenCalledWith(data.first_task!.path)
  expect(new Set(data.items.map((item) => item.kind))).toEqual(
    new Set(Object.keys(attentionLabels))
  )
  for (const item of data.items) {
    // Use the rendered order of the transported items; two review kinds share identical guidance.
    const at = data.items.indexOf(item)
    const findRow = () => wrapper.findAll('[data-contract-row]')[at]
    expect(findRow().text()).toContain(attentionLabels[item.kind])
    const button = (label: string) =>
      findRow()
        .findAll('button')
        .find((b) => b.text() === label)!
    await button(item.action_label).trigger('click')
    expect(push).toHaveBeenLastCalledWith(item.action_path)
    await button('Snooze 24h').trigger('click')
    await flushPromises()
    expect(http.post).toHaveBeenLastCalledWith('attention/decisions/', {
      item_id: item.id,
      action: 'snooze'
    })
    await button('Dismiss').trigger('click')
    await vi.mocked(window.$dialog.warning).mock.lastCall![0].onPositiveClick!(
      new MouseEvent('click')
    )
    await flushPromises()
    expect(http.post).toHaveBeenLastCalledWith('attention/decisions/', {
      item_id: item.id,
      action: 'dismiss'
    })
  }
})

it('omits the onboarding request for returning users', async () => {
  localStorage.setItem('quick_commands:1', JSON.stringify(['/jobs']))
  http.get.mockResolvedValue({ data: { ...fixture.attention, first_task: undefined } })
  const wrapper = render()
  await flushPromises()
  expect(http.get.mock.lastCall![1].params.first_task).toBeUndefined()
  expect(wrapper.text()).not.toContain(fixture.attention.first_task.label)
})

it.each(fixture.integration_errors)(
  'renders the sanitized backend recovery message for $error.code',
  async ({ error }) => {
    const cause = { response: { data: error } }
    http.get.mockRejectedValue(cause)
    const wrapper = render()
    await flushPromises()
    expect(getApiErrorCode(cause)).toBe(error.code)
    expect(wrapper.text()).toContain(formatApiError(cause))
    expect(wrapper.text()).toContain(error.detail)
    expect(wrapper.text()).toContain(error.recovery_hint!)
    expect(wrapper.text()).toContain(error.request_id!)
  }
)

it('rejects unknown item kinds and invalid action paths', () => {
  const sample = fixture.attention.items[0]
  for (const change of [{ kind: 'irrelevant' }, { action_path: '//external.example' }]) {
    expect(() =>
      normalizeActionCenter({ ...fixture.attention, items: [{ ...sample, ...change }] })
    ).toThrow()
  }
})
