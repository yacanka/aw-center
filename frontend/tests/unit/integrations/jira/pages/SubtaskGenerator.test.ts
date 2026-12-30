// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { expect, it, vi } from 'vitest'
import { create, NUpload, NButton, NSelect } from 'naive-ui'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import ExcelSubtaskGenerator from '@/features/integrations/jira/pages/ExcelSubtaskGenerator.vue'
import {
  fetchSubtaskFields,
  inspectSubtaskWorkbook
} from '@/features/integrations/jira/api/jiraSubtasks'
import SubtaskGenerator from '@/features/integrations/jira/pages/SubtaskGenerator.vue'

vi.mock('@/features/integrations/jira/api/jiraSubtasks', () => ({
  fetchSubtaskFields: vi.fn(),
  inspectSubtaskWorkbook: vi.fn(),
  createManualSubtaskJob: vi.fn()
}))
vi.mock('@/features/integrations/jira/stores/jira', () => ({
  useJiraStore: () => ({ isJiraConnected: true })
}))
vi.mock('@/features/integrations/jira/composables/useSubtaskProgress', () => ({
  useSubtaskProgress: () => ({
    loadingBar: ref({ show: false }),
    workbookProblem: ref(undefined),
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
        NProgress: slot,
        NEllipsis: slot,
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
  vi.useFakeTimers()
  const generate = wrapper.get('button')
  expect(wrapper.text()).not.toContain('Load Fields')
  for (const invalid of [
    'A-1',
    'https://',
    'https://jira.test/other/A-1',
    'https://bad..host/browse/A-1',
    'javascript:alert(1)',
    'https://user@jira.test/browse/A-1',
    'https://jira.test/browse/A-0'
  ]) {
    await input.setValue(invalid)
    await vi.advanceTimersByTimeAsync(600)
  }
  expect(fetchSubtaskFields).not.toHaveBeenCalled()
  await input.setValue('https://jira.test/browse/A-1?selection=abc#anchor')
  await vi.advanceTimersByTimeAsync(500)
  expect(fetchSubtaskFields).not.toHaveBeenCalled()
  await input.trigger('keydown.enter')
  expect(fetchSubtaskFields).toHaveBeenCalledWith(
    'https://jira.test/browse/A-1',
    false,
    expect.any(AbortSignal)
  )
  input.element.value = 'https://jira.test/browse/B-1'
  input.element.dispatchEvent(
    new InputEvent('input', { bubbles: true, inputType: 'insertFromPaste' })
  )
  expect(vi.mocked(fetchSubtaskFields).mock.calls[0][2]?.aborted).toBe(true)
  expect(generate.element.disabled).toBe(true)
  await vi.advanceTimersByTimeAsync(500)
  vi.useRealTimers()
  await flushPromises()
  expect(fetchSubtaskFields).toHaveBeenCalledTimes(2)
  expect(generate.element.disabled).toBe(true)
  expect(wrapper.text()).toContain('Add at least one subtask.')
  wrapper.findComponent({ name: 'SubtaskList' }).vm.$emit('update:list', [{ summary: 'One' }])
  await flushPromises()
  expect(generate.element.disabled).toBe(false)
  expect(generate.text()).toBe('Create 1 subtask for B-1')
  old({ issue: 'A-1', fields: [] })
  await flushPromises()
  expect(wrapper.findComponent({ name: 'SubtaskList' }).props('fields')[0].id).toBe('new-field')
  expect(wrapper.get('[role="status"]').text()).toBe('Fields loaded for B-1.')
  wrapper.unmount()
})

it('matches only unambiguous columns and preserves a cleared mapping', async () => {
  vi.mocked(fetchSubtaskFields)
    .mockClear()
    .mockResolvedValueOnce({
      issue: 'CHN-42',
      fields: [
        { id: 'summary', name: 'Summary' },
        { id: 'description', name: 'Description' },
        { id: 'assignee', name: 'Assignee' },
        { id: 'source-a', name: 'Reference' },
        { id: 'source-b', name: 'Reference' }
      ]
    })
  vi.mocked(inspectSubtaskWorkbook).mockResolvedValueOnce([
    'Summary',
    'Description',
    'Sorumlu',
    'Reference'
  ])
  vi.stubGlobal('$loadingBar', { start: vi.fn(), finish: vi.fn() })
  const wrapper = mount(ExcelSubtaskGenerator, {
    global: {
      plugins: [create({ components: [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS] })]
    }
  })
  try {
    expect(wrapper.findComponent(NUpload).exists()).toBe(false)
    const parent = wrapper.get<HTMLInputElement>('#excel-parent')
    parent.element.value = 'https://jira.test/browse/CHN-42'
    parent.element.dispatchEvent(
      new InputEvent('input', { inputType: 'insertFromPaste', bubbles: true })
    )
    await flushPromises()
    expect(fetchSubtaskFields).toHaveBeenCalledTimes(1)
    const file = new File(['data'], 'source.xlsx')
    wrapper.getComponent(NUpload).vm.$emit('change', { fileList: [{ file }] })
    await flushPromises()
    const button = (name: string) =>
      wrapper.findAllComponents(NButton).find((item) => item.text() === name)!
    expect(button('Analyse workbook')).toBeUndefined()
    expect(inspectSubtaskWorkbook).toHaveBeenCalledOnce()
    expect(inspectSubtaskWorkbook).toHaveBeenCalledWith(file, 'CHN-42')
    const selections = () => wrapper.findAllComponents(NSelect).map((item) => item.props('value'))
    expect(selections()).toEqual([null, null])
    await button('Use Assignee').trigger('click')
    await button('Show all mappings').trigger('click')
    expect(selections()).toEqual(['summary', 'description', 'assignee', null])
    wrapper.getComponent(NSelect).vm.$emit('update:value', null)
    await flushPromises()
    await parent.trigger('keydown.enter')
    await flushPromises()
    expect(selections()).toEqual([null, 'description', 'assignee', null])
    expect(button('Create subtasks for CHN-42').props('disabled')).toBe(true)
    expect(fetchSubtaskFields).toHaveBeenCalledTimes(1)
  } finally {
    wrapper.unmount()
    vi.unstubAllGlobals()
  }
})
