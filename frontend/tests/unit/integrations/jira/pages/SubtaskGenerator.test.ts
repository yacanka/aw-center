// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { expect, it, vi } from 'vitest'
import { fetchSubtaskFields } from '@/features/integrations/jira/api/jiraSubtasks'
import SubtaskGenerator from '@/features/integrations/jira/pages/SubtaskGenerator.vue'

vi.mock('@/features/integrations/jira/api/jiraSubtasks', () => ({
  fetchSubtaskFields: vi.fn(),
  createManualSubtaskJob: vi.fn()
}))
vi.mock('@/features/integrations/jira/stores/jira', () => ({
  useJiraStore: () => ({ isJiraConnected: true })
}))
vi.mock('@/features/integrations/jira/composables/useSubtaskProgress', () => ({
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
  const slot = { template: '<div><slot /></div>' }
  const wrapper = mount(SubtaskGenerator, {
    global: {
      stubs: {
        NText: slot,
        NFormItem: slot,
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
  expect(wrapper.get('[role="status"]').text()).toBe('Fields loaded for B-1.')
  wrapper.unmount()
})
