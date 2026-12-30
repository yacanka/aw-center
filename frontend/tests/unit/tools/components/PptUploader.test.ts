// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { NMessageProvider, NUpload } from 'naive-ui'
import { it, vi, expect } from 'vitest'
import PptUploader from '@/features/tools/components/presentations/PptUploader.vue'

const uploadPresentation = vi.hoisted(() => vi.fn())
vi.mock('@/features/tools/composables/presentationController', () => ({
  usePresentationController: () => ({ loading: { value: false }, uploadPresentation })
}))

it('only reuses a pending key for the same file and title, even when metadata matches', async () => {
  const bar = window.$loadingBar
  window.$loadingBar = { start: vi.fn(), error: vi.fn(), finish: vi.fn() } as unknown as typeof bar
  uploadPresentation.mockRejectedValue(new Error('timeout'))
  const wrapper = mount(NMessageProvider, {
    slots: { default: PptUploader },
    global: { stubs: { NSpace: true, NFormItem: true, NText: true }, renderStubDefaultSlot: true }
  })
  try {
    const uploader = wrapper.findComponent(NUpload)
    expect(uploader.props('defaultUpload')).toBe(true)
    const submit = uploader.props('customRequest')!
    const makeFile = (data: string) => new File([data], 'report.pptx', { lastModified: 100 })
    const file = makeFile('abc')
    for (const item of [file, file, makeFile('def')]) {
      await submit({
        file: { file: item, name: item.name },
        onError: vi.fn(),
        onFinish: vi.fn()
      } as unknown as Parameters<typeof submit>[0])
    }
    const [a, retry, replacement] = uploadPresentation.mock.calls
    expect(a[0].get('title')).toBe('report')
    expect(a[1]).toBeTruthy()
    expect(retry[1]).toBe(a[1])
    expect(replacement[1]).not.toBe(a[1])
  } finally {
    wrapper.unmount()
    window.$loadingBar = bar
  }
})
