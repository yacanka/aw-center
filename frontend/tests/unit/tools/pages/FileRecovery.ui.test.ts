// @vitest-environment jsdom
import { beforeEach, afterEach, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import {
  NUpload,
  NUploadDragger,
  NGridItem,
  NGi,
  NInputNumber,
  NP,
  NSelect,
  NH2,
  NCollapse,
  NCollapseItem,
  NFormItem
} from 'naive-ui'
import { naiveUi } from '@/app/plugins/naiveUi'
import PdfSplit from '@/features/tools/pages/PdfSplit.vue'
import Outlook from '@/features/tools/pages/Outlook.vue'
import MediaConverter from '@/features/tools/pages/MediaConverter.vue'
import MediaUploadDropzone from '@/shared/components/MediaUploadDropzone.vue'
import { splitPdfArchive } from '@/features/tools/api/pdfTools'
import { downloadOutlookAttachmentBlob } from '@/features/tools/api/outlookAttachmentFiles'
import { parseOutlookMessage } from '@/features/tools/api/outlookMessages'
import { createMediaJob, fetchJobs } from '@/features/jobs/api/jobs'
import { previewMediaConversion } from '@/features/tools/api/mediaTools'

vi.mock('@/features/tools/api/pdfTools', () => ({ splitPdfArchive: vi.fn() }))
vi.mock('@/features/tools/api/outlookMessages', () => ({ parseOutlookMessage: vi.fn() }))
vi.mock('@/features/tools/api/outlookAttachmentFiles', () => ({
  downloadOutlookAttachmentBlob: vi.fn()
}))
vi.mock('@/features/tools/api/mediaTools', () => ({ previewMediaConversion: vi.fn() }))
vi.mock('@/features/jobs/api/jobs', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  createMediaJob: vi.fn(),
  fetchJobs: vi.fn()
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ replace: vi.fn(), currentRoute: { value: { query: {} } } })
}))

const global = {
  plugins: [naiveUi],
  components: {
    NUpload,
    NUploadDragger,
    NGridItem,
    NGi,
    NInputNumber,
    NP,
    NSelect,
    NH2,
    NCollapse,
    NCollapseItem,
    NFormItem
  },
  stubs: { PageJobStatus: true, MediaUploadDropzone: true }
}

beforeEach(() => {
  vi.stubGlobal('$loadingBar', { start: vi.fn(), finish: vi.fn(), error: vi.fn() })
  vi.stubGlobal('$message', { warning: vi.fn(), success: vi.fn() })
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn()
  }))
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetAllMocks()
})

it('distinguishes 1,000 parts from pages per part and retains the file for parameter fixes', async () => {
  const wrapper = mount(PdfSplit, { global })
  const file = new File(['PDF'], 'test.pdf')
  wrapper
    .getComponent(NUpload)
    .vm.$emit('change', { fileList: [{ id: '1', name: file.name, status: 'pending', file }] })
  const value = async (n: number) => {
    wrapper.getComponent(NInputNumber).vm.$emit('update:value', n)
    await flushPromises()
  }
  const split = () =>
    wrapper.findAll('button').find((item) => item.text() === 'Split and download')!
  await value(1001)
  expect(split().attributes('disabled')).toBeDefined()
  expect(wrapper.text()).toContain('1,000 parts')
  await value(1000)
  expect(split().attributes('disabled')).toBeUndefined()
  vi.mocked(splitPdfArchive).mockRejectedValueOnce({
    response: { data: { code: 'PDF_SPLIT_PARAMETERS_INVALID', detail: 'Invalid' } }
  })
  await split().trigger('click')
  await flushPromises()
  expect(splitPdfArchive).toHaveBeenCalledWith(file, { parts: 1000, pages_per_parts: null })
  wrapper.getComponent(NSelect).vm.$emit('update:value', 'pages_per_parts')
  await flushPromises()
  await value(1001)
  expect(split().attributes('disabled')).toBeUndefined()
  vi.mocked(splitPdfArchive).mockRejectedValueOnce({
    response: { data: { code: 'PDF_ENCRYPTED', detail: 'Encrypted' } }
  })
  await split().trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('Choose a different PDF')
  expect(splitPdfArchive).toHaveBeenLastCalledWith(file, { parts: null, pages_per_parts: 1001 })
  wrapper.unmount()
})

it.each([404, 409, undefined])('never repeats a one-use attachment after %s', async (status) => {
  const wrapper = mount(Outlook, { global })
  const file = new File(['MSG'], 'test.msg')
  const parsed = {
    mail: { subject: 'sample', sender: '', to: '', cc: '', date: '', body_plain: '' },
    attachments: [
      { name: 'attachment', size: 10, mime: 'text/plain', download_capability: 'a'.repeat(48) }
    ]
  }
  vi.mocked(parseOutlookMessage).mockResolvedValue(parsed)
  vi.mocked(fetchJobs).mockResolvedValue({
    count: 1,
    next: null,
    previous: null,
    results: [{ id: 'existing', kind: 'outlook.extract_word_attachment' }]
  } as Awaited<ReturnType<typeof fetchJobs>>)
  vi.mocked(downloadOutlookAttachmentBlob).mockRejectedValueOnce(
    status ? { response: { status } } : new Error('lost')
  )
  wrapper
    .getComponent(NUpload)
    .vm.$emit('update:fileList', [{ id: '1', name: file.name, status: 'pending', file }])
  await flushPromises()
  const button = (text: string) => wrapper.findAll('button').find((item) => item.text() === text)
  await button('Read message')!.trigger('click')
  await flushPromises()
  await button('Download')!.trigger('click')
  await flushPromises()
  expect(button('Download')).toBeUndefined()
  expect(button('Open latest Word extraction')).toBeDefined()
  expect(parseOutlookMessage).toHaveBeenCalledOnce()
  await button('Read message again')!.trigger('click')
  await flushPromises()
  expect(parseOutlookMessage).toHaveBeenCalledTimes(2)
  expect(downloadOutlookAttachmentBlob).toHaveBeenCalledOnce()
  wrapper.unmount()
})

it.each([
  ['mp4', 'Lower quality'],
  ['png', 'Change output format']
])(
  'does not requeue identical %s settings after an oversized output',
  async (extension, action) => {
    const wrapper = mount(MediaConverter, { global })
    wrapper
      .getComponent(MediaUploadDropzone)
      .vm.$emit('selected', new File(['data'], 'input.' + extension))
    await flushPromises()
    const button = (label: string) =>
      wrapper.findAll('button').find((item) => item.text() === label)!
    vi.mocked(createMediaJob).mockResolvedValueOnce({
      id: 'one',
      status: 'failed',
      error_code: 'JOB_OUTPUT_TOO_LARGE'
    } as Awaited<ReturnType<typeof createMediaJob>>)
    await button('Convert and download').trigger('click')
    await flushPromises()
    expect(button('Convert and download').attributes('disabled')).toBeDefined()
    await button(action).trigger('click')
    expect(createMediaJob).toHaveBeenCalledOnce()
    expect(previewMediaConversion).not.toHaveBeenCalled()
    expect(wrapper.get('details').element.hasAttribute('open')).toBe(extension === 'mp4')
    wrapper.unmount()
  }
)
