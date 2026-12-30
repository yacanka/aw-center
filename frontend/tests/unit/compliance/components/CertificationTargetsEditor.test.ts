// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import CertificationTargetsEditor from '@/features/compliance/components/CertificationTargetsEditor.vue'

const api = vi.hoisted(() => ({ read: vi.fn(), save: vi.fn() }))
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getPreferences: { language: 'en' } })
}))

vi.mock('@/features/compliance/api/compdocDashboard', () => ({
  readCertificationTargets: api.read,
  saveCertificationTargets: api.save
}))

it('keeps the edited date, loads concurrent changes and requires a separate save', async () => {
  api.read
    .mockResolvedValueOnce({ tc_date: null, stc_date: null, version: 1 })
    .mockResolvedValueOnce({ tc_date: '2027-03-02', stc_date: '2027-05-12', version: 2 })
  api.save
    .mockRejectedValueOnce({ code: 'VERSION_CONFLICT', detail: 'Changed' })
    .mockResolvedValueOnce({ tc_date: '2027-03-20', stc_date: '2027-05-12', version: 3 })
  const slot = { template: '<div><slot/></div>' }
  const wrapper = mount(CertificationTargetsEditor, {
    props: { project: 'demo' },
    global: {
      stubs: {
        NModal: {
          props: ['show'],
          template: '<div v-if="show"><slot/><slot name="footer"/></div>'
        },
        NButton: { template: '<button><slot/></button>' },
        NDatePicker: { name: 'Picker', props: ['formattedValue'], template: '<div />' },
        NFlex: slot,
        NText: slot,
        NForm: slot,
        NFormItem: slot,
        NSpin: slot,
        NAlert: slot,
        NSpace: slot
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
  await flushPromises()
  expect(wrapper.text()).toContain('Not set')
  await click('Set dates')
  wrapper.getComponent({ name: 'Picker' }).vm.$emit('update:formatted-value', '2027-03-20')
  await click('Save')
  await click('Compare current dates')
  expect(wrapper.text()).toContain('02.03.2027')
  expect(api.save).toHaveBeenCalledOnce()
  await click('Save')
  expect(api.save).toHaveBeenLastCalledWith('demo', {
    tc_date: '2027-03-20',
    stc_date: '2027-05-12',
    version: 2
  })
  expect(wrapper.text()).toContain('20.03.2027')
  expect(wrapper.text()).toContain('12.05.2027')
  await click('Edit dates')
  wrapper.getComponent({ name: 'Picker' }).vm.$emit('update:formatted-value', null)
  await click('Cancel')
  expect(wrapper.text()).toContain('20.03.2027')
  wrapper.unmount()
})
