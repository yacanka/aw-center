// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { h } from 'vue'
import {
  NCheckbox,
  NDatePicker,
  NFormItem,
  NP,
  NPopconfirm,
  NProgress,
  NSelect,
  NUpload,
  NUploadDragger
} from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import { registerErrorLanguage } from '@/shared/api/errorLanguage'
import { apiClient } from '@/shared/api/http'
import MeetingMinutes from '@/features/integrations/jira/pages/MeetingMinutes.vue'
import MeetingActions from '@/features/integrations/jira/components/MeetingActions.vue'
import { provideConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'

vi.mock('@/shared/api/http', () => ({ apiClient: { post: vi.fn(), get: vi.fn() } }))
vi.mock('@/features/integrations/jira/components/JiraIssueDraftPanel.vue', () => ({
  default: { template: '<div>Draft review</div>' }
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ replace: vi.fn() })
}))

const global = {
  plugins: [naiveUi],
  components: {
    NCheckbox,
    NDatePicker,
    NFormItem,
    NP,
    NPopconfirm,
    NProgress,
    NSelect,
    NUpload,
    NUploadDragger
  },
  stubs: { RouterLink: true }
}
const get = vi.mocked(apiClient.get)
const post = vi.mocked(apiClient.post)
const job = { id: 'source', kind: 'jira.read_meeting_minutes', status: 'succeeded' }
const actions = {
  data: {
    actions: [
      { no: '1', action_item: 'Review actions', assignee: '', responsible: '', due_date: '' }
    ],
    fields: []
  }
}
const lost = { code: 'ERR_NETWORK', isAxiosError: true }

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn()
  }))
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetAllMocks()
})

function page() {
  get.mockResolvedValueOnce({ data: [{ slug: 'hys', name: 'HYS' }] })
  const wrapper = mount(MeetingMinutes, { global })
  const choose = async (name: string) => {
    await flushPromises()
    wrapper.getComponent(NUpload).vm.$emit('change', { file: { file: new File(['word'], name) } })
    await flushPromises()
  }
  return { wrapper, choose }
}

it('starts each Word import on selection and discards the previous damaged import', async () => {
  const { wrapper, choose } = page()
  post.mockResolvedValueOnce({
    data: {
      ...job,
      status: 'failed',
      error_code: 'MEETING_MINUTES_INVALID',
      message: 'Missing meeting table.'
    }
  })
  await choose('minutes.docx')
  expect(post).toHaveBeenCalledOnce()
  expect((post.mock.calls[0][1] as FormData).get('project_slugs')).toBe('hys')
  expect(wrapper.text()).toContain('Choose corrected file')
  expect(wrapper.text()).not.toContain('MEETING_MINUTES_INVALID')
  post.mockResolvedValueOnce({ data: { ...job, id: 'fixed', input_name: 'fixed.docx' } })
  await choose('fixed.docx')
  expect(wrapper.text()).not.toContain('Missing meeting table.')
  expect(wrapper.text()).toContain('fixed.docx')
  expect(post).toHaveBeenCalledTimes(2)
  expect((post.mock.calls[1][1] as FormData).get('file')).toMatchObject({ name: 'fixed.docx' })
  wrapper.unmount()
})

it.each([true, false])(
  'recovers a lost Word upload only by its exact owner-scoped reference (matches %s)',
  async (match) => {
    const { wrapper, choose } = page()
    post.mockRejectedValueOnce(lost)
    get.mockImplementationOnce(async () => {
      const requestId = post.mock.calls[0][2]?.headers?.['X-Request-ID']
      return { data: { count: 1, results: [{ ...job, request_id: match ? requestId : 'other' }] } }
    })
    await choose('minutes.docx')
    expect(post).toHaveBeenCalledOnce()
    const requestId = post.mock.calls[0][2]?.headers?.['X-Request-ID']
    expect(requestId).toBeTruthy()
    expect(get).toHaveBeenCalledWith('jobs/', {
      params: expect.objectContaining({ kind: job.kind, reference: requestId })
    })
    expect(wrapper.text().includes('Draft review')).toBe(match)
    if (!match) expect(wrapper.text()).toContain('Check import status')
    expect(wrapper.text()).not.toContain(requestId)
    wrapper.unmount()
  }
)

it('offers a localized replacement for an invalid file without an upload', async () => {
  const unregister = registerErrorLanguage(() => 'tr')
  try {
    const { wrapper, choose } = page()
    await choose('minutes.txt')
    expect(wrapper.text()).toContain('Düzeltilmiş dosyayı seç')
    expect(post).not.toHaveBeenCalled()
    wrapper.unmount()
  } finally {
    unregister()
  }
})

it('checks the draft for a published batch when the response is lost without creating another one', async () => {
  get
    .mockResolvedValueOnce(actions)
    .mockResolvedValueOnce({ data: { job_id: 'batch', status: 'failed' } })
  post.mockRejectedValueOnce(lost)
  const wrapper = mount(MeetingActions, { global, props: { draftId: 'draft' } })
  await flushPromises()
  wrapper.getComponent(NPopconfirm).vm.$emit('positive-click')
  await flushPromises()
  expect(post).toHaveBeenCalledOnce()
  expect(get).toHaveBeenCalledTimes(2)
  expect(wrapper.text()).toContain('Resume previous batch')
  expect(wrapper.text()).not.toContain('Create selected subtasks')
  wrapper.unmount()
})

it('retains edits and blocks another write until an uncertain status can be checked', async () => {
  get.mockResolvedValueOnce(actions).mockRejectedValueOnce(lost).mockResolvedValueOnce(actions)
  post.mockRejectedValueOnce(lost)
  const wrapper = mount(MeetingActions, { global, props: { draftId: 'draft' } })
  await flushPromises()
  await wrapper.get('input[type="text"]').setValue('Edited summary')
  wrapper.getComponent(NPopconfirm).vm.$emit('positive-click')
  await flushPromises()
  const button = (text: string) => wrapper.findAll('button').find((item) => item.text() === text)!
  expect(button('Create selected subtasks').attributes('disabled')).toBeDefined()
  await button('Check subtask status').trigger('click')
  await flushPromises()
  expect((wrapper.get('input[type="text"]').element as HTMLInputElement).value).toBe(
    'Edited summary'
  )
  expect(post).toHaveBeenCalledOnce()
  expect(get).toHaveBeenCalledTimes(3)
  wrapper.unmount()
})

it('resumes only the read after reconnecting to JIRA, leaving publication to the user', async () => {
  const expired = {
    response: {
      status: 403,
      data: { code: 'JIRA_SESSION_INVALID', detail: 'JIRA session expired.' }
    }
  }
  get.mockRejectedValueOnce(expired).mockResolvedValueOnce(actions).mockResolvedValueOnce(actions)
  post.mockRejectedValueOnce(expired)
  let prompt!: ReturnType<typeof provideConnectionPrompt>
  const wrapper = mount(
    {
      setup() {
        prompt = provideConnectionPrompt()
        return () => h(MeetingActions, { draftId: 'draft' })
      }
    },
    { global }
  )
  await flushPromises()
  expect(prompt.pending.value?.provider).toBe('jira')
  prompt.pending.value!.finish(true)
  await flushPromises()
  expect(get).toHaveBeenCalledTimes(2)
  wrapper.getComponent(NPopconfirm).vm.$emit('positive-click')
  await flushPromises()
  const button = (text: string) => wrapper.findAll('button').find((item) => item.text() === text)!
  expect(button('Create selected subtasks').attributes('disabled')).toBeDefined()
  await button('Reconnect').trigger('click')
  expect(prompt.pending.value?.provider).toBe('jira')
  prompt.pending.value!.finish(true)
  await flushPromises()
  expect(get).toHaveBeenCalledTimes(3)
  expect(post).toHaveBeenCalledOnce()
  wrapper.unmount()
})

it('removes meeting action data and retry controls if the draft becomes inaccessible', async () => {
  get.mockResolvedValueOnce(actions)
  post.mockRejectedValueOnce({
    response: { status: 403, data: { code: 'FORBIDDEN', detail: 'Access denied.' } }
  })
  const wrapper = mount(MeetingActions, { global, props: { draftId: 'draft' } })
  await flushPromises()
  wrapper.getComponent(NPopconfirm).vm.$emit('positive-click')
  await flushPromises()
  expect(wrapper.text()).toContain('Access denied.')
  expect(wrapper.find('input').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('Retry meeting actions')
  expect(get).toHaveBeenCalledOnce()
  expect(post).toHaveBeenCalledOnce()
  wrapper.unmount()
})
