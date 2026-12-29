// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ImportProgress } from '@/features/compliance/api/compdocImports'

vi.mock('@/shared/composables/mediaQuery', () => ({ useMediaQuery: () => false }))

const mocks = vi.hoisted(() => ({
  source: vi.fn(),
  preview: vi.fn(),
  confirm: vi.fn(),
  fetchJob: vi.fn(),
  fetchCompdocs: vi.fn(),
  enqueue: vi.fn(),
  settings: vi.fn()
}))
vi.mock('@/features/jobs/api/jobs', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/jobs/api/jobs')>()),
  fetchJob: mocks.fetchJob
}))
vi.mock('@/features/integrations/api/doorsAutomation', () => ({
  enqueueDoorsModuleExport: mocks.enqueue
}))
vi.mock('@/features/compliance/composables/compdocController', () => ({
  useCompdocController: () => ({
    fetchCompdocs: mocks.fetchCompdocs,
    fetchCompDocFields: vi.fn().mockResolvedValue(undefined),
    fetchReferencePanels: vi.fn()
  })
}))
vi.mock('@/features/compliance/api/compdocImports', () => ({
  fetchDoorsImportSource: mocks.source,
  fetchDoorsImportSettings: mocks.settings,
  previewDoorsImport: mocks.preview,
  confirmDoorsImport: mocks.confirm
}))
vi.mock('naive-ui', async (importOriginal) => ({
  ...(await importOriginal<typeof import('naive-ui')>()),
  NSelect: defineComponent({
    name: 'NSelect',
    props: ['value', 'options', 'disabled'],
    emits: ['update:value'],
    render() {
      return h(
        'select',
        {
          value: this.value,
          disabled: this.disabled,
          onChange: (event: Event) =>
            this.$emit('update:value', (event.target as HTMLSelectElement).value)
        },
        this.options.map((option: { value: string; label: string; disabled: boolean }) =>
          h('option', { value: option.value, disabled: option.disabled }, option.label)
        )
      )
    }
  })
}))
import DoorsImportPopup from '@/features/compliance/components/DoorsImportPopup.vue'

const Slot = { template: '<div><slot /></div>' }
const Table = defineComponent({
  props: ['columns', 'data'],
  setup: (props) => () =>
    h(
      'table',
      props.data.map((row: Record<string, string>) =>
        h(
          'tr',
          props.columns.map((column: { key: string; render?: (value: unknown) => unknown }) =>
            h('td', column.render ? (column.render(row) as string) : row[column.key])
          )
        )
      )
    )
})

function mountPopup() {
  return mount(DoorsImportPopup, {
    props: { project: 'ozgur', collectionPath: 'projects/ozgur/compliance-documents/' },
    global: {
      stubs: {
        NModal: Slot,
        NSpace: Slot,
        NFlex: Slot,
        NAlert: Slot,
        NFormItem: Slot,
        NText: Slot,
        NDivider: Slot,
        NTag: Slot,
        NDataTable: Table,
        NButton: {
          props: ['disabled'],
          template: '<button :disabled="disabled"><slot /></button>'
        },
        NInput: {
          props: ['value'],
          emits: ['update:value'],
          template: '<input :value="value" @input="$emit(\'update:value\', $event.target.value)" />'
        }
      }
    }
  })
}

async function click(wrapper: ReturnType<typeof mountPopup>, label: string) {
  await wrapper
    .findAll('button')
    .find((button) => button.text() === label)!
    .trigger('click')
  await flushPromises()
}

describe('DOORS import field linking', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    Object.assign(window, { $notification: { success: vi.fn(), error: vi.fn() } })
    mocks.settings.mockResolvedValue({ module_path: '/Project/Remembered' })
    mocks.enqueue.mockResolvedValue({ id: 'job-1', status: 'succeeded', progress: 100 })
    mocks.source.mockResolvedValue({
      module_path: '/Project/Module',
      row_count: 2,
      columns: [' Başlık ', 'Other'],
      default_mapping: { ' Başlık ': 'document_name' },
      target_fields: [
        { key: 'document_name', label: 'Document Name', required: true },
        { key: 'notes', label: 'Notes', required: false }
      ],
      column_summaries: {
        ' Başlık ': { populated_count: 1, examples: ['Document title'] },
        Other: { populated_count: 0, examples: [] }
      }
    })
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('stops waiting for a queued export on unmount without cancelling the server job', async () => {
    vi.useFakeTimers()
    mocks.enqueue.mockResolvedValueOnce({ id: 'job-1', status: 'queued', progress: 0 })
    mocks.fetchJob.mockResolvedValue({ id: 'job-1', status: 'succeeded', progress: 100 })
    const wrapper = mountPopup()
    await wrapper.vm.setActive(true)
    await click(wrapper, 'Use last module · /Project/Remembered')
    await click(wrapper, 'Load module fields')
    expect(vi.getTimerCount()).toBeGreaterThan(0)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(3000)
    expect(mocks.fetchJob).not.toHaveBeenCalled()
    expect(mocks.source).not.toHaveBeenCalled()
    expect(window.$notification.error).not.toHaveBeenCalled()
  })

  it('ignores an export queued for the previous project', async () => {
    const wrapper = mountPopup()
    try {
      await wrapper.vm.setActive(true)
      const queued = Promise.withResolvers<unknown>()
      mocks.enqueue.mockReturnValueOnce(queued.promise)
      await click(wrapper, 'Use last module · /Project/Remembered')
      await click(wrapper, 'Load module fields')
      await wrapper.setProps({
        project: 'hys',
        collectionPath: 'projects/hys/compliance-documents/'
      })
      queued.resolve({ id: 'job-1', status: 'succeeded' })
      await flushPromises()
      expect(mocks.source).not.toHaveBeenCalled()
      expect((wrapper.get('input').element as HTMLInputElement).value).toBe('')
    } finally {
      wrapper.unmount()
    }
  })

  it('invalidates expired previews even when the refresh fails', async () => {
    const wrapper = mountPopup()
    try {
      await wrapper.vm.setActive(true)
      await click(wrapper, 'Use last module · /Project/Remembered')
      await click(wrapper, 'Load module fields')
      await click(wrapper, 'Apply suggested links')
      mocks.preview.mockResolvedValueOnce({ confirmation_token: 'expired', invalid_documents: [] })
      await click(wrapper, 'Validate import')
      mocks.confirm.mockRejectedValueOnce({
        code: 'COMPDOC_IMPORT_PREVIEW_EXPIRED',
        detail: 'Expired'
      })
      mocks.preview.mockRejectedValueOnce(new Error('Network error'))
      await click(wrapper, 'Confirm import')
      expect(mocks.preview).toHaveBeenCalledTimes(2)
      expect(mocks.confirm).toHaveBeenCalledOnce()
      expect(wrapper.text()).not.toContain('Confirm import')
      expect(window.$notification.error).toHaveBeenCalledOnce()
    } finally {
      wrapper.unmount()
    }
  })

  it('does not notify or reload the register for a late confirmation', async () => {
    const wrapper = mountPopup()
    await wrapper.vm.setActive(true)
    await click(wrapper, 'Use last module · /Project/Remembered')
    await click(wrapper, 'Load module fields')
    await click(wrapper, 'Apply suggested links')
    mocks.preview.mockResolvedValueOnce({ confirmation_token: 'reviewed', invalid_documents: [] })
    await click(wrapper, 'Validate import')
    const confirmed = Promise.withResolvers<unknown>()
    mocks.confirm.mockReturnValueOnce(confirmed.promise)
    await click(wrapper, 'Confirm import')
    wrapper.unmount()
    confirmed.resolve({ detail: 'Imported' })
    await flushPromises()
    expect(mocks.confirm).toHaveBeenCalledOnce()
    expect(window.$notification.success).not.toHaveBeenCalled()
    expect(mocks.fetchCompdocs).not.toHaveBeenCalled()
  })

  it('previews an exact mapping without applying the import', async () => {
    mocks.source.mockResolvedValueOnce({
      module_path: '/Project/Remembered',
      row_count: 1,
      columns: [' Document Name ', 'Company'],
      target_fields: [
        { key: 'document_name', label: 'Document Name', required: true },
        { key: 'company', label: 'Company', required: false }
      ],
      default_mapping: {}
    })
    mocks.preview.mockResolvedValueOnce({ confirmation_token: 'reviewed', invalid_documents: [] })
    const wrapper = mountPopup()
    try {
      await wrapper.vm.setActive(true)
      await click(wrapper, 'Use last module · /Project/Remembered')
      await click(wrapper, 'Load module fields')
      expect(mocks.preview).toHaveBeenCalledWith(
        'projects/ozgur/compliance-documents/',
        'job-1',
        { ' Document Name ': 'document_name', Company: 'company' },
        expect.any(Function),
        expect.any(AbortSignal)
      )
      expect(mocks.confirm).not.toHaveBeenCalled()
      expect(wrapper.text()).toContain('Confirm import')
    } finally {
      wrapper.unmount()
    }
  })

  it('shows actual source coverage, sends exact names, and invalidates a changed preview', async () => {
    const previewResult = {
      confirmation_token: 'reviewed',
      total_rows: 2,
      created_count: 1,
      updated_count: 0,
      unchanged_count: 0,
      rejected_count: 1,
      warnings: [{ row: 1, code: 'IMPORT_ATA_UNASSIGNED', fields: { ata: ['28-00'] } }],
      warning_count: 1,
      panel_changes: [
        { ata: '29-00', old_name: null, new_name: 'Hydraulics', action: 'create' },
        { ata: '27-00', old_name: 'Old name', new_name: 'Flight Controls', action: 'update' }
      ],
      invalid_documents: [
        {
          row: 1,
          source_rows: [1, 2],
          code: 'IMPORT_FIELD_CONFLICT',
          document_no: 'DOC-47',
          document_name: 'Control plan',
          company: 'Acme',
          fields: { document_issue: ['2', '3'], effective_date: ['2026-11-30', '2026-12-01'] },
          doors_objects: [
            { absolute_number: 42, identifier: 'REQ-42' },
            { absolute_number: 55, identifier: 'REQ-55' }
          ]
        }
      ]
    }
    let finishPreview!: (preview: typeof previewResult) => void
    mocks.preview.mockImplementationOnce(
      (
        _path: string,
        _job: string,
        _mapping: Record<string, string>,
        report: (progress: ImportProgress) => void
      ) => {
        report({ phase: 'validating', percentage: 50, processed: 1, total: 2 })
        return new Promise((resolve) => (finishPreview = resolve))
      }
    )
    const wrapper = mountPopup()
    try {
      await wrapper.vm.setActive(true)
      await flushPromises()
      expect((wrapper.find('input').element as HTMLInputElement).value).toBe('')
      expect(wrapper.text()).toContain('Use last module · /Project/Remembered')
      await wrapper.find('input').setValue('/Project/Module')
      await wrapper
        .findAll('button')
        .find((button) => button.text() === 'Load module fields')!
        .trigger('click')
      await flushPromises()
      expect(mocks.preview).not.toHaveBeenCalled()
      const rows = wrapper.findAll('tr')
      expect(rows.map((row) => row.get('td').text())).toEqual(['Document Name *', 'Notes'])
      expect(rows[0].text()).not.toContain('Document title')
      await rows[0].get('select').setValue('Other')
      expect(rows[0].text()).toContain('0 / 2')
      await rows[0].get('select').setValue(' Başlık ')
      expect(rows[0].text()).toContain('1 / 2')
      expect(rows[0].text()).toContain('Document title')
      await rows[0].get('select').setValue('')
      expect(rows[0].text()).not.toContain('Document title')
      expect(rows[0].text()).not.toContain('1 / 2')
      expect(
        wrapper
          .findAll('button')
          .find((item) => item.text() === 'Validate import')!
          .attributes('disabled')
      ).toBeDefined()
      await click(wrapper, 'Apply suggested links')
      expect(wrapper.text()).toContain('1 / 2')
      expect(wrapper.text()).toContain('Document title')
      expect(
        wrapper.findAll('select')[1].find('option[value=" Başlık "]').attributes('disabled')
      ).toBeDefined()
      await wrapper
        .findAll('button')
        .find((button) => button.text() === 'Validate import')!
        .trigger('click')
      await flushPromises()
      expect(mocks.preview).toHaveBeenCalledWith(
        'projects/ozgur/compliance-documents/',
        'job-1',
        { ' Başlık ': 'document_name' },
        expect.any(Function),
        expect.any(AbortSignal)
      )
      expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('50')
      expect(wrapper.text()).toContain('1 / 2 documents')
      finishPreview(previewResult)
      await flushPromises()
      expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
      expect(wrapper.text()).toContain('Rows 1, 2')
      expect(wrapper.text()).toContain('REQ-42 #42, REQ-55 #55')
      expect(wrapper.text()).toContain('Document issue: 2, 3')
      expect(wrapper.text()).toContain('DOC-47 · Control plan · Acme')
      expect(wrapper.text()).toContain('Effective date: 30.11.2026, 01.12.2026')
      expect(wrapper.get('summary').text()).toContain('Import warnings (1)')
      expect(wrapper.text()).not.toContain('Hydraulics')
      await wrapper.find('.n-collapse-item__header-main').trigger('click')
      await flushPromises()
      expect(wrapper.text()).toContain('Hydraulics')
      expect(wrapper.text()).toContain('29-00')
      expect(wrapper.text()).toContain('Old name')
      expect(wrapper.text()).toContain('Flight Controls')
      expect(wrapper.text()).toContain('Confirm import')
      await click(wrapper, 'Back to mapping')
      await wrapper.findAll('select')[1].setValue('Other')
      expect(wrapper.text()).not.toContain('Confirm import')
      await click(wrapper, 'Validate import')
      expect(mocks.preview).toHaveBeenLastCalledWith(
        'projects/ozgur/compliance-documents/',
        'job-1',
        { ' Başlık ': 'document_name', Other: 'notes' },
        expect.any(Function),
        expect.any(AbortSignal)
      )
    } finally {
      wrapper.unmount()
    }
  })
})
