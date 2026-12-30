// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { NFormItem } from 'naive-ui'
import { expect, it, vi } from 'vitest'
import { naiveUi } from '@/app/plugins/naiveUi'
import DocumentIssueLookup from '@/features/integrations/jira/components/DocumentIssueLookup.vue'
import { resolveDocumentIssue } from '@/features/integrations/jira/api/documentTemplates'

vi.mock('@/features/integrations/jira/api/documentTemplates', () => ({
  resolveDocumentIssue: vi.fn(async () => ({ issue: 'AB_2-14' }))
}))

function lookup() {
  vi.clearAllMocks()
  return mount(DocumentIssueLookup, {
    props: { label: 'Example JIRA issue' },
    global: { plugins: [naiveUi], components: { NFormItem } }
  })
}

it.each([
  ['ab_2-14', 'AB_2-14'],
  [
    'https://jira.test/context/browse/ab_2-14/?view=all#history',
    'https://jira.test/context/browse/ab_2-14'
  ],
  [
    'https://jira.test/context/projects/AB_2/issues/AB_2-14?filter=1',
    'https://jira.test/context/browse/AB_2-14'
  ],
  [
    'https://jira.test/jira/software/projects/AB_2/boards/7?selectedIssue=AB_2-14',
    'https://jira.test/browse/AB_2-14'
  ]
])('normalizes %s on manual submit and shows the resolved key', async (value, expected) => {
  const wrapper = lookup()
  const input = wrapper.get('input')
  await input.setValue(value)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(resolveDocumentIssue).toHaveBeenCalledWith(expected, expect.any(AbortSignal), false)
  expect(input.element.value).toBe('AB_2-14')
  expect(wrapper.emitted('resolved')?.at(-1)).toEqual([{ issue: 'AB_2-14' }])
  wrapper.unmount()
})

it('auto-resolves a pasted board selection without sending unrelated query parameters', async () => {
  const wrapper = lookup()
  const input = wrapper.get('input')
  input.element.value =
    'https://jira.test/ctx/secure/RapidBoard.jspa?rapidView=1&selectedIssue=AB_2-14#tab'
  input.element.dispatchEvent(
    new InputEvent('input', { bubbles: true, inputType: 'insertFromPaste' })
  )
  await flushPromises()
  expect(resolveDocumentIssue).toHaveBeenCalledTimes(1)
  expect(resolveDocumentIssue).toHaveBeenCalledWith(
    'https://jira.test/ctx/browse/AB_2-14',
    expect.any(AbortSignal),
    false
  )
  expect(input.element.value).toBe('AB_2-14')
  wrapper.unmount()
})

it('rejects credentials, ambiguous selections and malformed URLs without submitting them', async () => {
  const wrapper = lookup()
  for (const invalid of [
    'https://user@jira.test/browse/ABC-2',
    'https://jira.test/issues/?selectedIssue=ABC-1&selectedIssue=ABC-2',
    'https://jira.test/browse/ABC-1/extra',
    'https://jira.test/browse/ABC-0',
    'https://jira.test/issues/?selectedIssue=ABC-2%2Fother',
    'not a URL ABC-1'
  ]) {
    await wrapper.get('input').setValue(invalid)
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('JIRA')
  }
  expect(resolveDocumentIssue).not.toHaveBeenCalled()
  wrapper.unmount()
})
