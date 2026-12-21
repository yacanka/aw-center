// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { NButton, NDynamicInput, NInput } from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import DDFPopup from '@/features/tools/components/ddf/DDFPopup.vue'

const { createDdf, updateDdf } = vi.hoisted(() => ({ createDdf: vi.fn(), updateDdf: vi.fn() }))
vi.mock('@/features/tools/composables/ddfController', () => ({
  useDdfController: () => ({ createDdf, updateDdf })
}))
vi.mock('@/shared/composables/forms', () => ({ validateForm: async () => true }))
vi.mock('@vicons/fluent', () => ({ Edit24Regular: { template: '<span />' } }))

const layout = { template: '<div><slot/></div>' }
function editor() {
  return mount(DDFPopup, {
    global: {
      plugins: [naiveUi],
      components: { NDynamicInput },
      stubs: {
        Modal: {
          props: ['show'],
          template: '<div v-if="show"><slot name="header-extra"/><slot/><slot name="action"/></div>'
        },
        Grid: layout,
        NGridItem: layout,
        FormItemGridItem: layout,
        NDatePicker: true,
        Collapse: layout,
        CollapseItem: layout
      }
    }
  })
}

const record = {
  id: 4,
  project: 'Example',
  doc_name: 'Name',
  doc_no: 'DOC-1',
  doc_issue: 'A',
  date: '2026-10-13',
  commentor: 'Reviewer',
  comments: [
    ['1', '', 'First'],
    ['2', 'Section', 'Second', 'Response', 'Status', 'Reference']
  ],
  comments_revision: 'original',
  comment_types: ['Teknik Görüş', 'Bilgi Görüşü']
}

beforeEach(() => vi.resetAllMocks())

describe('DDF editor', () => {
  it('creates a real row, submits only writable data and leaves a failed draft open for retry', async () => {
    const wrapper = editor()
    wrapper.vm.openModal(undefined, 'new')
    await nextTick()
    const rows = wrapper.getComponent(NDynamicInput)
    await rows.get('button').trigger('click')
    expect(rows.props('value')).toEqual([['', '', '', '']])
    await rows.get('textarea[placeholder="Comment"]').setValue('Review')
    await nextTick()
    const save = wrapper.findAllComponents(NButton).find((button) => button.text() === 'New')!
    createDdf.mockResolvedValueOnce({ ok: false }).mockResolvedValueOnce({ ok: true })
    save.vm.$emit('click')
    await flushPromises()
    expect(rows.props('value')).toEqual([['', '', 'Review', '']])
    const submitted = createDdf.mock.calls[0][0]
    expect(submitted.comments).toEqual([['', '', 'Review', '']])
    expect(submitted).not.toHaveProperty('comment_types')
    expect(submitted).not.toHaveProperty('id')
    save.vm.$emit('click')
    await flushPromises()
    expect(wrapper.findComponent(NDynamicInput).exists()).toBe(false)
    wrapper.unmount()
  })

  it('submits just the changed name from an older editor', async () => {
    const wrapper = editor()
    wrapper.vm.openModal(record, 'update')
    await nextTick()
    wrapper.findAllComponents(NInput)[1].vm.$emit('update:value', 'Renamed')
    updateDdf.mockResolvedValue({ ok: true })
    wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Update')!
      .vm.$emit('click')
    await flushPromises()
    expect(updateDdf).toHaveBeenCalledExactlyOnceWith(4, { doc_name: 'Renamed' })
    expect(record.doc_name).toBe('Name')
    wrapper.unmount()
  })

  it('removes the first row without trimming imported columns or carrying classifications forward', async () => {
    const wrapper = editor()
    wrapper.vm.openModal(record, 'update')
    await nextTick()
    const rows = wrapper.getComponent(NDynamicInput)
    await rows.get('button').trigger('click')
    updateDdf.mockResolvedValue({ ok: true })
    wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Update')!
      .vm.$emit('click')
    await flushPromises()
    expect(updateDdf).toHaveBeenCalledExactlyOnceWith(4, {
      comments: [['2', 'Section', 'Second', 'Response', 'Status', 'Reference']],
      comments_revision: 'original'
    })
    expect(record.comments).toHaveLength(2)
    wrapper.unmount()
  })

  it('requires an explicit conversion before rewriting a legacy object row', async () => {
    const wrapper = editor()
    const legacy = { date: '2026-12-01', 0: '1', 2: 'Legacy review' }
    wrapper.vm.openModal({ ...record, comments: [legacy, record.comments[1]] }, 'update')
    await nextTick()
    const rows = wrapper.getComponent(NDynamicInput)
    expect(rows.props('disabled')).toBe(true)
    const convert = wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Convert comments')!
    await convert.trigger('click')
    expect(rows.props('disabled')).toBe(false)
    updateDdf.mockResolvedValue({ ok: true })
    wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Update')!
      .vm.$emit('click')
    await flushPromises()
    expect(updateDdf).toHaveBeenCalledExactlyOnceWith(4, {
      comments: [['1', '', 'Legacy review', ''], record.comments[1]],
      comments_revision: 'original'
    })
    wrapper.unmount()
  })

  it('leaves unsupported old content untouched when editing other fields', async () => {
    const wrapper = editor()
    const unsupported = { date: '2026-12-01', 2: 'Old review', additional: 'Preserve' }
    wrapper.vm.openModal({ ...record, comments: [unsupported] }, 'update')
    await nextTick()
    expect(wrapper.text()).toContain('unsupported comment format')
    expect(wrapper.findComponent(NDynamicInput).exists()).toBe(false)
    wrapper.findAllComponents(NInput)[1].vm.$emit('update:value', 'Renamed')
    updateDdf.mockResolvedValue({ ok: true })
    wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Update')!
      .vm.$emit('click')
    await flushPromises()
    expect(updateDdf).toHaveBeenCalledExactlyOnceWith(4, { doc_name: 'Renamed' })
    wrapper.unmount()
  })
})
