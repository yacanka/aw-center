// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import InlinePersonalIntegrationConnection from '@/features/integrations/components/InlinePersonalIntegrationConnection.vue'
import CompDocTrackingPanel from '@/features/compliance/components/CompDocTrackingPanel.vue'
import CompDocTrackingPreferences from '@/features/compliance/components/CompDocTrackingPreferences.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }))
const session = vi.hoisted(() => ({ getUser: { dashboard_only: false } }))
const router = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('@/features/session/stores/session', () => ({ useSessionStore: () => session }))
vi.mock('vue-router', async (original) => ({
  ...(await original<object>()),
  useRouter: () => router
}))
const Slot = { template: '<div><slot /></div>' }
const baseline = {
  responsible_mode: 'automatic',
  responsible_person_ids: [],
  notification_events: [],
  notification_enabled: false,
  responsible_options: [],
  version: 1
}
const stubs = {
  CompDocTrackingPreferences: true,
  InlinePersonalIntegrationConnection: true,
  NSpin: Slot,
  NSpace: Slot,
  NAlert: Slot,
  NFlex: Slot,
  NTag: Slot,
  NCard: Slot,
  NText: Slot,
  NButton: { template: '<button><slot /></button>' }
}

it('keeps the dirty selection across tabs and a conflict until explicitly saved on leave', async () => {
  const draft = {
    ...baseline,
    responsible_mode: 'custom',
    responsible_person_ids: [13],
    notification_enabled: true
  }
  http.get
    .mockResolvedValueOnce({ data: baseline })
    .mockResolvedValueOnce({ data: { ...baseline, version: 2 } })
  http.put
    .mockRejectedValueOnce({ response: { data: { detail: 'Stale', code: 'VERSION_CONFLICT' } } })
    .mockResolvedValueOnce({ data: { ...draft, version: 3 } })
  window.$dialog = { warning: vi.fn() } as unknown as typeof window.$dialog
  window.$message = { success: vi.fn() } as unknown as typeof window.$message
  const panel = mount(CompDocTrackingPanel, {
    props: { project: 'ozgur', document: { id: 'doc' } as ICompDoc, show: true, canEdit: true },
    global: { stubs }
  })
  await flushPromises()
  panel.findComponent(CompDocTrackingPreferences).vm.$emit('change', draft)
  await panel.setProps({ show: false })
  await panel.setProps({ show: true })
  expect(http.get).toHaveBeenCalledTimes(1)
  const leave = panel.vm.confirmLeave()
  await vi.mocked(window.$dialog.warning).mock.lastCall![0].onPositiveClick!(
    new MouseEvent('click')
  )
  expect(await leave).toBe(false)
  expect(panel.text()).toContain('Review your retained selections')
  const retry = panel.vm.confirmLeave()
  await vi.mocked(window.$dialog.warning).mock.lastCall![0].onPositiveClick!(
    new MouseEvent('click')
  )
  expect(await retry).toBe(true)
  expect(http.put.mock.lastCall![1]).toMatchObject({
    version: 2,
    responsible_person_ids: [13],
    notification_enabled: true
  })
  panel.unmount()
})

it('loads the newly visible tracking panel once when the selection also changes', async () => {
  http.get.mockClear().mockResolvedValue({ data: { ...baseline } })
  const panel = mount(CompDocTrackingPanel, {
    props: { project: 'ozgur', document: { id: 'first' } as ICompDoc, show: false, canEdit: true },
    global: { stubs }
  })
  try {
    expect(http.get).not.toHaveBeenCalled()
    await panel.setProps({ show: true, document: { id: 'second' } as ICompDoc })
    await flushPromises()
    expect(http.get).toHaveBeenCalledTimes(1)
    expect(http.get.mock.calls[0][0]).toContain('/second/tracking/')
  } finally {
    panel.unmount()
  }
})

it('does not apply a previous document’s discard confirmation to the current draft', async () => {
  http.get.mockResolvedValue({ data: { ...baseline } })
  window.$dialog = { warning: vi.fn() } as unknown as typeof window.$dialog
  const panel = mount(CompDocTrackingPanel, {
    props: { project: 'ozgur', document: { id: 'first' } as ICompDoc, show: true, canEdit: true },
    global: { stubs }
  })
  try {
    await flushPromises()
    const edit = () =>
      panel
        .getComponent(CompDocTrackingPreferences)
        .vm.$emit('change', { ...baseline, notification_enabled: true })
    edit()
    const leave = panel.vm.confirmLeave()
    const discard = vi.mocked(window.$dialog.warning).mock.lastCall![0].onNegativeClick!
    await panel.setProps({ document: { id: 'second' } as ICompDoc })
    await flushPromises()
    edit()
    await discard(new MouseEvent('click'))
    expect(await leave).toBe(false)
    expect(panel.text()).toContain('Save these preferences')
  } finally {
    panel.unmount()
  }
})

it('lets dashboard-only editors reconnect DocProof inside the tracking panel', async () => {
  session.getUser.dashboard_only = true
  http.get.mockResolvedValueOnce({ data: baseline })
  http.post.mockRejectedValueOnce({
    response: { data: { detail: 'Reconnect DocProof.', code: 'INTEGRATION_CONNECTION_REQUIRED' } }
  })
  const panel = mount(CompDocTrackingPanel, {
    props: { project: 'ozgur', document: { id: 'doc' } as ICompDoc, show: true, canEdit: true },
    global: { stubs }
  })
  await flushPromises()
  const inlineConnection = panel.getComponent(InlinePersonalIntegrationConnection)
  expect(inlineConnection.props('provider')).toBe('docproof')
  await panel
    .findAll('button')
    .find((button) => button.text() === 'Refresh')!
    .trigger('click')
  await flushPromises()
  expect(panel.text()).toContain('Reconnect DocProof.')
  expect(panel.text()).not.toContain('Connect DocProof')
  expect(router.push).not.toHaveBeenCalled()
  inlineConnection.vm.$emit('change', { state: 'connected', version: 2 })
  await flushPromises()
  expect(panel.text()).not.toContain('Reconnect DocProof.')
  panel.unmount()
  session.getUser.dashboard_only = false
})
