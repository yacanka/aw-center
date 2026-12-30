// @vitest-environment jsdom
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { NButton, NInput, NSelect } from 'naive-ui'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import CompDocActivity from '@/features/compliance/components/CompDocActivity.vue'
import CompDocTransitionPanel from '@/features/compliance/components/CompDocTransitionPanel.vue'
import CompDocWorkspace from '@/features/compliance/components/CompDocWorkspace.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
const session = reactive({ getUser: { id: 1, dashboard_only: false } })
vi.mock('@/features/session/stores/session', () => ({ useSessionStore: () => session }))
vi.mock('vue-router', async (original) => ({
  ...(await original<object>()),
  onBeforeRouteLeave: vi.fn(),
  onBeforeRouteUpdate: vi.fn()
}))

const Slot = { template: '<div><slot /></div>' }
const global = {
  components: { NButton, NInput, NSelect },
  stubs: {
    NSpin: Slot,
    NText: Slot,
    NAlert: Slot,
    NForm: Slot,
    NGrid: Slot,
    NFormItemGi: Slot,
    NDatePicker: true
  }
}
const document = (id: string, version = 1) => ({
  ...createEmptyCompdoc(),
  id,
  version,
  status: 'delayed'
})
const props = { show: true, project: 'project-one', document: document('first') }
const conflict = { response: { data: { code: 'VERSION_CONFLICT', detail: 'Stale version' } } }

enableAutoUnmount(afterEach)
beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('$message', { success: vi.fn(), error: vi.fn() })
  http.get.mockImplementation(async (url: string) => {
    if (url.endsWith('/statuses/')) {
      return {
        data: [
          { value: 'to_be_issued', label: 'Pending' },
          { value: 'review', label: 'Review' }
        ]
      }
    }
    return { data: { count: 0, next: null, previous: null, results: [] } }
  })
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('resets activity pagination and ignores an older cursor page after switching documents', async () => {
  const pending = Promise.withResolvers<unknown>()
  const page = (actor: string, cursor: string | null = null) => ({
    data: {
      results: [{ type: 'workflow', at: '2026-03-12T12:00:00Z', data: { actor } }],
      next_cursor: cursor
    }
  })
  http.get
    .mockResolvedValueOnce(page('First', 'older'))
    .mockReturnValueOnce(pending.promise)
    .mockResolvedValueOnce(page('Second'))
  const panel = mount(CompDocActivity, {
    props,
    global: {
      ...global,
      stubs: {
        ...global.stubs,
        NEmpty: true,
        NTimeline: Slot,
        NTimelineItem: { props: ['title'], template: '<span>{{ title }}</span>' }
      }
    }
  })
  await flushPromises()
  await panel.getComponent(NButton).trigger('click')
  expect(http.get).toHaveBeenLastCalledWith(expect.stringContaining('/first/activity/'), {
    params: { cursor: 'older' }
  })
  await panel.setProps({ document: document('second') })
  pending.resolve(page('Older'))
  await flushPromises()
  expect(http.get).toHaveBeenLastCalledWith(expect.stringContaining('/second/activity/'), {
    params: { cursor: undefined }
  })
  expect(panel.text()).toBe('Second')
})

it('offers personal tracking and keeps dashboard-only DocProof access', async () => {
  const panel = mount(CompDocWorkspace, {
    props: { ...props, canEdit: true, canDelete: false, issueProviders: ['docproof'] },
    global: {
      ...global,
      stubs: {
        ...global.stubs,
        NDrawer: Slot,
        NDrawerContent: Slot,
        NTabs: Slot,
        NTabPane: Slot,
        NSpace: Slot,
        NFlex: Slot,
        NTag: Slot,
        NIcon: Slot,
        NEllipsis: Slot,
        NEmpty: Slot,
        NCard: Slot,
        NPagination: true,
        NTimeline: true,
        NTimelineItem: true,
        CompDocContextHelp: true,
        CompDocOverview: true,
        CompDocTrackingPanel: true,
        InlinePersonalIntegrationConnection: true,
        CompDocActivity: true
      }
    }
  })
  const tracking = () => panel.findComponent({ name: 'CompDocTrackingPanel' }).exists()
  expect(tracking()).toBe(true)
  session.getUser.dashboard_only = true
  await panel.setProps({ document: document('active') })
  expect(tracking()).toBe(false)
  expect(
    panel.getComponent({ name: 'InlinePersonalIntegrationConnection' }).props('provider')
  ).toBe('docproof')
  await panel.setProps({ issueProviders: [] })
  expect(panel.findComponent({ name: 'InlinePersonalIntegrationConnection' }).exists()).toBe(false)
  session.getUser.dashboard_only = false
  await flushPromises()
  expect(tracking()).toBe(true)
  expect(http.get).not.toHaveBeenCalled()
})

async function transition() {
  const panel = mount(CompDocTransitionPanel, { props, global })
  await flushPromises()
  const select = panel.getComponent(NSelect)
  expect(select.props('options')).toEqual([{ value: 'review', label: 'Review' }])
  select.vm.$emit('update:value', 'review')
  await panel.get('input[placeholder="Optional transition explanation"]').setValue('First only')
  await panel.getComponent(NButton).trigger('click')
  return panel
}

it.each(['success', 'conflict'])(
  'ignores a delayed transition %s after switching documents',
  async (result) => {
    const pending = Promise.withResolvers<unknown>()
    http.post.mockReturnValueOnce(pending.promise)
    const panel = await transition()
    await panel.setProps({ document: document('second') })
    expect.soft(panel.getComponent(NButton).props('loading')).toBe(false)
    await panel.get('input[placeholder="Optional transition explanation"]').setValue('Second only')
    if (result === 'conflict') pending.reject(conflict)
    else pending.resolve({ data: {} })
    await flushPromises()
    expect(panel.getComponent(NInput).props('value')).toBe('Second only')
    expect(panel.emitted('changed')).toBeUndefined()
    expect(window.$message.success).not.toHaveBeenCalled()
    expect(window.$message.error).not.toHaveBeenCalled()
  }
)

it.each(['project', 'version', 'hide', 'unmount'])(
  'invalidates a pending transition on %s change',
  async (scope) => {
    const pending = Promise.withResolvers<unknown>()
    http.post.mockReturnValueOnce(pending.promise)
    const panel = await transition()
    if (scope === 'project') await panel.setProps({ project: 'project-two' })
    if (scope === 'version') await panel.setProps({ document: document('first', 2) })
    if (scope === 'hide') await panel.setProps({ show: false })
    if (scope === 'unmount') panel.unmount()
    pending.resolve({ data: {} })
    await flushPromises()
    expect(window.$message.success).not.toHaveBeenCalled()
    expect(panel.emitted('changed')).toBeUndefined()
  }
)

it('uses the Istanbul calendar date and reloads an active document after a version conflict', async () => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-03-31T22:30:00Z'))
  http.post.mockRejectedValueOnce(conflict)
  const panel = await transition()
  await flushPromises()
  expect(http.post).toHaveBeenCalledExactlyOnceWith(
    expect.stringContaining('project-one/compliance-documents/first/transitions/'),
    expect.objectContaining({
      version: 1,
      status: 'review',
      effective_date: '2026-04-01',
      reason: 'First only'
    })
  )
  expect(panel.getComponent(NInput).props('value')).toBe('First only')
  expect(panel.emitted('changed')).toHaveLength(1)
  expect(window.$message.error).not.toHaveBeenCalled()
  expect(panel.text()).toContain('Reload current version')
  await panel.setProps({ document: { ...document('first', 2), status: 'review' } })
  await flushPromises()
  expect(panel.text()).toContain('Pending → Review')
  expect(panel.text()).toContain('This transition is no longer available')
  await panel.getComponent(NButton).trigger('click')
  expect(panel.getComponent(NInput).props('value')).toBe('First only')
  expect(panel.getComponent(NSelect).props('value')).toBe('')
  expect(panel.getComponent(NButton).props('disabled')).toBe(true)
  expect(http.post).toHaveBeenCalledOnce()
  await panel.setProps({ document: document('next') })
  expect(panel.getComponent(NInput).props('value')).toBe('')
})
