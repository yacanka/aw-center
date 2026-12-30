// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, ref } from 'vue'
import { expect, it, vi } from 'vitest'
import CoverPageCreator from '@/features/compliance/pages/CoverPageCreator.vue'

const mocks = vi.hoisted(() => ({ create: vi.fn(), inspect: vi.fn(), choose: vi.fn() }))
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getUser: {}, getPreferences: { language: 'en' } })
}))
vi.mock('@/features/tools/api/excelTools', () => ({ inspectExcelColumns: mocks.inspect }))
vi.mock('@/features/jobs/api/jobs', () => ({ createCoverPageJob: mocks.create }))
vi.mock('@/features/jobs/composables/usePageJob', () => ({
  usePageJob() {
    const job = ref()
    return {
      active: ref(false),
      job,
      errorMessage: ref(''),
      setJob: (next: unknown) => (job.value = next)
    }
  }
}))
const Slot = { template: '<div><slot /></div>' }
const Picker = defineComponent({
  name: 'NUpload',
  template: '<div><slot /></div>',
  methods: { openOpenFileDialog: mocks.choose }
})

it('inspects each selection immediately and only queues a checked workbook on explicit creation', async () => {
  const wrapper = mount(CoverPageCreator, {
    global: {
      stubs: {
        NUpload: Picker,
        NUploadDragger: Slot,
        NAlert: Slot,
        NSpace: Slot,
        NP: Slot,
        NText: Slot,
        NCard: Slot,
        NFlex: Slot,
        PageJobStatus: true,
        NButton: { template: '<button><slot /></button>' }
      }
    }
  })
  const pick = (name: string) =>
    wrapper.getComponent(Picker).vm.$emit('change', {
      fileList: [{ file: new File(['data'], name) }]
    })
  const click = async (text: string) => {
    await wrapper
      .findAll('button')
      .find((button) => button.text() === text)!
      .trigger('click')
    await flushPromises()
  }
  const columns = wrapper.get('details div').text().split(', ')
  mocks.inspect.mockResolvedValueOnce(columns.slice(1)).mockResolvedValue(columns)
  mocks.create.mockResolvedValueOnce({
    status: 'succeeded',
    result_summary: {
      type: 'cover_pages',
      created_count: 2,
      skipped_count: 3,
      skipped_rows: [12, 18, 24].map((row) => ({ row, missing: ['Cover Page Number'] }))
    }
  })
  pick('invalid.txt')
  await flushPromises()
  expect(mocks.inspect).not.toHaveBeenCalled()
  pick('first.xlsx')
  await flushPromises()
  expect(mocks.inspect).toHaveBeenCalledOnce()
  expect(wrapper.text()).toContain('first row of the workbook: Cover Page Number.')
  expect(mocks.create).not.toHaveBeenCalled()
  await click('Choose corrected file')
  expect(mocks.choose).toHaveBeenCalledOnce()
  pick('second.xlsx')
  await flushPromises()
  expect(mocks.inspect).toHaveBeenCalledTimes(2)
  expect(mocks.create).not.toHaveBeenCalled()
  await click('Create and download')
  expect(mocks.create).toHaveBeenCalledWith(mocks.inspect.mock.calls[1][0])
  expect(mocks.inspect).toHaveBeenCalledTimes(2)
  expect(wrapper.text()).toContain('2 cover pages created. 3 rows skipped.')
  expect(wrapper.findAll('li').map((row) => row.text())).toEqual(
    [12, 18, 24].map((number) => `Row ${number} needs Cover Page Number`)
  )
  await click('Choose corrected file')
  expect(mocks.choose).toHaveBeenCalledTimes(2)
  pick('final.xlsx')
  await flushPromises()
  expect(mocks.inspect).toHaveBeenCalledTimes(3)
  expect(wrapper.text()).not.toContain('rows skipped')
  expect(mocks.create).toHaveBeenCalledOnce()
  wrapper.unmount()
})
