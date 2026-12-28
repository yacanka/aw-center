// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { NDataTable } from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import DDFAssistant from '@/features/tools/pages/DDFAssistant.vue'

const { get, post, open, promptConnection } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  open: vi.fn(),
  promptConnection: vi.fn()
}))
vi.mock('@/shared/api/http', () => ({ apiClient: { get, post } }))
vi.mock('@/shared/services/notify', () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }))
vi.mock('@/app/stores/popupStore', () => ({ popupStore: () => ({ open }) }))
vi.mock('@/features/integrations/composables/useConnectionPrompt', () => ({
  useConnectionPrompt: () => promptConnection
}))
vi.mock('@/features/tools/components/ddf/Graph.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/features/tools/components/ddf/UploadPopup.vue', () => ({
  default: { template: '<div />' }
}))
vi.mock('@/features/tools/components/ddf/DDFPopup.vue', () => ({
  default: { template: '<div />' }
}))
vi.mock('@vicons/fluent', () => {
  const icon = { template: '<span />' }
  return {
    ChannelAdd24Regular: icon,
    Add24Regular: icon,
    DataBarVertical24Regular: icon,
    Delete24Regular: icon,
    Eye24Regular: icon
  }
})

function page(types: string[] = []) {
  return {
    data: {
      count: 11,
      next: null,
      previous: null,
      results: [
        {
          id: 1,
          project: 'Demo',
          doc_no: '1',
          doc_name: 'Report',
          doc_issue: 'A',
          date: '2026-10-13',
          commentor: 'Reviewer',
          comments: [['1', '', 'Review']],
          comment_types: types,
          comments_revision: 'initial'
        }
      ]
    }
  }
}

beforeEach(() => vi.resetAllMocks())

it('reviews refreshed comments without repeating an assessment after a conflict', async () => {
  const newer = page()
  newer.data.results[0].comments_revision = 'latest'
  newer.data.results[0].comments = [['1', '', 'Latest comment']]
  get.mockResolvedValueOnce(page()).mockResolvedValueOnce(newer)
  post.mockRejectedValueOnce({
    response: { status: 409, data: { code: 'DDF_ASSESSMENT_CONFLICT', detail: 'Updated' } }
  })
  const wrapper = mount(DDFAssistant, { global: { plugins: [naiveUi] } })
  await flushPromises()
  const click = (text: string) =>
    wrapper
      .findAll('button')
      .find((item) => item.text() === text)!
      .trigger('click')
  await click('Analyze')
  await flushPromises()
  await click('Review current comments')
  expect(open).toHaveBeenCalledWith('Comments', ['Latest comment'])
  expect(post).toHaveBeenCalledOnce()
  wrapper.unmount()
})

it('keeps the last selected assessment visible when another row finishes later', async () => {
  const documents = page()
  documents.data.results.push({ ...documents.data.results[0], id: 2, doc_no: '2' })
  get.mockResolvedValue(documents)
  let resolveFirst!: (response: { data: string[] }) => void
  post
    .mockReturnValueOnce(new Promise((resolve) => (resolveFirst = resolve)))
    .mockResolvedValueOnce({ data: ['Second result'] })
  const wrapper = mount(DDFAssistant, { global: { plugins: [naiveUi] } })
  await flushPromises()
  const actions = wrapper.findAll('button').filter((button) => button.text() === 'Analyze')
  await actions[0].trigger('click')
  await actions[1].trigger('click')
  await flushPromises()
  expect(open).toHaveBeenCalledWith('Result', ['Second result'], false)
  resolveFirst({ data: ['First result'] })
  await flushPromises()
  expect(get).toHaveBeenCalledTimes(3)
  expect(open).toHaveBeenCalledTimes(1)
  wrapper.unmount()
})

it('retries an unsuccessful list read, navigates pages and displays refreshed analysis', async () => {
  get
    .mockRejectedValueOnce({
      response: { status: 500, data: { code: 'ERROR', detail: 'Read failed.' } }
    })
    .mockResolvedValueOnce(page())
    .mockResolvedValueOnce(page())
    .mockResolvedValueOnce(page(['Teknik Görüş']))
  const wrapper = mount(DDFAssistant, { global: { plugins: [naiveUi] } })
  const button = (label: string) => wrapper.findAll('button').find((item) => item.text() === label)!
  await flushPromises()
  expect(wrapper.text()).toContain('Read failed.')
  await button('Retry').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('13.10.2026')
  const table = wrapper.getComponent(NDataTable)
  table.vm.$emit('update:page', 2)
  await flushPromises()
  expect(table.props('pagination')).toMatchObject({ page: 2, itemCount: 11 })
  await button('Show').trigger('click')
  expect(open).toHaveBeenCalledWith('Comments', ['Review'])
  post.mockRejectedValueOnce({
    response: {
      status: 403,
      data: { code: 'INTEGRATION_CONNECTION_REQUIRED', detail: 'Connect.' }
    }
  })
  await button('Analyze').trigger('click')
  await flushPromises()
  expect(promptConnection).toHaveBeenCalledExactlyOnceWith('ai-chat')
  promptConnection.mockResolvedValueOnce(true)
  await button('Connect AI Chat').trigger('click')
  await flushPromises()
  expect(promptConnection).toHaveBeenCalledTimes(2)
  expect(post).toHaveBeenCalledTimes(1)
  expect(button('Connect AI Chat')).toBeUndefined()
  post.mockResolvedValueOnce({ data: ['[Teknik Görüş] Review'] })
  await button('Analyze').trigger('click')
  await flushPromises()
  expect(get).toHaveBeenLastCalledWith('tools/ddf/', { params: { page: 2, page_size: 10 } })
  expect(open).toHaveBeenCalledWith('Result', ['[Teknik Görüş] Review'], false)
  await button('Show').trigger('click')
  expect(open).toHaveBeenLastCalledWith('Comments', ['[Teknik Görüş] Review'])
  wrapper.unmount()
})
