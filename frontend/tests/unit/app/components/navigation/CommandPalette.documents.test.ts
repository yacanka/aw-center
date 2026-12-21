// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils'
import { ref, nextTick } from 'vue'
import { expect, it, vi } from 'vitest'
import CommandPalette from '@/app/components/navigation/CommandPalette.vue'

const state = vi.hoisted(() => ({ search: vi.fn(), push: vi.fn(), role: vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ path: '/compdocs/ozgur', params: { project: 'ozgur' } }),
  useRouter: () => ({
    push: state.push,
    resolve: ({ query }: { query: { document: string } }) => ({
      fullPath: `/compdocs/ozgur?document=${query.document}`
    })
  })
}))
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({
    getUser: { id: 1, dashboard_only: true },
    getPreferences: { language: 'en' }
  })
}))
vi.mock('@/features/projects/stores/projectCatalog', () => ({
  useProjectCatalogStore: () => ({ hasManagementRole: state.role })
}))
vi.mock('@/features/compliance/api/documentSearch', () => ({
  searchProjectDocuments: state.search
}))

it('shows authorized document hits in the restricted layout and clears a late hit on revocation', async () => {
  vi.useFakeTimers()
  const allowed = ref(true)
  state.role.mockImplementation(() => allowed.value)
  let finish!: (rows: unknown[]) => void
  state.search
    .mockResolvedValueOnce([
      { id: 'doc', document_name: 'Selected document', document_no: 'D-123', cover_page_no: 'C-1' }
    ])
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve
        })
    )
  const wrapper = mount(CommandPalette, {
    props: { documentsOnly: true, options: [{ key: '/jobs', label: 'General jobs' }] },
    global: {
      stubs: {
        NButton: { template: '<button><slot /></button>' },
        NModal: { props: ['show'], template: '<div v-if="show"><slot /></div>' },
        NInput: {
          props: ['value'],
          emits: ['update:value'],
          methods: { focus() {} },
          template: `<input :value="value" @input="$emit('update:value', $event.target.value)" />`
        },
        NTag: true,
        NText: true,
        NEmpty: true,
        NCheckbox: true
      }
    }
  })
  try {
    await wrapper.get('button').trigger('click')
    expect(wrapper.text()).not.toContain('General jobs')
    await wrapper.get('input').setValue('D-123')
    await vi.advanceTimersByTimeAsync(260)
    expect(wrapper.get('[role=option]').text()).toContain('Selected document')
    await wrapper.get('[role=option]').trigger('click')
    expect(state.push).toHaveBeenCalledWith('/compdocs/ozgur?document=doc')
    await wrapper.get('button').trigger('click')
    await wrapper.get('input').setValue('C-1')
    await vi.advanceTimersByTimeAsync(260)
    const signal = state.search.mock.lastCall![2]
    allowed.value = false
    await nextTick()
    finish([{ id: 'late', document_name: 'Late private result' }])
    await flushPromises()
    expect(signal.aborted).toBe(true)
    expect(wrapper.find('[role=option]').exists()).toBe(false)
    expect(wrapper.find('.command-trigger').exists()).toBe(false)
  } finally {
    wrapper.unmount()
    vi.useRealTimers()
  }
})
