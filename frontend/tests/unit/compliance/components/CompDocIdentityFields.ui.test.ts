// @vitest-environment jsdom
import { reactive } from 'vue'
import { mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { NFormItemGi, NSelect } from 'naive-ui'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import CompDocIdentityFields from '@/features/compliance/components/CompDocIdentityFields.vue'

vi.mock('@/features/compliance/composables/compdocController', () => ({
  useCompdocController: () => ({
    getPanels: [
      { id: 1, name: 'Systems', ata_chapters: [{ ata: '27-00' }, { ata: '28-00' }] },
      { id: 3, name: 'Structures', ata_chapters: [{ ata: '53-00' }] }
    ],
    getPanelOptions: [],
    getSignaturePanelOptions: []
  })
}))

it('assigns chapters per panel, resolves an imported chapter and preserves other assignments', async () => {
  const compdoc = reactive({
    ...createEmptyCompdoc(),
    panel_assignments: [{ panel: 1, name: 'Systems', ata_chapters: ['27-00'] }],
    unassigned_ata_chapters: ['28-00', '99-00']
  })
  const wrapper = mount(CompDocIdentityFields, {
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
  try {
    const company = wrapper.get('input[aria-label="Company"]')
    expect(company.attributes('maxlength')).toBe('128')
    await company.setValue('Acme')
    expect(compdoc.company).toBe('Acme')
    const field = (label: string) =>
      wrapper
        .findAllComponents(NFormItemGi)
        .find((item) => item.props('label') === label)!
        .findComponent(NSelect)
    const panels = field('Panels')
    expect(panels.props('multiple')).toBe(true)
    panels.vm.$emit('update:value', ['Systems', 'Structures', 'New panel'])
    await wrapper.vm.$nextTick()
    const systems = field('ATA chapters · Systems')
    expect(systems.props('options')).toEqual([
      { label: '27-00', value: '27-00' },
      { label: '28-00', value: '28-00' }
    ])
    systems.vm.$emit('update:value', ['27-00', '28-00'])
    field('ATA chapters · Structures').vm.$emit('update:value', ['53-00'])
    await wrapper.vm.$nextTick()
    expect(compdoc.panel_assignments).toEqual([
      { panel: 1, name: 'Systems', ata_chapters: ['27-00', '28-00'] },
      { panel: 3, name: 'Structures', ata_chapters: ['53-00'] },
      { panel: null, name: 'New panel', ata_chapters: [] }
    ])
    expect(compdoc.unassigned_ata_chapters).toEqual(['99-00'])
    panels.vm.$emit('update:value', ['Systems', 'New panel'])
    await wrapper.vm.$nextTick()
    expect(compdoc.panel_assignments.map((item) => item.name)).toEqual(['Systems', 'New panel'])
    await wrapper.setProps({ readonly: true })
    expect(company.attributes('readonly')).toBeDefined()
    expect(systems.props('disabled')).toBe(true)
    expect(panels.props('disabled')).toBe(true)
  } finally {
    wrapper.unmount()
  }
})
