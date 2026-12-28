// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { describe, beforeEach, expect, it, vi } from 'vitest'
import { NButton, NInputNumber, NSelect, NUpload, NDataTable } from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import { splitPdfArchive } from '@/features/tools/api/pdfTools'
import { previewMediaConversion, type MediaPreviewResult } from '@/features/tools/api/mediaTools'
import { saveBlobAsFile } from '@/shared/services/download'
import { parseOutlookMessage } from '@/features/tools/api/outlookMessages'
import { downloadOutlookAttachmentBlob } from '@/features/tools/api/outlookAttachmentFiles'
import MediaConverter from '@/features/tools/pages/MediaConverter.vue'
import PdfSplit from '@/features/tools/pages/PdfSplit.vue'
import Outlook from '@/features/tools/pages/Outlook.vue'

vi.mock('@/features/tools/api/pdfTools', () => ({ splitPdfArchive: vi.fn() }))
vi.mock('@/features/tools/api/mediaTools', () => ({ previewMediaConversion: vi.fn() }))
vi.mock('@/features/tools/api/outlookMessages', () => ({ parseOutlookMessage: vi.fn() }))
vi.mock('@/features/tools/api/outlookAttachmentFiles', () => ({
  downloadOutlookAttachmentBlob: vi.fn()
}))
vi.mock('@/shared/services/download', () => ({ saveBlobAsFile: vi.fn() }))
vi.mock('@/features/jobs/composables/usePageJob', () => ({
  usePageJob: () => ({ active: ref(false), job: ref(null), errorMessage: ref(''), reset: vi.fn() })
}))
vi.mock('@/features/jobs/api/jobs', () => ({
  fetchJobs: vi.fn().mockResolvedValue({ results: [] })
}))
vi.mock('@/shared/composables/mediaQuery', () => ({ useMediaQuery: () => false }))
vi.mock('vue-router', async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({})
}))

const layout = { template: '<div><slot/></div>' }
const global = {
  plugins: [naiveUi],
  components: { NUpload, NInputNumber, NSelect },
  stubs: {
    NGrid: layout,
    NGi: layout,
    NGridItem: layout,
    NFormItemGi: layout,
    NUploadDragger: layout,
    NFormItem: layout,
    NP: layout,
    NDescriptions: layout,
    NDescriptionsItem: layout,
    PageJobStatus: true,
    MediaUploadDropzone: true
  }
}
beforeEach(() => {
  vi.resetAllMocks()
  Object.assign(window, {
    $loadingBar: { start: vi.fn(), finish: vi.fn(), error: vi.fn() },
    $message: { error: vi.fn(), warning: vi.fn() },
    $notification: { error: vi.fn(), success: vi.fn() }
  })
})

describe('document and media tools', () => {
  it('locks the PDF request, retries the same file after failure and downloads a ZIP', async () => {
    const wrapper = mount(PdfSplit, {
      global: { ...global, stubs: { ...global.stubs, Grid: layout, GridItem: layout } }
    })
    const file = new File(['test'], 'ten.pages.pdf', { type: 'application/pdf' })
    wrapper.getComponent(NUpload).vm.$emit('change', { fileList: [{ name: file.name, file }] })
    expect(splitPdfArchive).not.toHaveBeenCalled()
    wrapper.getComponent(NSelect).vm.$emit('update:value', 'pages_per_parts')
    await nextTick()
    expect(wrapper.findAllComponents(NInputNumber)).toHaveLength(1)
    wrapper.getComponent(NInputNumber).vm.$emit('update:value', 4)
    let reject!: (error: Error) => void
    vi.mocked(splitPdfArchive).mockImplementationOnce(
      () =>
        new Promise((_, fail) => {
          reject = fail
        })
    )
    await nextTick()
    const action = wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Split and download')!
    action.vm.$emit('click')
    action.vm.$emit('click')
    await nextTick()
    expect(action.props('disabled')).toBe(true)
    expect(splitPdfArchive).toHaveBeenCalledTimes(1)
    reject(new Error('retry'))
    await flushPromises()
    expect(action.props('disabled')).toBe(false)
    const archive = new Blob(['archive'])
    vi.mocked(splitPdfArchive).mockResolvedValueOnce(archive)
    action.vm.$emit('click')
    await flushPromises()
    expect(splitPdfArchive).toHaveBeenLastCalledWith(file, { parts: null, pages_per_parts: 4 })
    expect(saveBlobAsFile).toHaveBeenCalledWith(archive, 'ten.pages.zip')
    wrapper.unmount()
  })

  it.each([
    ['a.jpg', 'png'],
    ['a.wav', 'mp3'],
    ['a.mov', 'mp4']
  ])('chooses the default output for %s without uploading', async (name, extension) => {
    const wrapper = mount(MediaConverter, { global })
    wrapper
      .getComponent({ name: 'MediaUploadDropzone' })
      .vm.$emit('selected', new File(['a'], name))
    await nextTick()
    expect(wrapper.findComponent(NSelect).props('value')).toBe(extension)
    expect(previewMediaConversion).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('drops a late estimate after a bitrate change and clears a displayed estimate after a file change', async () => {
    const wrapper = mount(MediaConverter, { global })
    const picker = wrapper.getComponent({ name: 'MediaUploadDropzone' })
    picker.vm.$emit('selected', new File(['a'], 'a.mp4'))
    await nextTick()
    let finish!: (estimate: MediaPreviewResult) => void
    vi.mocked(previewMediaConversion).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve
        })
    )
    const preview = wrapper
      .findAllComponents(NButton)
      .find((button) => button.text() === 'Preview output size')!
    preview.vm.$emit('click')
    wrapper.findAllComponents(NSelect)[1].vm.$emit('update:value', 3000)
    await nextTick()
    const estimate = { estimated_bytes: 123, duration_seconds: 3, method: 'test estimate' }
    finish(estimate)
    await flushPromises()
    expect(wrapper.text()).not.toContain('test estimate')
    vi.mocked(previewMediaConversion).mockResolvedValueOnce(estimate)
    preview.vm.$emit('click')
    await flushPromises()
    expect(wrapper.text()).toContain('test estimate')
    picker.vm.$emit('selected', new File(['b'], 'b.mp4'))
    await nextTick()
    expect(wrapper.text()).not.toContain('test estimate')
    wrapper.unmount()
  })

  it('marks consumed and expired attachments separately and restores actions after reparsing', async () => {
    const wrapper = mount(Outlook, {
      global: { ...global, components: { ...global.components, NDataTable } }
    })
    const keys = ['a', 'b']
    vi.mocked(parseOutlookMessage).mockResolvedValue({
      mail: { subject: 'Fixture', sender: '', to: '', cc: '', date: '', body_plain: '' },
      attachments: keys.map((key) => ({
        name: key,
        size: 12,
        mime: 'text/plain',
        download_capability: key
      }))
    })
    const upload = wrapper.getComponent(NUpload)
    async function parse() {
      const calls = vi.mocked(parseOutlookMessage).mock.calls.length
      upload.vm.$emit('update:fileList', [{ file: new File(['msg'], 'one.msg') }])
      await nextTick()
      expect(parseOutlookMessage).toHaveBeenCalledTimes(calls)
      wrapper
        .findAllComponents(NButton)
        .find((button) => button.text() === 'Read message')!
        .vm.$emit('click')
      await flushPromises()
      expect(parseOutlookMessage).toHaveBeenCalledTimes(calls + 1)
    }
    await parse()
    const buttons = wrapper
      .findAllComponents(NButton)
      .filter((button) => button.text() === 'Download')
    expect(buttons).toHaveLength(2)
    vi.mocked(downloadOutlookAttachmentBlob)
      .mockResolvedValueOnce(new Blob())
      .mockRejectedValueOnce({ response: { status: 404 } })
    buttons[0].vm.$emit('click')
    buttons[1].vm.$emit('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Downloaded.')
    expect(wrapper.text()).toContain('Expired or already used.')
    await parse()
    expect(
      wrapper.findAllComponents(NButton).filter((button) => button.text() === 'Download')
    ).toHaveLength(2)
    wrapper.unmount()
  })
})
