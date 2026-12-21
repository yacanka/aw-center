// @vitest-environment jsdom
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { NButton, NInput, NSelect } from 'naive-ui'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import CompDocActivity from '@/features/compliance/components/CompDocActivity.vue'
import CompDocWorkPanel from '@/features/compliance/components/CompDocWorkPanel.vue'
import CompDocTransitionPanel from '@/features/compliance/components/CompDocTransitionPanel.vue'
import CompDocWorkspace from '@/features/compliance/components/CompDocWorkspace.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
const session = reactive({ getUser: { id: 1 } })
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
const work = {
  version: 7,
  owner: 1,
  owner_username: 'Current owner',
  owner_group: 3,
  owner_group_name: 'Current team',
  next_action_due_date: null
}
const conflict = { response: { data: { code: 'VERSION_CONFLICT', detail: 'Stale version' } } }

enableAutoUnmount(afterEach)
beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('$message', { success: vi.fn(), error: vi.fn() })
  http.get.mockImplementation(async (url: string) => {
    if (url.endsWith('/work/')) return { data: { ...work } }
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
  http.put.mockResolvedValue({ data: { ...work, version: 8 } })
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('never sends the previous document’s ownership reason and keeps missing owners selectable', async () => {
  const panel = mount(CompDocWorkPanel, { props: { ...props, canEdit: true }, global })
  await flushPromises()
  await panel.get('input[placeholder="Optional ownership explanation"]').setValue('First only')
  await panel.setProps({ document: document('second') })
  await flushPromises()
  expect(panel.getComponent(NInput).props('value')).toBe('')
  expect(panel.findAllComponents(NSelect).map((field) => field.props('options'))).toEqual([
    [{ label: 'Current owner', value: 1 }],
    [{ label: 'Current team', value: 3 }]
  ])
  await panel.getComponent(NButton).trigger('click')
  await flushPromises()
  expect(http.put).toHaveBeenCalledExactlyOnceWith(
    expect.stringContaining('project-one/compliance-documents/second/work/'),
    { version: 7, owner: 1, owner_group: 3, next_action_due_date: null, reason: '' }
  )
  expect(panel.emitted('changed')).toHaveLength(1)
})

it('does not report a late ownership response after unmount', async () => {
  const pending = Promise.withResolvers<unknown>()
  http.get.mockReturnValueOnce(pending.promise)
  const panel = mount(CompDocWorkPanel, { props: { ...props, canEdit: true }, global })
  panel.unmount()
  pending.reject(new Error('Stale work'))
  await flushPromises()
  expect(window.$message.error).not.toHaveBeenCalled()
})

it('ignores stale option reads and lets a failed selector reload on the next attempt', async () => {
  const pending = Promise.withResolvers<unknown>()
  const options = (label: string) => ({
    data: {
      count: 1,
      next: null,
      previous: null,
      results: [{ id: 2, label }]
    }
  })
  const owners = vi
    .fn()
    .mockRejectedValueOnce(new Error('Choices unavailable'))
    .mockResolvedValue(options('New owner'))
  http.get.mockImplementation(async (url, config) => {
    if (url.endsWith('/work/')) return { data: { ...work } }
    if (config.params.kind === 'group') return options('Team')
    if (url.includes('/project-one/')) return pending.promise
    return owners()
  })
  const panel = mount(CompDocWorkPanel, { props: { ...props, canEdit: true }, global })
  await flushPromises()
  await panel.setProps({ project: 'project-two' })
  await flushPromises()
  expect(window.$message.error).toHaveBeenCalledExactlyOnceWith('Choices unavailable')
  await panel.setProps({ document: document('second') })
  await flushPromises()
  pending.resolve(options('Stale owner'))
  await flushPromises()
  expect(panel.getComponent(NSelect).props('options')).toEqual([
    { label: 'Current owner', value: 1 },
    { label: 'New owner', value: 2 }
  ])
  await panel.setProps({ canEdit: false })
  await flushPromises()
  expect(panel.getComponent(NSelect).props('options')).toEqual([
    { label: 'Current owner', value: 1 }
  ])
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

it('shares user choices only within one open workspace, project and session', async () => {
  const panel = mount(CompDocWorkspace, {
    props: { ...props, canEdit: true, canDelete: false },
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
        CompDocActivity: true
      }
    }
  })
  const choices = () =>
    http.get.mock.calls
      .filter(([url]) => url.endsWith('/options/'))
      .map(([, config]) => config.params.kind)
  await panel.setProps({ initialTab: 'ownership' })
  await flushPromises()
  expect(choices()).toEqual(['user', 'group'])
  await panel.setProps({ initialTab: 'reviews' })
  await flushPromises()
  expect(choices()).toEqual(['user', 'group'])
  await panel.setProps({ project: 'project-two' })
  await flushPromises()
  expect(choices()).toEqual(['user', 'group', 'user'])
  session.getUser.id++
  await flushPromises()
  expect(choices()).toEqual(['user', 'group', 'user', 'user'])
  await panel.setProps({ show: false })
  await panel.setProps({ show: true, initialTab: 'ownership' })
  await flushPromises()
  expect(choices()).toEqual(['user', 'group', 'user', 'user', 'user', 'group'])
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
  expect(panel.getComponent(NInput).props('value')).toBe('')
  expect(panel.emitted('changed')).toHaveLength(1)
  expect(window.$message.error).toHaveBeenCalledWith('Stale version')
})
