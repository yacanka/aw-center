// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { NDataTable, NFormItem, NTable } from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import TeamcenterDocumentIssues from '@/features/integrations/components/TeamcenterDocumentIssues.vue'

const mocks = vi.hoisted(() => ({ status: vi.fn(), read: vi.fn(), connect: vi.fn() }))
vi.mock('@/features/integrations/composables/useConnectionPrompt', () => ({
  useConnectionPrompt: () => mocks.connect
}))
vi.mock('@/features/integrations/api/personalConnection', () => ({
  fetchPersonalConnection: mocks.status
}))
vi.mock('@/features/integrations/models/revisionLookup', async (original) => ({
  ...(await original<object>()),
  checkRevisions: mocks.read
}))

beforeEach(() => {
  vi.resetAllMocks()
  mocks.status.mockResolvedValue({ configured: true, can_connect: true, state: 'connected' })
  mocks.read.mockImplementation(async (query: string) => ({ query, details: [] }))
})

async function open() {
  const wrapper = mount(TeamcenterDocumentIssues, {
    global: { plugins: [naiveUi], components: { NTable, NDataTable, NFormItem } }
  })
  await flushPromises()
  const input = wrapper.get('textarea')
  async function paste(text: string) {
    await input.trigger('paste', { clipboardData: { getData: () => text } })
    await flushPromises()
  }
  return { wrapper, input, paste }
}

it('checks a single pasted number, keeps typed and multiline queries manual', async () => {
  const { wrapper, input, paste } = await open()
  await paste('Flight manual')
  await paste('A-1\nA-2')
  expect(mocks.read).not.toHaveBeenCalled()
  await paste('A-1')
  expect(mocks.read).toHaveBeenCalledOnce()
  expect(input.element.value).toBe('A-1')
  await input.setValue('A-2')
  await input.trigger('keydown', { key: 'Enter', shiftKey: true })
  expect(mocks.read).toHaveBeenCalledOnce()
  await input.trigger('keydown', { key: 'Enter' })
  await flushPromises()
  expect(mocks.read.mock.calls.map(([value]) => value)).toEqual(['A-1', 'A-2'])
  wrapper.unmount()
})

it('continues a pending number once after connecting, when the original request is still current', async () => {
  mocks.status.mockResolvedValue({ configured: true, can_connect: true, state: 'disconnected' })
  mocks.connect.mockResolvedValueOnce(false).mockResolvedValueOnce(true)
  const { wrapper, paste } = await open()
  await paste('A-1')
  expect(mocks.read).toHaveBeenCalledOnce()
  expect(mocks.read.mock.calls[0][0]).toBe('A-1')
  wrapper.unmount()
})

it('lets the user resolve just the ambiguous title', async () => {
  const { wrapper, input } = await open()
  mocks.read.mockImplementation(async (query: string) => ({
    query,
    details: [],
    candidates: query === 'Manual' ? ['A-1', 'A-2'] : undefined
  }))
  await input.setValue('Manual\nB-1')
  await input.trigger('keydown', { key: 'Enter', ctrlKey: true })
  await flushPromises()
  await wrapper
    .findAll('button')
    .find((button) => button.text() === 'A-2')!
    .trigger('click')
  await flushPromises()
  expect(input.element.value).toBe('A-2\nB-1')
  expect(mocks.read.mock.calls.map(([value]) => value)).toEqual(['Manual', 'B-1', 'A-2'])
  wrapper.unmount()
})
