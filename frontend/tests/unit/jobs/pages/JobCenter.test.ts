// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  create,
  NAlert,
  NBadge,
  NButton,
  NButtonGroup,
  NCard,
  NDatePicker,
  NDropdown,
  NEmpty,
  NFlex,
  NH1,
  NH2,
  NH3,
  NIcon,
  NInput,
  NList,
  NListItem,
  NPagination,
  NProgress,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSkeleton,
  NSpace,
  NTag,
  NText
} from 'naive-ui'
import type { Job } from '@/features/jobs/api/jobs'

const route = reactive({ query: {} as { job?: string; status?: string } })
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getUser: { id: 71 }, getPreferences: { language: 'en' } })
}))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ replace: vi.fn() }) }))
vi.mock('@/features/jobs/api/jobs', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/jobs/api/jobs')>()),
  fetchJobs: vi.fn(),
  fetchJob: vi.fn(),
  fetchJobSystemStatus: vi.fn(),
  cancelJob: vi.fn()
}))
import * as api from '@/features/jobs/api/jobs'
import JobCenter from '@/features/jobs/pages/JobCenter.vue'
import JobListItem from '@/features/jobs/components/JobListItem.vue'

const naive = create({
  components: [
    NAlert,
    NBadge,
    NButton,
    NButtonGroup,
    NCard,
    NDatePicker,
    NDropdown,
    NEmpty,
    NFlex,
    NH1,
    NH2,
    NH3,
    NIcon,
    NInput,
    NList,
    NListItem,
    NPagination,
    NProgress,
    NRadioButton,
    NRadioGroup,
    NSelect,
    NSkeleton,
    NSpace,
    NTag,
    NText
  ]
})
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: Error) => void
  const promise = new Promise<T>((accept, fail) => {
    resolve = accept
    reject = fail
  })
  return { promise, resolve, reject }
}
function job(id: string): Job {
  return {
    id,
    kind: 'media.convert',
    title: id,
    status: 'queued',
    progress: 0,
    message: '',
    error_code: '',
    input_name: '',
    output_name: '',
    result_summary: {},
    attempt: 0,
    max_attempts: 3,
    source_job: null,
    request_id: '',
    created_at: '2026-10-23T00:00:00Z',
    started_at: null,
    completed_at: null,
    confirmation_expires_at: null,
    updated_at: '2026-10-23T00:00:00Z',
    can_cancel: true,
    download_url: null,
    recovery_hint: '',
    jira_draft: null
  }
}
function page(id: string) {
  return { count: 40, next: null, previous: null, results: [job(id)] }
}
const wrappers: ReturnType<typeof mount>[] = []
function center() {
  const wrapper = mount(JobCenter, {
    global: { plugins: [naive], stubs: { JobDetailDrawer: true } }
  })
  wrappers.push(wrapper)
  return wrapper
}
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.clearAllMocks()
  localStorage.clear()
  route.query = {}
  vi.mocked(api.fetchJobs).mockResolvedValue(page('current'))
  vi.mocked(api.fetchJobSystemStatus).mockResolvedValue({
    available: true,
    active_workers: 1,
    counts: {}
  })
  window.$message = { success: vi.fn(), error: vi.fn() } as unknown as typeof window.$message
})
afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.useRealTimers()
})

describe('Job Center polling lifecycle', () => {
  it('keeps the empty result and refresh button steady while polling', async () => {
    route.query.status = 'attention'
    const empty = { count: 0, next: null, previous: null, results: [] }
    const pending = deferred<Awaited<ReturnType<typeof api.fetchJobs>>>()
    vi.mocked(api.fetchJobs).mockResolvedValueOnce(empty).mockReturnValueOnce(pending.promise)
    const wrapper = center()
    await flushPromises()
    const emptyState = wrapper.getComponent(NEmpty).element
    expect(emptyState.textContent).toContain('No jobs need attention')
    const refresh = wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Refresh')!
    const initialFill = refresh.get('.jobs-refresh-fill--counting').element

    await vi.advanceTimersByTimeAsync(2999)
    expect(api.fetchJobs).toHaveBeenCalledOnce()
    await vi.advanceTimersByTimeAsync(1)
    expect(api.fetchJobs).toHaveBeenCalledTimes(2)
    expect(refresh.props('loading')).toBe(false)
    expect(refresh.get('.jobs-refresh-fill').element).toBe(initialFill)
    expect(refresh.find('.jobs-refresh-fill--counting').exists()).toBe(false)
    expect(wrapper.getComponent(NEmpty).element).toBe(emptyState)

    await refresh.trigger('click')
    expect(refresh.props('loading')).toBe(true)
    expect(refresh.find('.jobs-refresh-fill').exists()).toBe(false)
    expect(api.fetchJobs).toHaveBeenCalledTimes(2)

    pending.resolve(empty)
    await flushPromises()
    expect(wrapper.getComponent(NEmpty).element).toBe(emptyState)
    expect(refresh.props('loading')).toBe(false)
    expect(refresh.get('.jobs-refresh-fill--counting').element).not.toBe(initialFill)
  })

  it('shows manual refresh feedback while keeping the last result visible', async () => {
    const pending = deferred<Awaited<ReturnType<typeof api.fetchJobs>>>()
    vi.mocked(api.fetchJobs).mockReturnValueOnce(Promise.resolve(page('current')))
    vi.mocked(api.fetchJobs).mockReturnValueOnce(pending.promise)
    const wrapper = center()
    await flushPromises()
    const row = wrapper.getComponent(JobListItem).element
    const refresh = wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Refresh')!

    await refresh.trigger('click')
    expect(refresh.props('loading')).toBe(true)
    expect(wrapper.getComponent(JobListItem).element).toBe(row)

    pending.resolve(page('current'))
    await flushPromises()
    expect(refresh.props('loading')).toBe(false)
    expect(wrapper.getComponent(JobListItem).element).toBe(row)
  })

  it('shows the quick-filter counts from their matching server scopes', async () => {
    vi.mocked(api.fetchJobSystemStatus).mockResolvedValueOnce({
      available: true,
      active_workers: 1,
      counts: { running: 2, cancel_requested: 1, failed: 7, succeeded: 6 },
      attention_count: 2
    })
    const wrapper = center()
    await flushPromises()
    const counts = wrapper.findAllComponents(NBadge).map((badge) => badge.props('value'))
    expect(counts).toEqual([2, 3, 6])
    await wrapper.get('input[value="running,cancel_requested"]').setValue()
    await flushPromises()
    expect(api.fetchJobs).toHaveBeenLastCalledWith(
      1,
      20,
      expect.objectContaining({ status: 'running,cancel_requested' })
    )
  })

  it('opens the unfiltered list from the attention empty state', async () => {
    route.query.status = 'attention'
    vi.mocked(api.fetchJobs).mockResolvedValueOnce({
      count: 0,
      next: null,
      previous: null,
      results: []
    })
    const wrapper = center()
    await flushPromises()
    await wrapper.getComponent(NEmpty).get('button').trigger('click')
    await flushPromises()
    expect(api.fetchJobs).toHaveBeenLastCalledWith(1, 20, {})
    expect(wrapper.getComponent(NRadioGroup).props('value')).toBe('all')
    expect(wrapper.getComponent(JobListItem).props('job').id).toBe('current')
  })
  it('identifies a partial cover generation without hiding the available output', async () => {
    vi.mocked(api.fetchJobs).mockResolvedValueOnce({
      ...page('cover'),
      results: [
        {
          ...job('cover'),
          status: 'succeeded',
          download_url: '/api/jobs/cover/download/',
          output_name: 'completed.zip',
          result_summary: {
            type: 'cover_pages',
            warning_count: 1,
            created_count: 2,
            skipped_count: 1,
            skipped_rows: [{ row: 12, missing: ['Panel'] }]
          }
        }
      ]
    })
    const wrapper = center()
    await flushPromises()
    expect(wrapper.text()).toContain('Partially completed')
    expect(wrapper.text()).toContain('2 cover pages created')
    expect(wrapper.text()).toContain('completed.zip')
    expect(wrapper.findAll('button').some((button) => button.text() === 'Download')).toBe(true)
  })
  it('uses a dedicated server filter for actionable jobs without hiding failure history', async () => {
    route.query.status = 'attention'
    const wrapper = center()
    await flushPromises()
    expect(api.fetchJobs).toHaveBeenLastCalledWith(
      1,
      20,
      expect.objectContaining({ attention: true })
    )
    wrapper.getComponent(NSelect).vm.$emit('update:value', 'failed,reconciliation_required')
    await flushPromises()
    expect(api.fetchJobs).toHaveBeenLastCalledWith(
      1,
      20,
      expect.objectContaining({
        status: 'failed,reconciliation_required',
        attention: undefined
      })
    )
  })
  it('clears the job and closes its drawer when live authorization is revoked', async () => {
    route.query.job = 'lost'
    vi.mocked(api.fetchJob)
      .mockResolvedValueOnce(job('lost'))
      .mockRejectedValueOnce({ response: { status: 404 } })
    const wrapper = center()
    await flushPromises()
    const drawer = wrapper.findComponent({ name: 'JobDetailDrawer' })
    expect(drawer.props('job').id).toBe('lost')
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(drawer.props('job')).toBeNull()
    expect(drawer.props('show')).toBe(false)
  })
  it('applies filters without a submit, remembers status and keeps free text private', async () => {
    const wrapper = center()
    await flushPromises()
    wrapper.getComponent(NSelect).vm.$emit('update:value', 'failed')
    await flushPromises()
    expect(api.fetchJobs).toHaveBeenLastCalledWith(
      1,
      20,
      expect.objectContaining({ status: 'failed' })
    )
    wrapper.findAllComponents(NInput)[0].vm.$emit('update:value', 'private-reference')
    await vi.advanceTimersByTimeAsync(300)
    expect(api.fetchJobs).toHaveBeenLastCalledWith(
      1,
      20,
      expect.objectContaining({ kind: 'private-reference' })
    )
    expect(JSON.stringify(localStorage)).not.toContain('private-reference')
    expect(center().getComponent(NSelect).props('value')).toBe('failed')
  })
  it('does not reopen linked job details after closing them during initialization', async () => {
    const pending = deferred<Awaited<ReturnType<typeof api.fetchJobs>>>()
    vi.mocked(api.fetchJobs).mockReturnValueOnce(pending.promise)
    vi.mocked(api.fetchJob).mockResolvedValueOnce(job('linked'))
    const wrapper = center()
    route.query.job = 'linked'
    await flushPromises()
    const drawer = wrapper.findComponent({ name: 'JobDetailDrawer' })
    expect(drawer.props('job').id).toBe('linked')
    drawer.vm.$emit('update:show', false)
    pending.resolve(page('current'))
    await flushPromises()
    expect(api.fetchJob).toHaveBeenCalledOnce()
    expect(drawer.props('show')).toBe(false)
    expect(drawer.props('job')).toBeNull()
  })

  it('does not start an overlapping poll when auto refresh is toggled during a read', async () => {
    const pending = deferred<Awaited<ReturnType<typeof api.fetchJobs>>>()
    vi.mocked(api.fetchJobs).mockReturnValueOnce(pending.promise)
    const wrapper = center()
    const refreshMenu = wrapper.getComponent(NDropdown)
    refreshMenu.vm.$emit('select', 'auto-refresh')
    await flushPromises()
    expect(refreshMenu.props('options')?.[0]).toMatchObject({ label: 'Resume auto refresh' })
    refreshMenu.vm.$emit('select', 'auto-refresh')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(3000)
    expect(api.fetchJobs).toHaveBeenCalledOnce()
    pending.resolve(page('loaded'))
    await flushPromises()
    await vi.advanceTimersByTimeAsync(3000)
    expect(api.fetchJobs).toHaveBeenCalledTimes(2)
    refreshMenu.vm.$emit('select', 'auto-refresh')
    await flushPromises()
    expect(wrapper.find('.jobs-refresh-fill').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(6000)
    expect(api.fetchJobs).toHaveBeenCalledTimes(2)
    const refresh = wrapper.findAll('button').find((button) => button.text() === 'Refresh')!
    await refresh.trigger('click')
    await flushPromises()
    expect(api.fetchJobs).toHaveBeenCalledTimes(3)
    expect(wrapper.find('.jobs-refresh-fill').exists()).toBe(false)
  })

  it('ignores pending detail errors when the drawer is closed', async () => {
    const pending = deferred<Job>()
    vi.mocked(api.fetchJob).mockReturnValueOnce(pending.promise)
    const wrapper = center()
    await flushPromises()
    wrapper.findComponent(JobListItem).vm.$emit('details', job('current'))
    await flushPromises()
    const drawer = wrapper.findComponent({ name: 'JobDetailDrawer' })
    expect(drawer.props('loading')).toBe(true)
    drawer.vm.$emit('update:show', false)
    pending.reject(new Error('Closed details'))
    await flushPromises()
    expect(drawer.props('loading')).toBe(false)
    expect(drawer.props('job')).toBeNull()
    expect(window.$message.error).not.toHaveBeenCalled()
  })

  it.each(['success', 'failure'] as const)(
    'does not restart polling after an in-flight %s completes following unmount',
    async (outcome) => {
      const pending = deferred<Awaited<ReturnType<typeof api.fetchJobs>>>()
      vi.mocked(api.fetchJobs).mockReturnValueOnce(pending.promise)
      const wrapper = center()
      wrapper.unmount()
      if (outcome === 'success') pending.resolve(page('old'))
      else pending.reject(new Error('Offline'))
      await flushPromises()
      await vi.advanceTimersByTimeAsync(9000)
      expect(api.fetchJobs).toHaveBeenCalledOnce()
      expect(api.fetchJobSystemStatus).toHaveBeenCalledOnce()
    }
  )

  it('polls open active details through completion and stops when closed', async () => {
    vi.mocked(api.fetchJob)
      .mockResolvedValueOnce(job('current'))
      .mockResolvedValueOnce({
        ...job('current'),
        status: 'succeeded',
        download_url: '/api/jobs/current/download/'
      })
    const wrapper = center()
    await flushPromises()
    const details = wrapper.findAll('button').find((button) => button.text() === 'Details')!
    await details.trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    const drawer = wrapper.findComponent({ name: 'JobDetailDrawer' })
    expect(drawer.props('job').download_url).toBeTruthy()
    drawer.vm.$emit('update:show', false)
    await vi.advanceTimersByTimeAsync(6000)
    expect(api.fetchJob).toHaveBeenCalledTimes(2)
  })

  it('keeps the selected page when a previous page poll finishes later', async () => {
    const wrapper = center()
    await flushPromises()
    const previousPage = deferred<Awaited<ReturnType<typeof api.fetchJobs>>>()
    const currentPage = deferred<Awaited<ReturnType<typeof api.fetchJobs>>>()
    vi.mocked(api.fetchJobs)
      .mockReturnValueOnce(previousPage.promise)
      .mockReturnValueOnce(currentPage.promise)
    await vi.advanceTimersByTimeAsync(3000)
    wrapper.findComponent(NPagination).vm.$emit('update:page', 2)
    await flushPromises()
    currentPage.resolve(page('page-two'))
    await flushPromises()
    previousPage.resolve(page('page-one'))
    await flushPromises()
    expect(wrapper.findComponent(JobListItem).props('job').id).toBe('page-two')
    expect(api.fetchJobs).toHaveBeenLastCalledWith(2, 20, {})
  })

  it('does not refresh or notify after a cancellation finishes on an unmounted page', async () => {
    const wrapper = center()
    await flushPromises()
    const cancellation = deferred<Job>()
    vi.mocked(api.cancelJob).mockReturnValueOnce(cancellation.promise)
    await wrapper
      .findAll('button')
      .find((button) => button.text() === 'Cancel')!
      .trigger('click')
    wrapper.unmount()
    cancellation.resolve({ ...job('current'), status: 'cancel_requested' })
    await flushPromises()
    await vi.advanceTimersByTimeAsync(3000)
    expect(api.fetchJobs).toHaveBeenCalledOnce()
    expect(window.$message.success).not.toHaveBeenCalled()
  })

  it('keeps the latest requested job details when an earlier detail response arrives later', async () => {
    vi.mocked(api.fetchJobs).mockResolvedValueOnce({ ...page('A'), results: [job('A'), job('B')] })
    const wrapper = center()
    await flushPromises()
    const previous = deferred<Job>()
    const current = deferred<Job>()
    vi.mocked(api.fetchJob)
      .mockReturnValueOnce(previous.promise)
      .mockReturnValueOnce(current.promise)
    const buttons = wrapper.findAll('button').filter((button) => button.text() === 'Details')
    await buttons[0].trigger('click')
    await buttons[1].trigger('click')
    current.resolve(job('B'))
    await flushPromises()
    previous.resolve(job('A'))
    await flushPromises()
    expect(wrapper.findComponent({ name: 'JobDetailDrawer' }).props('job').id).toBe('B')
  })
})
