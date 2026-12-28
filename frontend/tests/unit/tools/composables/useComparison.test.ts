// @vitest-environment jsdom
import { defineComponent, nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Job } from '@/features/jobs/api/jobs'

const mocks = vi.hoisted(() => ({
  enqueue: vi.fn(),
  inspect: vi.fn(),
  presets: vi.fn(),
  fetch: vi.fn(),
  download: vi.fn()
}))
vi.mock('@/features/tools/api/unifiedComparison', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  enqueueComparison: mocks.enqueue,
  fetchInspection: mocks.inspect,
  fetchComparisonPresets: mocks.presets
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ replace: vi.fn() })
}))
vi.mock('@/features/jobs/api/jobs', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  fetchJob: mocks.fetch,
  downloadJob: mocks.download
}))
import { useComparison, comparisonInputSide } from '@/features/tools/composables/useComparison'

function setup() {
  let state!: ReturnType<typeof useComparison>
  const wrapper = mount(
    defineComponent({
      setup() {
        state = useComparison()
        return () => null
      }
    })
  )
  return { state, wrapper }
}

const presets = {
  presets: [
    {
      id: 'balanced',
      label: 'Balanced',
      description: 'Everyday',
      equal_ratio: 0.92,
      weak_equal_ratio: 0.7
    }
  ],
  default: 'balanced'
}
function result(id: string, kind = 'comparison.compare', status = 'queued') {
  return {
    id,
    kind,
    status,
    download_url: status === 'succeeded' ? '/api/jobs/' + id + '/download/' : null
  } as Job
}

describe('comparison flow', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.presets.mockResolvedValue(presets)
  })
  it('offers replacement only for an explicitly identified source', () => {
    expect(
      comparisonInputSide('COMPARE_TEXT_UNAVAILABLE', 'Check the old PDF. Text is missing.')
    ).toBe('first')
    expect(
      comparisonInputSide(
        'COMPARE_WORD_INVALID',
        'The structure of the new Word document is incomplete or unreadable.'
      )
    ).toBe('second')
    expect(comparisonInputSide('COMPARE_PDF_INVALID', 'Cannot read the PDF.')).toBeUndefined()
    expect(comparisonInputSide('JOB_TIMEOUT', 'Check the old PDF.')).toBeUndefined()
  })
  it('drops an inspection that finishes after the matching settings change', async () => {
    const { state, wrapper } = setup()
    let resolve!: (value: unknown) => void
    mocks.inspect.mockReturnValueOnce(
      new Promise((done) => {
        resolve = done
      })
    )
    state.setJob(result('inspection', 'comparison.inspect', 'succeeded'), false)
    await nextTick()
    state.options.value.equal_ratio = 0.8
    resolve({ selection: {}, matching: { requires_input: false } })
    await flushPromises()
    expect(state.inspection.value).toBeNull()
    expect(state.options.value.equal_ratio).toBe(0.8)
    expect(mocks.enqueue).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('blocks mixed families and clears selections on file replacement', async () => {
    const { state, wrapper } = setup()
    await flushPromises()
    state.setFile('first', new File(['a'], 'a.docx'))
    state.setFile('second', new File(['b'], 'b.pdf'))
    expect(state.canCompare.value).toBe(false)
    expect(state.fileError.value).toContain('same type')
    state.setFile('second', new File(['b'], 'b.docx'))
    expect(state.canCompare.value).toBe(true)
    wrapper.unmount()
  })
  it('automatically downloads a newly completed comparison exactly once', async () => {
    const { state, wrapper } = setup()
    await flushPromises()
    state.setFile('first', new File(['a'], 'a.docx'))
    state.setFile('second', new File(['b'], 'b.docx'))
    mocks.enqueue.mockResolvedValue(result('new-job'))
    await state.compare()
    mocks.fetch.mockResolvedValue(result('new-job', 'comparison.compare', 'succeeded'))
    await state.refresh()
    await state.refresh()
    await flushPromises()
    expect(mocks.download).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
  it('does not automatically download a restored result', async () => {
    const { state, wrapper } = setup()
    state.setJob(result('restored', 'comparison.compare', 'succeeded'), false)
    await flushPromises()
    expect(mocks.download).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it.each(['ambiguous', 'excluded', 'uncertain header', 'multiple sheets', 'position', 'clear'])(
    'inspects before submitting the report for %s tables',
    async (scenario) => {
      const { state, wrapper } = setup()
      await flushPromises()
      state.setFile('first', new File(['a'], 'a.xlsx'))
      state.setFile('second', new File(['b'], 'b.xlsx'))
      expect(mocks.enqueue).not.toHaveBeenCalled()
      const table = {
        sheets: scenario === 'multiple sheets' ? [{}, {}] : [{}],
        excluded_rows: scenario === 'excluded' ? 2 : 0,
        header_confirmation_required: scenario === 'uncertain header'
      }
      mocks.inspect.mockResolvedValue({
        first: table,
        second: table,
        selection: {},
        options: { ...state.options.value },
        matching: {
          method: scenario === 'position' ? 'position' : 'content',
          requires_input: false,
          ambiguous_count: scenario === 'ambiguous' ? 1 : 0
        }
      })
      mocks.enqueue
        .mockResolvedValueOnce(result('snapshot', 'comparison.inspect', 'succeeded'))
        .mockResolvedValue(result('report', 'comparison.compare', 'succeeded'))
      await state.compare()
      await flushPromises()
      expect(mocks.enqueue).toHaveBeenCalledTimes(scenario === 'clear' ? 2 : 1)
      expect(mocks.download).toHaveBeenCalledTimes(scenario === 'clear' ? 1 : 0)
      if (scenario === 'clear')
        expect(mocks.enqueue.mock.calls[1][1]).toEqual({ inspectionId: 'snapshot' })
      wrapper.unmount()
    }
  )
  it('ignores inspection details arriving after a file replacement', async () => {
    const { state, wrapper } = setup()
    let resolve!: (value: unknown) => void
    mocks.inspect.mockReturnValue(
      new Promise((value) => {
        resolve = value
      })
    )
    state.setJob(result('inspection', 'comparison.inspect', 'succeeded'), false)
    await nextTick()
    state.setFile('first', new File(['a'], 'changed.xlsx'))
    resolve({ selection: {}, matching: { requires_input: false } })
    await flushPromises()
    expect(state.inspection.value).toBeNull()
    wrapper.unmount()
  })
  it.each(['failed', 'cancelled'])(
    'creates a fresh attempt after a %s comparison',
    async (status) => {
      const { state, wrapper } = setup()
      await flushPromises()
      state.setFile('first', new File(['a'], 'a.docx'))
      state.setFile('second', new File(['b'], 'b.docx'))
      mocks.enqueue.mockResolvedValueOnce(result('first')).mockResolvedValueOnce(result('second'))
      await state.compare()
      state.setJob(result('first', 'comparison.compare', status), false)
      await state.compare()
      expect(mocks.enqueue).toHaveBeenCalledTimes(2)
      expect(mocks.enqueue.mock.calls[1][3]).not.toBe(mocks.enqueue.mock.calls[0][3])
      expect(state.job.value?.id).toBe('second')
      wrapper.unmount()
    }
  )

  it('retains the attempt key when an enqueue response is lost', async () => {
    const { state, wrapper } = setup()
    await flushPromises()
    state.setFile('first', new File(['a'], 'a.docx'))
    state.setFile('second', new File(['b'], 'b.docx'))
    mocks.enqueue
      .mockRejectedValueOnce(new Error('response lost'))
      .mockResolvedValueOnce(result('accepted'))
    await state.compare()
    await state.compare()
    expect(mocks.enqueue).toHaveBeenCalledTimes(2)
    expect(mocks.enqueue.mock.calls[1][3]).toBe(mocks.enqueue.mock.calls[0][3])
    expect(state.job.value?.id).toBe('accepted')
    wrapper.unmount()
  })

  it('does not reuse an uncertain attempt for different input', async () => {
    const { state, wrapper } = setup()
    await flushPromises()
    state.setFile('first', new File(['a'], 'a.docx'))
    state.setFile('second', new File(['b'], 'b.docx'))
    mocks.enqueue
      .mockRejectedValueOnce(new Error('response lost'))
      .mockResolvedValueOnce(result('new-input'))
    await state.compare()
    state.setFile('second', new File(['c'], 'c.docx'))
    await state.compare()
    expect(mocks.enqueue.mock.calls[1][3]).not.toBe(mocks.enqueue.mock.calls[0][3])
    wrapper.unmount()
  })
})
