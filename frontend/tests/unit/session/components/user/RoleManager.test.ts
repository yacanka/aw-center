// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import RoleManager from '@/features/session/components/user/RoleManager.vue'

const state = vi.hoisted(() => ({
  groupsLoaded: true,
  permissionsLoaded: true,
  getGroups: [{ id: 1, name: 'Editors' }],
  getPermissions: [
    { id: 10, name: 'Edit records' },
    { id: 11, name: 'Read records' }
  ],
  loadGroup: vi.fn(),
  saveGroup: vi.fn()
}))
vi.mock('@/features/session/composables/userAdministrationController', () => ({
  useUserAdministrationController: () => state
}))

it('shows the permission impact and saves against the version opened by the editor', async () => {
  state.loadGroup.mockResolvedValue({
    id: 1,
    name: 'Editors',
    permissions: [state.getPermissions[0]],
    member_count: 4,
    other_role_members: { 10: 2 },
    version: 'opening-version'
  })
  const wrapper = mount(RoleManager, {
    global: {
      stubs: {
        Modal: {
          props: ['show'],
          template: '<div v-if="show"><slot/><slot name="action"/></div>'
        },
        Button: { template: '<button><slot/></button>' },
        Alert: { template: '<div><slot/></div>' },
        Checkbox: {
          props: ['checked'],
          template: `<input type="checkbox" :checked="checked" @change="$emit('update:checked',$event.target.checked)"/>`
        },
        Input: true,
        Empty: true,
        PermissionLabel: true,
        RoleBadge: true
      }
    }
  })
  await wrapper
    .findAll('button')
    .find((button) => button.text() === 'Edit role')!
    .trigger('click')
  await flushPromises()
  const selectedOnly = wrapper.get('.role-form > input[type=checkbox]')
  await selectedOnly.setValue(true)
  expect(wrapper.findAll('.role-permissions input')).toHaveLength(1)
  await selectedOnly.setValue(false)
  const [edit, read] = wrapper.findAll('.role-permissions input')
  await edit.setValue(false)
  await read.setValue(true)
  expect(wrapper.text()).toContain('4 members')
  expect(wrapper.text()).toContain('Added: Read records')
  expect(wrapper.text()).toContain('Removed: Edit records')
  expect(wrapper.text()).toContain('2 members also inherit')
  await wrapper
    .findAll('button')
    .find((button) => button.text() === 'Save role for all members')!
    .trigger('click')
  expect(state.saveGroup).toHaveBeenCalledWith(1, 'Editors', [11], 'opening-version')
  wrapper.unmount()
})
