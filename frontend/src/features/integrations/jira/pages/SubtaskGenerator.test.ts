// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { expect, it, vi } from 'vitest'
import { fetchSubtaskFields } from '../api/jiraSubtasks'
import SubtaskGenerator from './SubtaskGenerator.vue'

vi.mock('../api/jiraSubtasks', () => ({
  fetchSubtaskFields: vi.fn(),
  createManualSubtaskJob: vi.fn()
}))
vi.mock('../stores/jira', () => ({ useJiraStore: () => ({ isJiraConnected: true }) }))
vi.mock('../composables/useSubtaskProgress', () => ({
  useSubtaskProgress: () => ({
    loadingBar: ref({ show: false }),
    busy: ref(false),
    submit: vi.fn()
  })
}))

it('uses only the schema for the current parent after out-of-order field loads', async () => {
  type Fields = Awaited<ReturnType<typeof fetchSubtaskFields>>
  let old!: (value: Fields) => void
  vi.mocked(fetchSubtaskFields)
    .mockReturnValueOnce(
      new Promise((resolve) => {
        old = resolve
      })
    )
    .mockResolvedValueOnce({ issue: 'B-1', fields: [{ id: 'new-field', name: 'B field' }] })
  window.$notification = { success: vi.fn(), error: vi.fn() } as never
  const slot = { template: '<div><slot /></div>' }
  const wrapper = mount(SubtaskGenerator, {
    global: {
      stubs: {
        NFlex: slot,
        NCard: slot,
        NGrid: slot,
        NGridItem: slot,
        NInput: {
          props: ['value'],
          template: `<input :value="value" @input="$emit('update:value', $event.target.value)"/>`
        },
        NButton: { template: '<button><slot /></button>' },
        SubtaskList: { name: 'SubtaskList', props: ['fields', 'list'], template: '<div />' }
      }
    }
  })
  const input = wrapper.get('input')
  const [load, generate] = wrapper.findAll('button')
  await input.setValue('A-1')
  await load.trigger('click')
  await input.setValue('B-1')
  expect(generate.element.disabled).toBe(true)
  await load.trigger('click')
  await flushPromises()
  expect(generate.element.disabled).toBe(false)
  old({ issue: 'A-1', fields: [] })
  await flushPromises()
  expect(wrapper.findComponent({ name: 'SubtaskList' }).props('fields')[0].id).toBe('new-field')
  expect(window.$notification.success).toHaveBeenCalledTimes(1)
  wrapper.unmount()
})
