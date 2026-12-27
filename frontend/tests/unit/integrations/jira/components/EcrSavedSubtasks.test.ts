// @vitest-environment jsdom
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { create, NSelect, NButton } from 'naive-ui'
import { reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import type { EcrWorkflow } from '@/features/integrations/jira/api/ecrWorkflows'
import EcrSavedSubtasks from '@/features/integrations/jira/components/EcrSavedSubtasks.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('@/features/session/stores/session', () => ({ useSessionStore: () => session }))
const session = reactive({ getUser: { id: 1 } })
enableAutoUnmount(afterEach)

const response = (data: unknown) => ({ data })
const job = (id: string, status: string, progress = 0) =>
  response({ id, status, progress, kind: 'dcc.create_jira_subtasks' })
const fields = { fields: [] }
const lists = {
  lists: [
    { title: 'Incomplete', list: [{ summary: ' ' }] },
    {
      title: 'Review',
      list: [{ summary: 'Verify', fields: { description: 'Read', labels: ['check'] } }]
    }
  ],
  version: 2
}
function published(id: string) {
  return {
    id,
    status: 'published',
    publication: { jira_issue_key: 'DEMO-' + id, attachment_confirmed: true }
  } as EcrWorkflow
}

function render() {
  return mount(EcrSavedSubtasks, {
    props: { workflows: [published('1'), published('2')] },
    global: {
      plugins: [create({ components: [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS] })],
      stubs: { RouterLink: true }
    }
  })
}

function button(view: ReturnType<typeof render>, text: string) {
  return view.findAllComponents(NButton).find((item) => item.text().includes(text))!
}
beforeEach(() => {
  vi.resetAllMocks()
  session.getUser.id = 1
  http.get.mockImplementation(async (url: string) =>
    response(url.endsWith('saved-lists/') ? lists : fields)
  )
})
afterEach(() => vi.useRealTimers())

describe('ECR saved subtasks', () => {
  it('previews the personal list then applies one reviewed copy to every parent and polls to completion', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const view = render()
    await flushPromises()
    const selector = view.findAllComponents(NSelect).find((select) => !select.props('multiple'))!
    selector.vm.$emit('update:value', 0)
    await flushPromises()
    expect(button(view, 'Apply to all issues').attributes('disabled')).toBeDefined()
    selector.vm.$emit('update:value', 1)
    await flushPromises()
    expect(selector.text()).toContain('Review')
    expect(http.post).not.toHaveBeenCalled()
    http.post
      .mockResolvedValueOnce(job('A', 'succeeded'))
      .mockResolvedValueOnce(job('B', 'running', 20))
    await button(view, 'Apply to all issues').trigger('click')
    await flushPromises()
    expect(http.post.mock.calls.map(([url]) => url)).toEqual([
      'workflows/ecr/1/subtasks/',
      'workflows/ecr/2/subtasks/'
    ])
    for (const [, body] of http.post.mock.calls) {
      expect(body.items).toEqual([
        {
          summary: 'Verify',
          description: 'Read',
          assignee: '',
          due_date: null,
          fields: { labels: ['check'] }
        }
      ])
    }
    expect(view.emitted('complete')).toBeUndefined()
    expect(view.emitted('progress')?.at(-1)).toEqual([60])
    http.get.mockResolvedValueOnce(job('B', 'succeeded'))
    await vi.advanceTimersByTimeAsync(2000)
    expect(http.get).toHaveBeenLastCalledWith('jobs/B/')
    expect(view.emitted('complete')).toHaveLength(1)
    expect(view.emitted('busy')?.at(-1)).toEqual([false])
  })

  it('restores previous jobs and resumes only a failed parent on explicit request', async () => {
    http.get
      .mockResolvedValueOnce(response({ job_id: 'A', status: 'succeeded' }))
      .mockResolvedValueOnce(response({ job_id: 'B', status: 'reconciliation_required' }))
    const view = render()
    await flushPromises()
    expect(http.post).not.toHaveBeenCalled()
    expect(view.findComponent(NSelect).exists()).toBe(false)
    http.post.mockResolvedValueOnce(job('C', 'succeeded'))
    await button(view, 'Resume').trigger('click')
    await flushPromises()
    expect(http.post).toHaveBeenCalledExactlyOnceWith(
      'integrations/jira/subtasks/jobs/B/resume/',
      {},
      { headers: { 'Idempotency-Key': 'ecr-resume-B' } }
    )
    expect(view.emitted('complete')).toHaveLength(1)
  })

  it('checks a lost write response and never resubmits a completed parent', async () => {
    const view = render()
    await flushPromises()
    view.getComponent(NSelect).vm.$emit('update:value', 1)
    await flushPromises()
    http.post
      .mockResolvedValueOnce(job('A', 'succeeded'))
      .mockRejectedValueOnce(new Error('Offline'))
    await button(view, 'Apply to all issues').trigger('click')
    await flushPromises()
    expect(view.emitted('complete')).toBeUndefined()
    http.get
      .mockResolvedValueOnce(response({ job_id: 'A', status: 'succeeded' }))
      .mockResolvedValueOnce(response({ job_id: 'B', status: 'succeeded' }))
    await button(view, 'Check status and retry').trigger('click')
    await flushPromises()
    expect(http.post).toHaveBeenCalledTimes(2)
    expect(view.emitted('complete')).toHaveLength(1)
  })

  it('stops the batch if the signed-in user changes during the first request', async () => {
    const view = render()
    await flushPromises()
    view.getComponent(NSelect).vm.$emit('update:value', 1)
    await flushPromises()
    http.post.mockImplementation(async () => {
      session.getUser.id = 2
      return job('A', 'succeeded')
    })
    await button(view, 'Apply to all issues').trigger('click')
    await flushPromises()
    expect(http.post).toHaveBeenCalledTimes(1)
    expect(view.text()).not.toContain('DEMO-1')
    expect(view.emitted('complete')).toBeUndefined()
  })

  it('allows an explicit skip without starting any jobs', async () => {
    const view = render()
    await flushPromises()
    await button(view, 'Skip subtasks').trigger('click')
    await flushPromises()
    expect(http.post).not.toHaveBeenCalled()
    expect(view.emitted('complete')).toHaveLength(1)
  })
})
