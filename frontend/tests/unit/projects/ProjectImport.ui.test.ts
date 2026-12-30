// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import ProjectImport from '@/features/projects/components/ProjectImport.vue'

const api = vi.hoisted(() => ({ inspect: vi.fn(), confirm: vi.fn() }))
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getPreferences: { language: 'en' } })
}))

vi.mock('@/features/projects/api/projectManagement', () => ({
  previewProjects: api.inspect,
  confirmProjects: api.confirm
}))
const slot = { template: '<div><slot /></div>' }
it('refreshes differences after a conflict and re-confirms only still eligible projects', async () => {
  const row = (slug: string, status = 'changed') => ({ slug, status, changes: {}, errors: [] })
  api.inspect
    .mockResolvedValueOnce({ rows: [row('left'), row('right')], confirmation_token: 'initial' })
    .mockResolvedValueOnce({
      rows: [row('right'), row('left', 'same'), row('other')],
      confirmation_token: 'fresh'
    })
  api.confirm
    .mockRejectedValueOnce({ code: 'PROJECT_CONFLICT', detail: 'Catalog changed' })
    .mockResolvedValueOnce({ created: 0, updated: 1, skipped: 2, errors: 0 })
  const wrapper = mount(ProjectImport, {
    global: {
      stubs: {
        NDrawer: slot,
        NDrawerContent: { template: '<div><slot /><slot name="footer"/></div>' },
        FileDropzone: { name: 'Picker', template: '<div />' },
        NSelect: true,
        NAlert: slot,
        NSpace: slot,
        NText: slot,
        NFlex: slot,
        NButton: { template: '<button><slot /></button>' },
        NDataTable: { name: 'Grid', props: ['checkedRowKeys'], template: '<div />' }
      }
    }
  })
  const click = async (label: string) => {
    await wrapper
      .findAll('button')
      .find((button) => button.text() === label)!
      .trigger('click')
    await flushPromises()
  }
  const file = new File(['[]'], 'projects.json')
  wrapper.getComponent({ name: 'Picker' }).vm.$emit('selected', file)
  await flushPromises()
  expect(api.inspect).toHaveBeenCalledExactlyOnceWith(file)
  expect(api.confirm).not.toHaveBeenCalled()
  wrapper.getComponent({ name: 'Grid' }).vm.$emit('update:checked-row-keys', [0, 1])
  await flushPromises()
  await click('Confirm 2 projects')
  expect(wrapper.findComponent({ name: 'Grid' }).exists()).toBe(false)
  await click('Refresh differences')
  expect(api.confirm).toHaveBeenCalledOnce()
  expect(wrapper.getComponent({ name: 'Grid' }).props('checkedRowKeys')).toEqual([0])
  await click('Confirm 1 project')
  expect(api.confirm).toHaveBeenLastCalledWith(file, 'fresh', ['right'])
  expect(wrapper.emitted('saved')).toHaveLength(1)
  wrapper.unmount()
})
