// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import type { ImportProgress } from '../api/compdocImports'

vi.mock('@/shared/composables/mediaQuery', () => ({ useMediaQuery: () => false }))

const mocks = vi.hoisted(() => ({
  source: vi.fn(),
  preview: vi.fn(),
  enqueue: vi.fn(),
  settings: vi.fn()
}))
vi.mock('@/features/integrations/api/doorsAutomation', () => ({
  enqueueDoorsModuleExport: mocks.enqueue
}))
vi.mock('@/features/compliance/composables/compdocController', () => ({
  useCompdocController: () => ({
    fetchCompdocs: vi.fn(),
    fetchCompDocFields: vi.fn().mockResolvedValue(undefined),
    fetchReferencePanels: vi.fn()
  })
}))
vi.mock('@/features/compliance/api/compdocImports', () => ({
  fetchDoorsImportSource: mocks.source,
  fetchDoorsImportSettings: mocks.settings,
  previewDoorsImport: mocks.preview,
  confirmDoorsImport: vi.fn()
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
import DoorsImportPopup from './DoorsImportPopup.vue'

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

describe('DOORS import field linking', () => {
  it('shows actual source coverage, sends exact names, and invalidates a changed preview', async () => {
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
    const previewResult = {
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
    const wrapper = mount(DoorsImportPopup, {
      props: { collectionPath: 'projects/ozgur/compliance-documents/' },
      global: {
        stubs: {
          NModal: Slot,
          NSpace: Slot,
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
            template:
              '<input :value="value" @input="$emit(\'update:value\', $event.target.value)" />'
          }
        }
      }
    })
    try {
      await wrapper.vm.setActive(true)
      await flushPromises()
      expect((wrapper.find('input').element as HTMLInputElement).value).toBe('/Project/Remembered')
      await wrapper.find('input').setValue('/Project/Module')
      await wrapper
        .findAll('button')
        .find((button) => button.text() === 'Load module fields')!
        .trigger('click')
      await flushPromises()
      expect(wrapper.text()).toContain('1 / 2')
      expect(wrapper.text()).toContain('Document title')
      expect(
        wrapper.findAll('select')[1].find('option[value="document_name"]').attributes('disabled')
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
        expect.any(Function)
      )
      expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('50')
      expect(wrapper.text()).toContain('1 / 2 documents')
      finishPreview(previewResult)
      await flushPromises()
      expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
      expect(wrapper.text()).toContain('Rows 1, 2')
      expect(wrapper.text()).toContain('REQ-42 #42, REQ-55 #55')
      expect(wrapper.text()).toContain('Document issue: 2, 3')
      expect(wrapper.text()).toContain('DOC-47 · Control plan')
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
      await wrapper.findAll('select')[1].setValue('notes')
      expect(wrapper.text()).not.toContain('Confirm import')
    } finally {
      wrapper.unmount()
    }
  })
})
