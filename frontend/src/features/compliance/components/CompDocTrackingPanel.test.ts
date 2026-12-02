// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import type { ICompDoc } from '../models/compdocs'
import CompDocTrackingPanel from './CompDocTrackingPanel.vue'
import CompDocTrackingPreferences from './CompDocTrackingPreferences.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
const Slot = { template: '<div><slot /></div>' }

it('keeps the dirty selection across tabs and a conflict until explicitly saved on leave', async () => {
  const baseline = {
    responsible_mode: 'automatic',
    responsible_person_ids: [],
    notification_events: [],
    notification_enabled: false,
    responsible_options: [],
    version: 1
  }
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
    global: {
      stubs: {
        CompDocTrackingPreferences: true,
        NSpin: Slot,
        NSpace: Slot,
        NAlert: Slot,
        NFlex: Slot,
        NTag: Slot,
        NCard: Slot,
        NText: Slot,
        NButton: { template: '<button><slot /></button>' }
      }
    }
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
