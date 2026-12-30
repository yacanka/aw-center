// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { DoorsExportPreview } from '@/features/compliance/api/compdocDoorsExport'

const mocks = vi.hoisted(() => ({
  queuePreview: vi.fn(),
  queueApply: vi.fn(),
  checkSubmission: vi.fn(),
  readPreview: vi.fn(),
  readResult: vi.fn(),
  fetchJob: vi.fn()
}))

vi.mock('@/features/compliance/api/compdocDoorsExport', async (original) => ({
  ...(await original<typeof import('@/features/compliance/api/compdocDoorsExport')>()),
  queueDoorsExportPreview: mocks.queuePreview,
  queueDoorsExportApply: mocks.queueApply,
  checkDoorsExportSubmission: mocks.checkSubmission,
  readDoorsExportPreview: mocks.readPreview,
  readDoorsExportResult: mocks.readResult
}))
vi.mock('@/features/jobs/api/jobs', async (original) => ({
  ...(await original<typeof import('@/features/jobs/api/jobs')>()),
  fetchJob: mocks.fetchJob
}))

const slot = { template: '<div><slot /></div>' }
const select = defineComponent({
  props: ['value', 'options'],
  emits: ['update:value'],
  setup:
    (props, { emit }) =>
    () =>
      h(
        'select',
        {
          onChange: (event: Event) =>
            emit('update:value', Number((event.target as HTMLSelectElement).value)),
          value: props.value ?? ''
        },
        [
          h('option', { value: '' }, '—'),
          ...props.options.map(({ value, label }: { value: number; label: string }) =>
            h('option', { value }, label)
          )
        ]
      )
})
vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  NSelect: select
}))
const { default: DoorsExportPopup } =
  await import('@/features/compliance/components/DoorsExportPopup.vue')
const table = defineComponent({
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

async function openPopup() {
  const wrapper = mount(DoorsExportPopup, {
    props: { project: 'demo', available: true },
    global: {
      plugins: [createPinia()],
      stubs: {
        NModal: { props: ['show'], template: '<div v-if="show"><slot /></div>' },
        NSpace: slot,
        NAlert: { props: ['title'], template: '<div>{{ title }}<slot /></div>' },
        NFormItem: slot,
        NText: slot,
        NTag: slot,
        NDataTable: table,
        NSelect: select,
        NProgress: true,
        NButton: {
          props: ['disabled'],
          template: '<button :disabled="disabled"><slot /></button>'
        },
        NInput: {
          props: ['value', 'disabled'],
          emits: ['update:value'],
          template:
            '<input :value="value" :disabled="disabled" @input="$emit(\'update:value\', $event.target.value)" />'
        },
        NCheckbox: {
          props: ['checked', 'disabled'],
          emits: ['update:checked'],
          template:
            '<label><input type="checkbox" :checked="checked" :disabled="disabled" @change="$emit(\'update:checked\', $event.target.checked)" /><slot /></label>'
        }
      }
    }
  })
  wrapper.vm.setActive(true)
  await wrapper.vm.$nextTick()
  await wrapper.get('input').setValue('/Demo/Compliance')
  return wrapper
}

function findButton(wrapper: Awaited<ReturnType<typeof openPopup>>, label: string) {
  return wrapper.findAll('button').find((button) => button.text() === label)!
}

async function click(wrapper: Awaited<ReturnType<typeof openPopup>>, label: string) {
  await findButton(wrapper, label).trigger('click')
  await flushPromises()
}

const counts = { create: 1, update: 2, remove: 1, unchanged: 3, protected: 1, conflict: 0 }
const preview: DoorsExportPreview = {
  type: 'compliance_doors_export_preview',
  module_path: '/Demo/Compliance',
  create_module: false,
  attributes_to_create: [{ name: 'Company', type: 'string' }],
  counts,
  rows: [
    {
      action: 'update',
      document: 'DOC-001 · Acme',
      object_number: 21,
      changes: [
        { field: 'Target Date', before: '2026-04-01', after: '2026-05-01' },
        { field: 'Company', before: '', after: 'Acme' }
      ]
    }
  ],
  can_apply: true
}

describe('Compliance Docs DOORS export', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    mocks.queuePreview.mockResolvedValue({ id: 'preview-1', status: 'succeeded' })
    mocks.queueApply.mockResolvedValue({ id: 'apply-1', status: 'succeeded' })
    mocks.readPreview.mockResolvedValue(preview)
    mocks.readResult.mockResolvedValue({
      type: 'compliance_doors_export_result',
      module_path: preview.module_path,
      counts
    })
  })

  it('stops polling and unlocks the preview after the worker reports a DXL failure', async () => {
    const wrapper = await openPopup()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      const running = { id: 'preview-1', status: 'running', progress: 45 }
      const message = 'DOORS rejected the DXL syntax. The operation did not start.'
      mocks.queuePreview.mockResolvedValueOnce(running)
      mocks.fetchJob.mockResolvedValueOnce(running).mockResolvedValueOnce({
        ...running,
        status: 'failed',
        error_code: 'DOORS_DXL_FAILED',
        message
      })
      await click(wrapper, 'Preview export')
      await vi.advanceTimersByTimeAsync(2000)
      expect(findButton(wrapper, 'Close').attributes('disabled')).toBeDefined()
      await vi.advanceTimersByTimeAsync(2000)
      expect(wrapper.text()).toContain(message)
      expect(findButton(wrapper, 'Close').attributes('disabled')).toBeUndefined()
      expect(findButton(wrapper, 'Preview export').attributes('disabled')).toBeUndefined()
      await vi.advanceTimersByTimeAsync(6000)
      expect(mocks.fetchJob).toHaveBeenCalledTimes(2)
      expect(mocks.readPreview).not.toHaveBeenCalled()
      expect(mocks.queueApply).not.toHaveBeenCalled()
    } finally {
      wrapper.unmount()
      vi.useRealTimers()
    }
  })

  it('reviews field changes and requires removal acknowledgement before applying', async () => {
    const wrapper = await openPopup()
    try {
      await click(wrapper, 'Preview export')
      expect(mocks.queuePreview).toHaveBeenCalledWith(
        'demo',
        '/Demo/Compliance',
        expect.any(String),
        []
      )
      expect(wrapper.text()).toContain('Unchanged · 3')
      expect(wrapper.text()).toContain('Protected · 1')
      expect(wrapper.text()).toContain('Company (string)')
      expect(wrapper.text()).toContain('DOC-001 · Acme')
      expect(wrapper.text()).toContain('Export value Acme')
      expect(wrapper.text()).toContain('DOORS value 01.04.2026 → Export value 01.05.2026')
      expect(findButton(wrapper, 'Apply to DOORS').attributes('disabled')).toBeDefined()
      expect(mocks.queueApply).not.toHaveBeenCalled()
      await wrapper.get('input[type="checkbox"]').setValue(true)
      await click(wrapper, 'Apply to DOORS')
      expect(mocks.queueApply).toHaveBeenCalledWith('demo', 'preview-1', expect.any(String))
      expect(wrapper.text()).toContain('DOORS export completed')
      expect(findButton(wrapper, 'Apply to DOORS')).toBeUndefined()
    } finally {
      wrapper.unmount()
    }
  })

  it('requests a new preview with an explicitly selected DOORS candidate', async () => {
    mocks.readPreview.mockResolvedValueOnce({
      ...preview,
      can_apply: false,
      counts: { ...counts, conflict: 1 },
      rows: [
        {
          action: 'conflict',
          document: 'DOC-001',
          document_id: 'document-1',
          candidates: [
            { object_number: 21, document: 'DOC-001' },
            { object_number: 27, document: 'DOC-001' }
          ]
        }
      ]
    })
    const wrapper = await openPopup()
    try {
      await click(wrapper, 'Preview export')
      expect(findButton(wrapper, 'Apply to DOORS').attributes('disabled')).toBeDefined()
      const picker = wrapper.findAll('select').find((item) => item.text().includes('#27'))!
      await picker.setValue('27')
      await click(wrapper, 'Preview selected matches')
      expect(mocks.queuePreview).toHaveBeenLastCalledWith(
        'demo',
        '/Demo/Compliance',
        expect.any(String),
        [{ document_id: 'document-1', object_number: 27 }]
      )
      expect(mocks.queuePreview.mock.calls[0][2]).not.toBe(mocks.queuePreview.mock.calls[1][2])
      expect(mocks.queueApply).not.toHaveBeenCalled()
    } finally {
      wrapper.unmount()
    }
  })

  it('checks the original preview without a second write after a lost acknowledgement', async () => {
    mocks.queueApply.mockRejectedValueOnce(new Error('Network timed out'))
    mocks.checkSubmission
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce({ id: 'apply-1', status: 'succeeded' })
    const wrapper = await openPopup()
    try {
      await click(wrapper, 'Preview export')
      await wrapper.get('input[type="checkbox"]').setValue(true)
      await click(wrapper, 'Apply to DOORS')
      expect(findButton(wrapper, 'Create a new preview')).toBeUndefined()
      await click(wrapper, 'Check export submission')
      expect(mocks.checkSubmission).toHaveBeenCalledWith('demo', 'preview-1')
      expect(findButton(wrapper, 'Apply to DOORS')).toBeUndefined()
      await click(wrapper, 'Check export submission')
      expect(mocks.queueApply).toHaveBeenCalledOnce()
      expect(mocks.readResult).toHaveBeenCalledWith({ id: 'apply-1', status: 'succeeded' })
    } finally {
      wrapper.unmount()
    }
  })

  it('requires a fresh preview when the worker rejects stale data', async () => {
    mocks.queueApply.mockResolvedValue({
      id: 'apply-1',
      status: 'failed',
      error_code: 'COMPDOC_DOORS_PREVIEW_STALE'
    })
    const wrapper = await openPopup()
    try {
      await click(wrapper, 'Preview export')
      await wrapper.get('input[type="checkbox"]').setValue(true)
      await click(wrapper, 'Apply to DOORS')
      expect(wrapper.text()).toContain('The reviewed data changed. Create a new preview.')
      expect(findButton(wrapper, 'Apply to DOORS')).toBeUndefined()
      await click(wrapper, 'Preview export')
      expect(mocks.queuePreview).toHaveBeenCalledTimes(2)
    } finally {
      wrapper.unmount()
    }
  })
})
