// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import ImportAuditDetail from '@/features/compliance/components/ImportAuditDetail.vue'
const api = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: api }))
vi.mock('@/shared/composables/mediaQuery', () => ({ useMediaQuery: () => false }))
const Slot = { template: '<div><slot /></div>' }
it('retains the newest audit and labels the stored error count after a late response', async () => {
  let finish!: (result: unknown) => void
  api.get.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve
      })
  )
  const data = {
    source_filename: 'B.xlsx',
    status: 'partial',
    error_summary: Array.from({ length: 100 }, () => ({ code: 'ROW' })),
    mapped_columns: [],
    missing_columns: [],
    unmapped_columns: [],
    rejected_count: 138,
    warning_count: 6,
    warning_summary: [
      {
        row: 1,
        source_rows: [1, 3],
        document_no: 'DOC-1',
        company: 'Acme',
        code: 'IMPORT_SHARED_COVER_IMPACT',
        fields: {
          cover_page_no: 'CP-12',
          document_name: 'Review plan',
          version: 5,
          version_after_cover_change: 6
        }
      }
    ],
    duration_ms: 0
  }
  api.get.mockResolvedValueOnce({ data })
  const detail = mount(ImportAuditDetail, {
    props: { project: 'ozgur' },
    global: {
      stubs: {
        NModal: Slot,
        NSpin: Slot,
        NDescriptions: Slot,
        NDescriptionsItem: Slot,
        NDivider: Slot,
        NDataTable: Slot,
        NAlert: Slot,
        NText: Slot
      }
    }
  })
  const old = detail.vm.open('A')
  await detail.vm.open('B')
  finish({ data: { ...data, source_filename: 'A.xlsx' } })
  await old
  await flushPromises()
  expect(detail.text()).toContain('B.xlsx')
  expect(detail.text()).not.toContain('A.xlsx')
  expect(detail.text()).toContain('100 of 138')
  expect(detail.get('summary').text()).toContain('Import warnings (6)')
  expect(detail.get('summary').text()).toContain('Shared cover changes affect linked documents')
  expect(detail.get('details').text()).toContain('1 of 6')
  detail.get('details').element.open = true
  await detail.get('details').trigger('toggle')
  expect(detail.text()).toContain('Rows 1, 3')
  expect(detail.text()).toContain('DOC-1 · Acme')
  expect(detail.text()).toContain('Cover page number: CP-12')
  expect(detail.text()).toContain('Document name: Review plan')
  expect(detail.text()).toContain('Version after cover change: 6')
  detail.unmount()
})
