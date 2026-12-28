// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { NFormItem, NSelect, NTable, NGi } from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import TeamcenterAgent from '@/features/tools/pages/teamcenter/TeamcenterAgent.vue'
import TeamcenterExplorer from '@/features/integrations/components/TeamcenterExplorer.vue'
import * as api from '@/features/integrations/api/teamcenter'

const session = vi.hoisted(() => ({ getUser: { is_staff: true, is_superuser: false } }))
vi.mock('@/features/session/stores/session', () => ({ useSessionStore: () => session }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: { review: 'owned-job' } }),
  useRouter: () => ({ push: vi.fn() })
}))
vi.mock('@/features/integrations/api/teamcenter', () => ({
  fetchTeamcenterStatus: vi.fn(),
  fetchTeamcenterProposal: vi.fn(),
  reviewTeamcenterUpdates: vi.fn(),
  enqueueTeamcenterPropertyUpdate: vi.fn(),
  searchTeamcenter: vi.fn()
}))

const global = {
  plugins: [naiveUi],
  components: { NFormItem, NSelect, NTable, NGi },
  stubs: { NTabs: true, NDescriptions: true, NDescriptionsItem: true }
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn()
  }))
  session.getUser.is_staff = true
  vi.mocked(api.fetchTeamcenterStatus).mockResolvedValue({
    configured: true,
    auth_mode: 'session',
    service_root: '',
    tls_verification_enabled: true
  })
})
afterEach(() => {
  vi.unstubAllGlobals()
})

it('narrows oversized searches without repeating a request or discarding the input', async () => {
  vi.mocked(api.searchTeamcenter).mockRejectedValue({
    response: { data: { code: 'TEAMCENTER_RESPONSE_TOO_LARGE', detail: 'Too many results.' } }
  })
  const page = mount(TeamcenterExplorer, {
    props: { disabled: false },
    global,
    attachTo: document.body
  })
  const input = page.get('input[aria-label="Full-text search"]')
  await input.setValue('assembly')
  await page.get('form').trigger('submit')
  await flushPromises()
  await page
    .findAll('button')
    .find((item) => item.text() === 'Narrow search')!
    .trigger('click')
  expect(document.activeElement).toBe(input.element)
  expect(input.element).toHaveProperty('value', 'assembly')
  expect(api.searchTeamcenter).toHaveBeenCalledTimes(1)
  page.unmount()
})

it('opens an uncertain proposal in read-only mode and distinguishes unverified rows', async () => {
  const updates = [{ object: { uid: 'one' }, properties: { title: ['Next'], state: ['Ready'] } }]
  vi.mocked(api.fetchTeamcenterProposal).mockResolvedValue(updates)
  vi.mocked(api.reviewTeamcenterUpdates).mockResolvedValue([
    { uid: 'one', field: 'title', current: ['Old'], proposed: ['Next'] },
    { uid: 'one', field: 'state', current: null, proposed: ['Ready'] }
  ])
  const page = mount(TeamcenterAgent, { global })
  await flushPromises()
  expect(api.fetchTeamcenterProposal).toHaveBeenCalledWith('owned-job')
  expect(api.reviewTeamcenterUpdates).toHaveBeenCalledWith(updates)
  expect(page.text()).toContain('Different')
  expect(page.text()).toContain('Not verified')
  expect(page.text()).not.toContain('Queue property update')
  await page
    .findAll('button')
    .find((item) => item.text() === 'Verify current values')!
    .trigger('click')
  expect(api.reviewTeamcenterUpdates).toHaveBeenCalledTimes(2)
  expect(api.enqueueTeamcenterPropertyUpdate).not.toHaveBeenCalled()
  page.unmount()
})

it('does not load a write proposal for a non-administrator', async () => {
  session.getUser.is_staff = false
  const page = mount(TeamcenterAgent, { global })
  await flushPromises()
  expect(api.fetchTeamcenterProposal).not.toHaveBeenCalled()
  expect(page.text()).not.toContain('Queue property update')
  expect(api.enqueueTeamcenterPropertyUpdate).not.toHaveBeenCalled()
  page.unmount()
})
