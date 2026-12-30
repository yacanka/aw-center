// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { NUpload, NUploadDragger, NP } from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import UploadPopup from '@/features/tools/components/ddf/UploadPopup.vue'

const store = vi.hoisted(() => ({ saving: false, uploadDdf: vi.fn() }))
vi.mock('@/features/tools/composables/ddfController', () => ({ useDdfController: () => store }))

it('saves each valid selection automatically and opens only a saved document', async () => {
  const wrapper = mount(UploadPopup, {
    global: {
      plugins: [naiveUi],
      components: { NUpload, NUploadDragger, NP },
      stubs: {
        Modal: {
          props: ['show'],
          template: '<section v-if="show"><slot/><slot name="action"/></section>'
        }
      }
    }
  })
  wrapper.vm.setActive(true)
  await flushPromises()
  const upload = wrapper.getComponent(NUpload)
  expect(upload.props('defaultUpload')).toBe(false)
  const choose = async (file: File) => {
    upload.vm.$emit('update:fileList', [{ id: '1', name: file.name, file, status: 'pending' }])
    await flushPromises()
  }
  await choose(new File(['data'], 'wrong.xlsx'))
  expect(wrapper.text()).toContain('Select a non-empty .docx or .docm file.')
  expect(store.uploadDdf).not.toHaveBeenCalled()
  store.uploadDdf
    .mockResolvedValueOnce({ ok: false, feedback: 'Invalid content' })
    .mockResolvedValueOnce({ ok: true, data: { id: 12 } })
  await choose(new File(['data'], 'record.docx'))
  expect(wrapper.text()).not.toContain('Upload and save')
  expect(wrapper.text()).toContain('Invalid content')
  expect(store.uploadDdf).toHaveBeenCalledOnce()
  expect(wrapper.emitted('saved')).toBeUndefined()
  await choose(new File(['corrected'], 'fixed.docm'))
  expect(store.uploadDdf).toHaveBeenCalledTimes(2)
  expect(store.uploadDdf.mock.calls[0][0].get('file').name).toBe('record.docx')
  expect(store.uploadDdf.mock.calls[1][0].get('file').name).toBe('fixed.docm')
  expect(wrapper.emitted('saved')).toEqual([[{ id: 12 }]])
  wrapper.unmount()
})
