// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { NList, NListItem, NSkeleton, NThing } from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import {
  fetchIntegrationCatalog,
  type IntegrationItem
} from '@/features/integrations/api/integrationHub'
import IntegrationExceptions from '@/app/components/home/IntegrationExceptions.vue'
vi.mock('@/features/integrations/api/integrationHub', () => ({ fetchIntegrationCatalog: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({}) }))
function item(id: string, status: 'unavailable' | 'available' | 'checking'): IntegrationItem {
  return {
    id,
    name: id,
    category: 'external',
    configured: true,
    status: 'ready',
    platform: 'windows',
    description: id,
    capabilities: [],
    route: null,
    health: { status, detail: id, source: 'cache', checked_at: null, latency_ms: null }
  }
}
it('shows a known failure while another check is pending and refreshes the outstanding result', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.mocked(fetchIntegrationCatalog)
    .mockResolvedValueOnce([
      item('Failed service', 'unavailable'),
      item('Pending service', 'checking')
    ])
    .mockResolvedValueOnce([
      item('Failed service', 'unavailable'),
      item('Pending service', 'available')
    ])
  const wrapper = mount(IntegrationExceptions, {
    global: { plugins: [naiveUi], components: { NList, NListItem, NSkeleton, NThing } }
  })
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('Failed service')
    expect(wrapper.text()).toContain('1 integration health check')
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(wrapper.text()).toContain('Failed service')
    expect(wrapper.text()).not.toContain('still refreshing')
  } finally {
    wrapper.unmount()
    vi.useRealTimers()
  }
})
