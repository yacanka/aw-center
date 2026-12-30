// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { AxiosError } from 'axios'
import { apiClient } from '@/shared/api/http'
import { provideOrganizationController } from '@/features/organization/composables/organizationController'
import { popupStore } from '@/app/stores/popupStore'
import PeopleUpload from '@/features/organization/components/PeopleUpload.vue'

afterEach(() => vi.restoreAllMocks())

describe('people workbook import', () => {
  it.each(['success', 'failure'] as const)(
    'shows rejected rows and waits for directory refresh %s despite a warm cache',
    async (refreshOutcome) => {
      const pinia = createPinia()
      setActivePinia(pinia)
      let finishRefresh!: () => void
      const notification = vi.fn()
      const finish = vi.fn()
      const error = vi.fn()
      const requests: string[] = []
      window.$notification = { success: notification, error: vi.fn() } as never
      window.$loadingBar = { start: vi.fn(), finish, error } as never
      const priorAdapter = apiClient.defaults.adapter
      apiClient.defaults.adapter = async (config) => {
        if (config.method === 'post') {
          const isPreview = (config.data as FormData).get('preview') === 'true'
          requests.push(isPreview ? 'preview' : 'import')
          return {
            config,
            status: 200,
            statusText: 'OK',
            headers: {},
            data: {
              detail: 'People directory import completed.',
              code: isPreview ? 'PEOPLE_IMPORT_PREVIEW' : 'PEOPLE_IMPORT_COMPLETED',
              accepted_count: 1,
              rejected_count: 1,
              rejected: [
                { row: 3, errors: { email: ['Invalid email address. sample@example.test'] } }
              ]
            }
          }
        }
        await new Promise<void>((resolve) => (finishRefresh = resolve))
        if (refreshOutcome === 'failure')
          throw new AxiosError('Directory unavailable', 'ERR_NETWORK', config)
        return {
          config,
          status: 200,
          statusText: 'OK',
          headers: {},
          data: [{ id: 2, person_id: '2', name: 'Imported', email: '' }]
        }
      }
      let controller!: ReturnType<typeof provideOrganizationController>
      const wrapper = mount(
        defineComponent({
          setup() {
            controller = provideOrganizationController()
            controller.project = 'hys'
            controller.peopleFetched = true
            controller.people = [{ id: 1, person_id: '1', name: 'Cached', email: '' }]
            return () => h(PeopleUpload)
          }
        }),
        {
          global: {
            plugins: [pinia],
            stubs: {
              Modal: { template: '<div><slot /><footer><slot name="footer" /></footer></div>' },
              Upload: { name: 'Upload', props: ['defaultUpload'], template: '<div><slot /></div>' },
              NButton: { template: '<button><slot /></button>' },
              NAlert: { template: '<div><slot /></div>' },
              NText: { template: '<span><slot /></span>' },
              NSpace: { template: '<div><slot /></div>' },
              NFlex: { template: '<div><slot /></div>' },
              NIcon: true,
              NUploadDragger: { template: '<div><slot /></div>' }
            }
          }
        }
      )
      try {
        const picker = wrapper.findComponent({ name: 'Upload' })
        expect(picker.props('defaultUpload')).toBe(false)
        expect(wrapper.get('.people-upload-dropzone button').text()).toBe('Choose file')
        expect(wrapper.findAll('footer button').map((button) => button.text())).toEqual(['Cancel'])
        picker.vm.$emit('change', { fileList: [{ file: new File([], 'empty.xlsx') }] })
        await flushPromises()
        expect(wrapper.text()).toContain('Choose a non-empty')
        expect(requests).toEqual([])
        picker.vm.$emit('change', { fileList: [{ file: new File(['workbook'], 'people.xlsx') }] })
        await flushPromises()
        expect(wrapper.get('.people-upload-filename').text()).toBe('people.xlsx')
        expect(requests).toEqual(['preview'])
        expect(finish).toHaveBeenCalledOnce()
        expect(finishRefresh).toBeUndefined()
        expect(notification).not.toHaveBeenCalled()
        expect(wrapper.text()).toContain('1 accepted')
        expect(wrapper.get('details').text()).toContain('Row 3')
        expect(wrapper.get('summary').text()).toContain('Show rows with errors')
        expect(wrapper.text()).not.toContain('sample@example.test')
        expect(wrapper.text()).toContain('Choose corrected file')
        expect(popupStore().visible).toBe(false)
        picker.vm.$emit('change', { fileList: [{ file: new File(['new'], 'correction.xlsx') }] })
        await wrapper.vm.$nextTick()
        expect(wrapper.find('details').exists()).toBe(false)
        expect(wrapper.text()).not.toContain('Import accepted rows')
        await flushPromises()
        expect(requests).toEqual(['preview', 'preview'])
        expect(wrapper.get('footer button:last-child').text()).toBe('Import accepted rows')
        finish.mockClear()
        await wrapper.get('footer button:last-child').trigger('click')
        await flushPromises()
        expect(requests).toEqual(['preview', 'preview', 'import'])
        expect(finish).not.toHaveBeenCalled()
        expect(finishRefresh).toBeTypeOf('function')
        expect(popupStore().visible).toBe(true)
        expect(popupStore().text_content).toContain('3')
        expect(popupStore().text_content).toContain('Invalid email address.')
        expect(popupStore().text_content).not.toContain('sample@example.test')
        finishRefresh()
        await flushPromises()
        if (refreshOutcome === 'success') {
          expect(controller.people.map((person) => person.name)).toEqual(['Imported'])
          expect(finish).toHaveBeenCalledOnce()
          expect(error).not.toHaveBeenCalled()
        } else {
          expect(controller.peopleFetched).toBe(false)
          expect(controller.loading).toBe(false)
          expect(error).toHaveBeenCalledOnce()
          expect(finish).not.toHaveBeenCalled()
        }
        expect(notification.mock.calls[0][0].content).toBe('People directory import completed.')
        expect(popupStore().visible).toBe(true)
        expect(popupStore().text_content).toContain('3')
        expect(popupStore().text_content).toContain('Invalid email address.')
      } finally {
        wrapper.unmount()
        apiClient.defaults.adapter = priorAdapter
      }
    }
  )
})
