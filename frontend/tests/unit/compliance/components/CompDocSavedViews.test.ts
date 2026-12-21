// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { expect, it, vi } from 'vitest'
import type { useCompdocRemoteTable } from '@/features/compliance/composables/remoteTable'
import CompDocSavedViews from '@/features/compliance/components/CompDocSavedViews.vue'

const mocks = vi.hoisted(() => ({ replace: vi.fn(), user: vi.fn() }))
vi.mock('vue-router', () => ({
  useRouter: () => ({ replace: mocks.replace }),
  useRoute: () => ({ query: { dashboard_panel_id: '42', dashboard_risk: 'medium' } })
}))
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({
    get getUser() {
      return { id: mocks.user() }
    }
  })
}))
const Slot = { template: '<div><slot /></div>' }
it('reopens only the current user and project views with the saved panel scope and sort', async () => {
  const user = ref(5)
  mocks.user.mockImplementation(() => user.value)
  const table = {
    snapshotView: () => ({ filters: { panel: [42] }, ordering: '-document_name' }),
    applyView: vi.fn()
  }
  const wrapper = mount(CompDocSavedViews, {
    props: {
      project: 'ozgur',
      table: table as unknown as ReturnType<typeof useCompdocRemoteTable>
    },
    global: {
      stubs: {
        NModal: { props: ['show'], template: '<div v-if="show"><slot /></div>' },
        NSpace: Slot,
        NFlex: Slot,
        NButton: { template: '<button><slot /></button>' },
        NInput: {
          props: ['value'],
          emits: ['update:value'],
          template: `<input :value="value" @input="$emit('update:value',$event.target.value)" />`
        },
        NSelect: {
          props: ['options', 'value'],
          emits: ['update:value'],
          template: `<select :value="value" @change="$emit('update:value',$event.target.value)"><option v-for="o in options" :value="o.value">{{o.label}}</option></select>`
        }
      }
    }
  })
  const button = (label: string) => wrapper.findAll('button').find((b) => b.text() === label)!
  await button('Saved views').trigger('click')
  await wrapper.get('input').setValue('Panel 42')
  await button('Save current view').trigger('click')
  await wrapper.setProps({ project: 'aesa' })
  await button('Saved views').trigger('click')
  expect(wrapper.findAll('option')).toHaveLength(0)
  await wrapper.setProps({ project: 'ozgur' })
  user.value = 9
  await flushPromises()
  await button('Saved views').trigger('click')
  expect(wrapper.findAll('option')).toHaveLength(0)
  user.value = 5
  await flushPromises()
  await button('Saved views').trigger('click')
  await wrapper.get('select').setValue('Panel 42')
  await button('Apply').trigger('click')
  await flushPromises()
  expect(mocks.replace).toHaveBeenCalledWith({
    query: { dashboard_risk: 'medium', dashboard_panel_id: '42' }
  })
  expect(table.applyView).toHaveBeenCalledWith(
    expect.objectContaining({ filters: { panel: [42] }, ordering: '-document_name' })
  )
  wrapper.unmount()
})
