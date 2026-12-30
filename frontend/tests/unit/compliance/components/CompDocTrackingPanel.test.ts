// @vitest-environment jsdom
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import CompDocTrackingPanel from '@/features/compliance/components/CompDocTrackingPanel.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), delete: vi.fn() }))
const refresh = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getPreferences: { language: 'tr' } })
}))
vi.mock('@/features/compliance/composables/useFollowMonitor', () => ({
  useFollowMonitor: () => ({
    refresh,
    status: () => ({ unavailable: false, disconnectedProviders: [] })
  })
}))
const Slot = { template: '<div><slot /></div>' }
const stubs = {
  NSpin: Slot,
  NSpace: Slot,
  NAlert: Slot,
  NFlex: Slot,
  NCard: Slot,
  NText: Slot,
  NButton: { template: '<button><slot /></button>' }
}
const doc = (id: string) => ({ ...createEmptyCompdoc(), id, version: 3 })
function render(show = true) {
  return mount(CompDocTrackingPanel, {
    props: { project: 'sample', document: doc('first'), show, issueProviders: [] },
    global: { stubs }
  })
}

enableAutoUnmount(afterEach)
beforeEach(() => {
  vi.resetAllMocks()
  http.get.mockResolvedValue({ data: { following: false } })
  http.put.mockResolvedValue({ data: { following: true } })
  http.delete.mockResolvedValue({ status: 204 })
})

it('lets a viewer toggle their own follow without modifying the document', async () => {
  const panel = render()
  await flushPromises()
  const path = 'projects/sample/compliance-documents/first/follow/'
  expect(http.get).toHaveBeenCalledExactlyOnceWith(path)
  expect(panel.get('button').text()).toBe('Takip et')
  expect(panel.text()).toContain('Geciken teslimleri')
  expect(panel.text()).not.toContain('30 dakikada')
  await panel.setProps({ issueProviders: ['docproof'] })
  expect(panel.text()).toContain('30 dakikada')
  await panel.get('button').trigger('click')
  await flushPromises()
  expect(http.put).toHaveBeenCalledExactlyOnceWith(path, {})
  expect(panel.get('button').text()).toBe('Takibi bırak')
  expect(refresh).toHaveBeenCalledTimes(1)
  await panel.get('button').trigger('click')
  await flushPromises()
  expect(http.delete).toHaveBeenCalledExactlyOnceWith(path)
  expect(panel.get('button').text()).toBe('Takip et')
  expect(refresh).toHaveBeenCalledTimes(2)
  expect(panel.emitted('changed')).toBeUndefined()
})

it('does not show a successful follow if the write fails', async () => {
  http.put.mockRejectedValueOnce(new Error('Access changed'))
  const panel = render()
  await flushPromises()
  await panel.get('button').trigger('click')
  await flushPromises()
  expect(panel.text()).toContain('Access changed')
  expect(panel.get('button').text()).toBe('Takip et')
  expect(refresh).not.toHaveBeenCalled()
})

it('loads only the visible selection and ignores stale responses', async () => {
  const pending = Promise.withResolvers<unknown>()
  http.get.mockReturnValueOnce(pending.promise)
  const panel = render(false)
  expect(http.get).not.toHaveBeenCalled()
  await panel.setProps({ show: true, document: doc('second') })
  expect(http.get).toHaveBeenCalledExactlyOnceWith(expect.stringContaining('/second/follow/'))
  await panel.setProps({ document: doc('third') })
  pending.resolve({ data: { following: true } })
  await flushPromises()
  expect(panel.get('button').text()).toBe('Takip et')
})
