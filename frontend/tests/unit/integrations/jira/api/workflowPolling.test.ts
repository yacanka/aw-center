// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { create, NButton, NCard, NSelect, NUpload, NInputNumber, NDatePicker } from 'naive-ui'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { apiClient } from '@/shared/api/http'
import type { Job } from '@/features/jobs/api/jobs'
import type { EcrWorkflow } from '@/features/integrations/jira/api/ecrWorkflows'
import DccReminderDialog from '@/features/integrations/jira/components/DccReminderDialog.vue'
import type { IJiraTrackedIssue } from '@/features/integrations/jira/models/records'
import DCCCreator from '@/features/integrations/jira/pages/DCCCreator.vue'
import EcrTask from '@/features/integrations/jira/components/EcrTask.vue'

const priorAdapter = apiClient.defaults.adapter
const wrappers: VueWrapper[] = []
const naiveUi = create({ components: [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS] })

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((yes, no) => {
    resolve = yes
    reject = no
  })
  return { promise, resolve, reject }
}

function job(id: string, status: Job['status'] = 'running'): Job {
  return {
    id,
    kind: 'dcc_create_document',
    title: id,
    status,
    progress: 0,
    message: '',
    error_code: '',
    input_name: '',
    output_name: '',
    result_summary: {},
    attempt: 1,
    max_attempts: 1,
    source_job: null,
    request_id: '',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    started_at: null,
    completed_at: null,
    confirmation_expires_at: null,
    can_cancel: false,
    download_url: null,
    recovery_hint: '',
    jira_draft: null
  }
}

function workflow(id: string, status: EcrWorkflow['status'] = 'publishing'): EcrWorkflow {
  return {
    id,
    status,
    version: 1,
    project_slugs: ['hys'],
    snapshot: {
      ecr_number: id,
      title: id,
      project: '',
      change_class: '',
      change_type: '',
      effectivity: '',
      track_type: '',
      record_of_change: '',
      requestor: '',
      originator: '',
      ata: '',
      subata: '',
      initiator: '',
      justification: '',
      proposed_solution: '',
      nonimplementation_consequence: '',
      impacted_groups: ''
    },
    approval: {
      project_key: '',
      extra_fields: {},
      subtasks: [],
      approved_at: null,
      rejected_at: null
    },
    publication: {
      job_id: null,
      job_status: null,
      jira_issue_key: '',
      attachment_confirmed: false,
      subtasks_confirmed: 0,
      subtasks_total: 0,
      published_at: null,
      last_error: null
    },
    allowed_actions: {
      approve: false,
      reject: false,
      publish: false,
      resume: false,
      cancel: false
    },
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    events: []
  }
}

async function screen(
  kind: 'dcc' | 'ecr',
  query: Record<string, string> = {},
  projectsReady?: Promise<[]>
) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const catalog = useProjectCatalogStore()
  catalog.status = 'ready'
  vi.spyOn(catalog, 'load').mockReturnValue(projectsReady || Promise.resolve([]))
  const jira = useJiraStore()
  jira.jiraConnection = {
    state: 'connected',
    user: { username: 'operator', display_name: 'Operator' },
    expires_at: null
  }
  vi.spyOn(jira, 'fetchJiraConnection').mockResolvedValue(jira.jiraConnection)
  const component = kind === 'dcc' ? DCCCreator : EcrTask
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component }]
  })
  await router.push({ path: '/', query })
  const wrapper = mount(component, { global: { plugins: [pinia, router, naiveUi] } })
  wrappers.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  window.matchMedia = vi
    .fn()
    .mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })
  window.$notification = { success: vi.fn(), error: vi.fn() } as never
  window.$message = { success: vi.fn(), error: vi.fn() } as never
})

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  apiClient.defaults.adapter = priorAdapter
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('JIRA workflow request lifetimes', () => {
  it('avoids duplicate draft requests and retries without enqueueing after a lost response', async () => {
    const gate = deferred<void>()
    const requests: unknown[] = []
    apiClient.defaults.adapter = async (config) => {
      requests.push([config.url, JSON.parse(config.data), config.headers.get('Idempotency-Key')])
      await gate.promise
      throw new Error('lost response')
    }
    const wrapper = mount(DccReminderDialog, { global: { plugins: [naiveUi] } })
    wrappers.push(wrapper)
    wrapper.vm.open({ id: 'issue', version: 1, issue: 'TEST-1' } as IJiraTrackedIssue)
    await flushPromises()
    wrapper.findComponent(NDatePicker).vm.$emit('update:formattedValue', '2026-12-25')
    wrapper.findComponent(NInputNumber).vm.$emit('update:value', 42)
    await flushPromises()
    const prepare = wrapper
      .findAllComponents(NButton)
      .find((button) => button.text().includes('Kopyala ve Outlook’u aç'))!
    await prepare.trigger('click')
    await prepare.trigger('click')
    await flushPromises()
    const expected = [
      'integrations/jira/records/issue/reminder-draft/',
      { version: 1, ccb_no: 42, due_date: '2026-12-25' },
      undefined
    ]
    expect(requests).toEqual([expected])
    gate.resolve()
    await flushPromises()
    await prepare.trigger('click')
    await flushPromises()
    expect(requests).toEqual([expected, expected])
  })

  it('keeps a PDF retry key for the same project but rotates it for changed scope', async () => {
    const keys: string[] = []
    const previews: File[] = []
    apiClient.defaults.adapter = async (config) => {
      if (config.method === 'post' && config.url === 'workflows/ecr/preview/') {
        previews.push(config.data.get('file'))
        expect(config.data.has('project_slugs')).toBe(false)
        return {
          config,
          data: { snapshot: { project: '', title: 'Review', ecr_number: '1' }, project_key: '' },
          status: 200,
          statusText: 'OK',
          headers: {}
        }
      }
      if (config.method === 'post') {
        expect(config.url).toBe('workflows/ecr/')
        keys.push(String(config.headers.get('Idempotency-Key')))
        throw new Error('lost response')
      }
      return { config, data: { count: 0, results: [] }, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper } = await screen('ecr')
    useProjectCatalogStore().projects = ['a', 'b'].map((slug) => ({
      slug,
      name: slug.toUpperCase(),
      capabilities: ['jira'],
      roles: { compliance: null, organization: null, jira: 'operator' }
    }))
    const file = new File(['pdf'], 'document.pdf')
    wrapper
      .findComponent(NUpload)
      .vm.$emit('update:fileList', [{ id: 'pdf', file, name: file.name, status: 'pending' }])
    wrapper.findComponent(NSelect).vm.$emit('update:value', 'unauthorized')
    await flushPromises()
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(previews).toEqual([file])
    expect(keys).toHaveLength(0)
    for (const selection of ['a', 'a', 'b']) {
      wrapper.findComponent(NSelect).vm.$emit('update:value', selection)
      await flushPromises()
      await wrapper.find('form').trigger('submit')
      await flushPromises()
    }
    expect(previews).toHaveLength(1)
    expect(keys).toHaveLength(3)
    expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/)
    expect(keys[1]).toBe(keys[0])
    expect(keys[2]).not.toBe(keys[0])
  })

  it('retries a lost DCC preview with the same key until acknowledged', async () => {
    const keys: string[] = []
    apiClient.defaults.adapter = async (config) => {
      keys.push(String(config.headers.get('Idempotency-Key')))
      if (keys.length === 1) throw new Error('lost response')
      return {
        config,
        data: job('preview', 'awaiting_confirmation'),
        status: 200,
        statusText: 'OK',
        headers: {}
      }
    }
    const { wrapper } = await screen('dcc', { url: 'DCC-123' })
    for (let i = 0; i < 3; i++) {
      await wrapper.find('form').trigger('submit')
      await flushPromises()
    }
    expect(keys).toHaveLength(3)
    expect(keys[1]).toBe(keys[0])
    expect(keys[2]).not.toBe(keys[1])
  })

  it.each([true, false])(
    'reports the actual conflict refresh outcome (loaded=%s) across unrelated list reads',
    async (loaded) => {
      const initial = workflow('active')
      initial.publication.job_id = 'job'
      initial.allowed_actions.cancel = true
      let reads = 0
      apiClient.defaults.adapter = async (config) => {
        let data: unknown
        if (config.url === 'workflows/ecr/') data = { count: 1, results: [initial] }
        else if (config.method === 'post') {
          throw {
            response: {
              status: 409,
              data: { code: 'ECR_VERSION_CONFLICT', detail: 'Version conflict.' }
            }
          }
        } else if (++reads === 1) data = initial
        else if (loaded) data = { ...workflow('active', 'cancelled'), version: 2 }
        else
          throw {
            response: { status: 503, data: { code: 'UNAVAILABLE', detail: 'Refresh unavailable.' } }
          }
        return { config, data, status: 200, statusText: 'OK', headers: {} }
      }
      const { wrapper } = await screen('ecr', { ecr_workflow: 'active' })
      const click = async (label: string) => {
        await wrapper
          .findAll('button')
          .find((button) => button.text() === label)!
          .trigger('click')
        await flushPromises()
      }
      await click('Cancel publication')
      expect(reads).toBe(2)
      const expected = loaded ? 'latest reviewed version has been loaded' : 'Refresh unavailable.'
      expect(wrapper.text()).toContain(expected)
      if (!loaded) expect(wrapper.text()).not.toContain('latest reviewed version has been loaded')
      await click('Refresh')
      expect(wrapper.text()).toContain(expected)
    }
  )

  it('keeps a manual ECR selection when linked-workflow initialization finishes later', async () => {
    const projects = deferred<[]>()
    let oldReads = 0
    let newReads = 0
    apiClient.defaults.adapter = async (config) => {
      let data: unknown
      if (config.url === 'workflows/ecr/')
        data = { count: 1, next: null, previous: null, results: [workflow('new', 'review')] }
      else if (config.url?.includes('/old/')) data = (oldReads++, workflow('old', 'review'))
      else data = (newReads++, workflow('new', 'review'))
      return { config, data, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper, router } = await screen('ecr', { ecr_workflow: 'old' }, projects.promise)
    await wrapper
      .findAll('button')
      .find((button) => button.text() === 'Review')!
      .trigger('click')
    await flushPromises()
    projects.resolve([])
    await flushPromises()
    expect(oldReads).toBe(0)
    expect(newReads).toBe(1)
    expect(wrapper.findAllComponents(NCard).map((card) => card.props('title'))).toContain('new')
    expect(router.currentRoute.value.query.ecr_workflow).toBe('new')
  })
  it('does not load a linked ECR workflow after initialization outlives unmount', async () => {
    const projects = deferred<[]>()
    let detailRequests = 0
    apiClient.defaults.adapter = async (config) => {
      const data =
        config.url === 'workflows/ecr/'
          ? { count: 0, next: null, previous: null, results: [] }
          : (++detailRequests, workflow('old'))
      return { config, data, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper } = await screen('ecr', { ecr_workflow: 'old' }, projects.promise)
    wrapper.unmount()
    projects.resolve([])
    await flushPromises()
    expect(detailRequests).toBe(0)
  })
  it.each(['dcc', 'ecr'] as const)(
    'does not restart %s polling after a pending response outlives unmount',
    async (kind) => {
      const pending = deferred<Job | EcrWorkflow>()
      let detailRequests = 0
      apiClient.defaults.adapter = async (config) => {
        const data =
          config.url === 'workflows/ecr/'
            ? { count: 0, next: null, previous: null, results: [] }
            : (++detailRequests, await pending.promise)
        return { config, data, status: 200, statusText: 'OK', headers: {} }
      }
      const { wrapper } = await screen(
        kind,
        kind === 'dcc' ? { dcc_job: 'old' } : { ecr_workflow: 'old' }
      )
      expect(detailRequests).toBe(1)
      wrapper.unmount()
      pending.resolve(kind === 'dcc' ? job('old') : workflow('old'))
      await flushPromises()
      vi.advanceTimersByTime(6000)
      await flushPromises()
      expect(detailRequests).toBe(1)
    }
  )

  it('keeps the newest ECR selection when an older request completes later', async () => {
    const old = deferred<EcrWorkflow>()
    const newest = deferred<EcrWorkflow>()
    apiClient.defaults.adapter = async (config) => {
      let data: unknown
      if (config.url === 'workflows/ecr/')
        data = {
          count: 2,
          next: null,
          previous: null,
          results: [workflow('old', 'review'), workflow('new', 'review')]
        }
      else data = await (config.url?.includes('/old/') ? old.promise : newest.promise)
      return { config, data, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper, router } = await screen('ecr')
    const review = wrapper.findAll('button').filter((button) => button.text() === 'Review')
    await review[0].trigger('click')
    await review[1].trigger('click')
    newest.resolve(workflow('new', 'review'))
    await flushPromises()
    old.resolve(workflow('old', 'review'))
    await flushPromises()
    expect(wrapper.findAllComponents(NCard).map((card) => card.props('title'))).toContain('new')
    expect(wrapper.findAllComponents(NCard).map((card) => card.props('title'))).not.toContain('old')
    expect(router.currentRoute.value.query.ecr_workflow).toBe('new')
  })

  it('keeps a new DCC preview when polling the previous job completes later', async () => {
    const poll = deferred<Job>()
    let reads = 0
    apiClient.defaults.adapter = async (config) => {
      const data =
        config.method === 'post'
          ? job('new', 'queued')
          : ++reads === 1
            ? job('old')
            : await poll.promise
      return { config, data, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper, router } = await screen('dcc', { dcc_job: 'old', url: 'DCC-123' })
    vi.advanceTimersByTime(2000)
    await flushPromises()
    expect(reads).toBe(2)
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    poll.resolve(job('old'))
    await flushPromises()
    expect(wrapper.findAllComponents(NCard).map((card) => card.props('title'))).toContain('new')
    expect(wrapper.findAllComponents(NCard).map((card) => card.props('title'))).not.toContain('old')
    expect(router.currentRoute.value.query.dcc_job).toBe('new')
  })

  it('pauses polling during DCC preview and retains its error while tracking the old job', async () => {
    const preview = deferred<Job>()
    let reads = 0
    apiClient.defaults.adapter = async (config) => {
      const data =
        config.method === 'post'
          ? await preview.promise
          : job('old', ++reads === 1 ? 'running' : 'succeeded')
      return { config, data, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper, router } = await screen('dcc', { dcc_job: 'old', url: 'DCC-123' })
    await wrapper.get('form').trigger('submit')
    await vi.advanceTimersByTimeAsync(4000)
    expect(reads).toBe(1)
    preview.reject(new Error('Preview unavailable'))
    await flushPromises()
    expect(wrapper.text()).toContain('Preview unavailable')
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(reads).toBe(2)
    expect(wrapper.get('[role="status"]').text()).toBe('Completed')
    expect(wrapper.text()).toContain('Preview unavailable')
    expect(router.currentRoute.value.query.dcc_job).toBe('old')
  })

  it('keeps confirmation of the visible DCC snapshot ahead of a pending preview', async () => {
    const preview = deferred<Job>()
    let confirmed = ''
    apiClient.defaults.adapter = async (config) => {
      let data: Job
      if (config.method === 'get') data = job('reviewed', 'awaiting_confirmation')
      else if (config.url?.includes('/preview/')) data = await preview.promise
      else {
        confirmed = config.url || ''
        data = job('reviewed', 'queued')
      }
      return { config, data, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper, router } = await screen('dcc', { dcc_job: 'reviewed', url: 'DCC-123' })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await wrapper
      .findAll('button')
      .find((button) => button.text() === 'Confirm, generate and download')!
      .trigger('click')
    await flushPromises()
    expect(confirmed).toBe('integrations/jira/jobs/create-document/reviewed/confirm/')
    preview.resolve(job('new', 'awaiting_confirmation'))
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe('Queued')
    expect(router.currentRoute.value.query.dcc_job).toBe('reviewed')
    expect(window.$notification.success).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ title: 'DCC queued' })
    )
  })

  it('does not notify, navigate or restart polling when a DCC preview outlives unmount', async () => {
    const pending = deferred<Job>()
    const requests: string[] = []
    apiClient.defaults.adapter = async (config) => {
      requests.push(config.url || '')
      return { config, data: await pending.promise, status: 200, statusText: 'OK', headers: {} }
    }
    const { wrapper, router } = await screen('dcc', { url: 'DCC-123' })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    wrapper.unmount()
    pending.resolve(job('new', 'queued'))
    await flushPromises()
    await vi.advanceTimersByTimeAsync(6000)
    expect(requests).toEqual(['integrations/jira/jobs/create-document/preview/'])
    expect(router.currentRoute.value.query.dcc_job).toBeUndefined()
    expect(window.$notification.success).not.toHaveBeenCalled()
  })

  it.each(['cancel', 'confirm'] as const)(
    'keeps the new DCC %s action usable after superseding a pending action',
    async (action) => {
      const pending = deferred<Job>()
      const initialStatus = action === 'cancel' ? 'running' : 'awaiting_confirmation'
      const initialJob = { ...job('old', initialStatus), can_cancel: true }
      const newJob = { ...job('new', initialStatus), can_cancel: true }
      const actionLabel = action === 'cancel' ? 'Cancel' : 'Confirm, generate and download'
      let newActions = 0
      apiClient.defaults.adapter = async (config) => {
        let data: Job
        if (config.method === 'get') data = initialJob
        else if (config.url?.includes('/preview/')) data = newJob
        else if (config.url?.includes('/old/')) data = await pending.promise
        else {
          newActions++
          data = job('new', action === 'cancel' ? 'cancelled' : 'queued')
        }
        return { config, data, status: 200, statusText: 'OK', headers: {} }
      }
      const { wrapper } = await screen('dcc', { dcc_job: 'old', url: 'DCC-123' })
      const actionButton = () =>
        wrapper.findAllComponents(NButton).find((button) => button.text() === actionLabel)!
      await actionButton().trigger('click')
      await flushPromises()
      expect(actionButton().props('loading')).toBe(true)
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      expect(actionButton().props('loading')).toBe(false)
      pending.resolve(initialJob)
      await flushPromises()
      await actionButton().trigger('click')
      await flushPromises()
      expect(newActions).toBe(1)
      expect(wrapper.get('[role="status"]').text()).toBe(
        action === 'cancel' ? 'Cancelled' : 'Queued'
      )
    }
  )

  it.each(['response', 'error'] as const)(
    'ignores an older ECR poll %s after selecting another workflow',
    async (outcome) => {
      const poll = deferred<EcrWorkflow>()
      let reads = 0
      apiClient.defaults.adapter = async (config) => {
        let data: unknown
        if (config.url === 'workflows/ecr/')
          data = {
            count: 2,
            next: null,
            previous: null,
            results: [workflow('old'), workflow('new', 'review')]
          }
        else if (config.url?.includes('/old/'))
          data = ++reads === 1 ? workflow('old') : await poll.promise
        else data = workflow('new', 'review')
        return { config, data, status: 200, statusText: 'OK', headers: {} }
      }
      const { wrapper } = await screen('ecr', { ecr_workflow: 'old' })
      vi.advanceTimersByTime(2000)
      await flushPromises()
      expect(reads).toBe(2)
      const review = wrapper.findAll('button').filter((button) => button.text() === 'Review')
      await review[1].trigger('click')
      await flushPromises()
      if (outcome === 'response') poll.resolve(workflow('old'))
      else
        poll.reject({
          response: {
            status: 500,
            data: { detail: 'Old workflow unavailable.', code: 'OLD_WORKFLOW_ERROR' }
          }
        })
      await flushPromises()
      expect(wrapper.findAllComponents(NCard).map((card) => card.props('title'))).toContain('new')
      expect(wrapper.findAllComponents(NCard).map((card) => card.props('title'))).not.toContain(
        'old'
      )
      expect(wrapper.text()).not.toContain('Old workflow unavailable.')
      vi.advanceTimersByTime(6000)
      await flushPromises()
      expect(reads).toBe(2)
    }
  )
})
