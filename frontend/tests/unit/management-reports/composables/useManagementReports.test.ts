// @vitest-environment jsdom
import { defineComponent, h } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, expect, test, vi } from 'vitest'
import { useManagementReports } from '@/features/management-reports/composables/useManagementReports'
import * as api from '@/features/management-reports/api/managementReports'

vi.mock('@/features/management-reports/api/managementReports', () => ({
  fetchReportOptions: vi.fn(),
  fetchReportOverview: vi.fn(),
  fetchReportHistory: vi.fn(),
  fetchSavedReport: vi.fn(),
  captureReport: vi.fn(),
  downloadReportPdf: vi.fn()
}))

beforeEach(() => vi.resetAllMocks())

function setup() {
  let controller!: ReturnType<typeof useManagementReports>
  const wrapper = mount(
    defineComponent({
      setup() {
        controller = useManagementReports()
        return () => h('div')
      }
    })
  )
  return { wrapper, controller }
}

test.each([
  new Error('connection lost'),
  { response: { status: 409, data: { code: 'REPORT_CAPTURE_CONFLICT', detail: 'Conflict' } } }
])('checks history and keeps a single key after an unconfirmed save (%#)', async (failure) => {
  vi.mocked(api.fetchReportOptions).mockResolvedValue([{ slug: 'a', display_name: 'A' }])
  vi.mocked(api.fetchReportHistory).mockResolvedValue({
    count: 0,
    next: null,
    previous: null,
    results: []
  })
  vi.mocked(api.captureReport).mockRejectedValue(failure)
  const { wrapper, controller } = setup()
  await flushPromises()
  controller.title.value = 'Report'
  controller.note.value = 'Keep this note'
  await controller.save()
  expect(controller.checkHistory.value).toBe(true)
  expect(controller.note.value).toBe('Keep this note')
  expect(api.fetchReportHistory).toHaveBeenCalledTimes(2)
  expect(api.captureReport).toHaveBeenCalledTimes(1)
  await controller.save()
  const calls = vi.mocked(api.captureReport).mock.calls
  expect(calls[0][4]).toBeTruthy()
  expect(calls[1][4]).toEqual(calls[0][4])
  await controller.changeScope(null)
  expect(controller.checkHistory.value).toBe(false)
  expect(controller.report.value).toBeNull()
  wrapper.unmount()
})

test('an options response after unmount cannot restore report scope or start more requests', async () => {
  let resolve!: (value: { slug: string; display_name: string }[]) => void
  vi.mocked(api.fetchReportOptions).mockReturnValue(
    new Promise((done) => {
      resolve = done
    })
  )
  const { wrapper, controller } = setup()
  wrapper.unmount()
  resolve([{ slug: 'ozgur', display_name: 'Özgür' }])
  await flushPromises()
  expect(controller.options.value).toEqual([])
  expect(controller.initialized.value).toBe(false)
  expect(api.fetchReportOverview).not.toHaveBeenCalled()
})

test('a late overview and history cannot replace the newly selected project', async () => {
  let resolveOverview!: (value: any) => void
  let resolveHistory!: (value: any) => void
  vi.mocked(api.fetchReportOptions).mockResolvedValue([
    { slug: 'ozgur', display_name: 'Özgür' },
    { slug: 'piku', display_name: 'Piku' }
  ])
  vi.mocked(api.fetchReportOverview)
    .mockReturnValueOnce(
      new Promise((done) => {
        resolveOverview = done
      })
    )
    .mockResolvedValueOnce({ report: { id: null, title: 'Current Piku' } } as any)
  vi.mocked(api.fetchReportHistory)
    .mockReturnValueOnce(
      new Promise((done) => {
        resolveHistory = done
      })
    )
    .mockResolvedValueOnce({ count: 0, next: null, previous: null, results: [] })
  const { wrapper, controller } = setup()
  await flushPromises()
  expect(controller.selected.value).toBeNull()
  expect(api.fetchReportOverview).not.toHaveBeenCalled()
  expect(api.fetchReportHistory).not.toHaveBeenCalled()
  const pending = controller.changeScope('ozgur')
  controller.note.value = 'Private note for Özgür'
  controller.title.value = 'Özgür weekly report'
  await controller.changeScope('piku')
  expect(controller.note.value).toBe('')
  expect(controller.title.value).toMatch(/^Piku /)
  resolveOverview({ report: { title: 'Stale portfolio' } })
  resolveHistory({ count: 1, results: [{ id: 'stale' }] })
  await pending
  await flushPromises()
  expect(controller.report.value?.title).toBe('Current Piku')
  expect(controller.history.value.results).toEqual([])
  expect(controller.selected.value).toEqual('piku')
  wrapper.unmount()
})

test('compatible history search follows pages independently of the displayed history', async () => {
  const row = (id: string, captured_at: string) => ({
    id,
    title: id,
    captured_at,
    schema_version: 1,
    project_slugs: ['ozgur']
  })
  const current = row('current', '2026-11-24T12:00:00Z')
  vi.mocked(api.fetchReportOptions).mockResolvedValue([{ slug: 'ozgur', display_name: 'Özgür' }])
  vi.mocked(api.fetchReportOverview).mockResolvedValue({ report: { ...current, id: null } } as any)
  vi.mocked(api.fetchSavedReport).mockResolvedValue({ report: current } as any)
  vi.mocked(api.fetchReportHistory).mockImplementation(
    async (_scope, page, _signal, params) =>
      ({
        count: 2,
        previous: null,
        next: params?.search && page === 1 ? '/next' : null,
        results: params?.search ? [row('match-' + page, '2026-10-01T12:00:00Z')] : []
      }) as any
  )
  const { wrapper, controller } = setup()
  await flushPromises()
  await controller.openSaved(current.id)
  await controller.findBaselines('October')
  expect(controller.moreBaselines.value).toBe(true)
  await controller.nextBaselines()
  expect(controller.baselines.value.map((item) => item.id)).toEqual(['match-1', 'match-2'])
  expect(controller.moreBaselines.value).toBe(false)
  expect(controller.history.value.results).toEqual([])
  wrapper.unmount()
})
