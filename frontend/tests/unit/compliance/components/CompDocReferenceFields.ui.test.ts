// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import { NFormItemGi, NInput, NSelect } from 'naive-ui'
import { nextTick, reactive } from 'vue'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import CompDocReferenceFields from '@/features/compliance/components/CompDocReferenceFields.vue'

function mountFields(compdoc = reactive(createEmptyCompdoc())) {
  return mount(CompDocReferenceFields, {
    props: { compdoc, original: { ...compdoc }, readonly: false },
    global: {
      components: {
        NFormItemGi,
        ...Object.fromEntries(
          [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS].map((component) => [
            `N${component.name}`,
            component
          ])
        )
      }
    }
  })
}

it('edits multiple methods together and keeps unknown M exclusive', async () => {
  const compdoc = reactive(createEmptyCompdoc())
  const wrapper = mountFields(compdoc)
  try {
    const select = wrapper.findComponent(NSelect)
    expect(select.props('multiple')).toBe(true)
    select.vm.$emit('update:value', ['6', '4', '4'])
    await nextTick()
    expect(compdoc).toMatchObject({ moc: 'M', moc_values: ['4', '6'] })
    expect(select.props('options')?.find((choice) => choice.value === 'M')?.disabled).toBe(true)
    expect(select.props('status')).toBe('warning')
    select.vm.$emit('update:value', [])
    await nextTick()
    expect(compdoc).toMatchObject({ moc: null, moc_values: [] })
    select.vm.$emit('update:value', ['M'])
    await nextTick()
    expect(compdoc).toMatchObject({ moc: 'M', moc_values: [] })
    expect(select.props('options')?.find((choice) => choice.value === '4')?.disabled).toBe(true)
    await wrapper.setProps({ readonly: true })
    expect(select.props('disabled')).toBe(true)
  } finally {
    wrapper.unmount()
  }
})

it('edits Cat as free text and preserves the read-only and changed states', async () => {
  const compdoc = reactive(createEmptyCompdoc())
  const wrapper = mountFields(compdoc)
  try {
    const field = wrapper
      .findAllComponents(NFormItemGi)
      .find((item) => item.props('path') === 'cat')!
    const input = field.findComponent(NInput)
    expect(input.exists()).toBe(true)
    await input.find('input').setValue('Custom cat')
    expect(compdoc.cat).toBe('Custom cat')
    await wrapper.setProps({ readonly: true })
    expect(input.props('status')).toBe('warning')
    expect(input.find('input').attributes('readonly')).toBeDefined()
    expect(input.find('input').attributes('maxlength')).toBe('12')
  } finally {
    wrapper.unmount()
  }
})

it('keeps multiple external contacts in a single multiline field', async () => {
  const compdoc = reactive(createEmptyCompdoc())
  const wrapper = mountFields(compdoc)
  try {
    const field = wrapper
      .findAllComponents(NFormItemGi)
      .find((item) => item.props('path') === 'responsible')!
    const input = field.get('textarea')
    expect(input.attributes('maxlength')).toBe('1024')
    const contacts = 'Team, A\nTeam B\n' + 'X'.repeat(80)
    await input.setValue(contacts)
    expect(compdoc.responsible).toBe(contacts)
    await wrapper.setProps({ readonly: true })
    expect(input.attributes('readonly')).toBeDefined()
    expect(field.findComponent(NInput).props('status')).toBe('warning')
  } finally {
    wrapper.unmount()
  }
})
