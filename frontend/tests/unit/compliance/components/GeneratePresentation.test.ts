// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import GeneratePresentation from '@/features/compliance/components/GeneratePresentation.vue'
import type {
  PresentationData,
  PresentationLoader
} from '@/features/compliance/models/compdocDashboard'
import { dashboardSummary } from '../../../fixtures/compdocDashboard.fixtures'

const mocks = vi.hoisted(() => ({ build: vi.fn(), download: vi.fn() }))
vi.mock('@/features/compliance/services/presentation', () => ({ buildPresentation: mocks.build }))
vi.mock('@/shared/services/download', () => ({ saveBlobAsFile: mocks.download }))
vi.mock('@vicons/fluent', () => ({ SlideAdd20Regular: {} }))
vi.mock('naive-ui', () => ({
  NCheckbox: { name: 'NCheckbox' },
  NFormItem: { name: 'NFormItem' },
  NInput: { name: 'NInput' }
}))

const slot = { template: '<div><slot/></div>' }
function dialog(loadPresentation: PresentationLoader) {
  const wrapper = mount(GeneratePresentation, {
    props: { project: 'demo', summary: dashboardSummary('demo'), loadPresentation },
    global: {
      stubs: {
        NButton: { template: '<button><slot/></button>' },
        NModal: {
          props: ['show'],
          template: '<div v-if="show"><slot/><slot name="footer"/></div>'
        },
        NCheckbox: {
          props: ['checked'],
          emits: ['update:checked'],
          template:
            '<input type="checkbox" :checked="checked" @change="$emit(\'update:checked\',!checked)" />'
        },
        NInput: true,
        NSelect: true,
        NIcon: true,
        NAlert: slot,
        NFormItem: slot,
        NScrollbar: slot,
        NGrid: slot,
        NGi: slot,
        NFlex: slot,
        NText: slot
      }
    }
  })
  const click = (label: string) =>
    wrapper
      .findAll('button')
      .find((b) => b.text() === label)!
      .trigger('click')
  return { wrapper, click }
}

function snapshot(): PresentationData {
  return {
    summary: dashboardSummary('demo'),
    assignments: [],
    can_view_assignments: false,
    overdue: []
  }
}
describe('Generate presentation dialog', () => {
  it('downloads once from a fresh snapshot and applies section choices', async () => {
    const report = snapshot()
    const load = vi.fn().mockResolvedValue(report)
    const blob = new Blob(['demo'])
    mocks.build.mockResolvedValue(blob)
    const { wrapper, click } = dialog(load)
    await click('Generate Presentation')
    expect(load).not.toHaveBeenCalled()
    await wrapper.get('input[type="checkbox"]').setValue(false)
    await click('Download PPTX')
    await vi.waitFor(() =>
      expect(mocks.download).toHaveBeenCalledWith(blob, 'AW-Center-demo-22.07.2026.pptx')
    )
    expect(load).toHaveBeenCalledTimes(1)
    expect(mocks.build.mock.calls[0][0]).toBe(report)
    expect(mocks.build.mock.calls[0][1].sections).not.toContain('summary')
    wrapper.unmount()
  })
  it('cancels stale requests when the active project changes', async () => {
    let finish!: (value: PresentationData) => void
    const load = vi.fn().mockReturnValue(
      new Promise((resolve) => {
        finish = resolve
      })
    )
    const { wrapper, click } = dialog(load)
    await click('Generate Presentation')
    await click('Download PPTX')
    await wrapper.setProps({ project: 'another' })
    expect(load.mock.calls[0][1].aborted).toBe(true)
    const calls = mocks.download.mock.calls.length
    finish(snapshot())
    await flushPromises()
    expect(mocks.download).toHaveBeenCalledTimes(calls)
    wrapper.unmount()
  })
})
