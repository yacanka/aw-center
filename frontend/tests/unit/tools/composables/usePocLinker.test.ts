// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { expect, it, vi } from 'vitest'
import { usePocLinker } from '@/features/tools/composables/usePocLinker'
import { viewPreferences } from '@/shared/utils/viewPreferences'

const api = vi.hoisted(() => ({ fetchDoorsStatus: vi.fn(), enqueueDoorsRequirementLink: vi.fn() }))
vi.mock('@/features/integrations/api/doorsAutomation', () => api)
vi.mock('@/features/session/stores/session', () => ({
  useSessionStore: () => ({ getUser: { id: 31, is_staff: true } })
}))
vi.mock('@/features/jobs/composables/usePageJob', () => ({
  usePageJob: () => ({ job: ref(null), active: ref(false), setJob: vi.fn() })
}))

it('ignores saved targets and write mode, requires direction, and remembers only the crop', async () => {
  window.$message = { success: vi.fn() } as never
  api.fetchDoorsStatus.mockResolvedValue({ configured: true, available: true })
  api.enqueueDoorsRequirementLink.mockResolvedValue({ id: 'job' })
  const input = {
    ref_module_name: '/Project/A',
    target_module_name: '/Project/B',
    link_module_name: '/Project/Links',
    ref_attr_req: 'Req',
    ref_attr_poc: 'Poc',
    target_attr_poc: 'Poc'
  }
  localStorage.setItem(
    'poc_linker',
    JSON.stringify({
      ...input,
      direction: 'tar2ref',
      activeness: true,
      start_index: 3,
      text_length: 5
    })
  )
  const saved = viewPreferences(31, 'poc-linker')
  saved.save({ start_index: 2, text_length: 7, direction: 'tar2ref', activeness: true })
  let state!: ReturnType<typeof usePocLinker>
  const wrapper = mount({
    setup() {
      state = usePocLinker()
      return () => null
    }
  })
  await flushPromises()
  expect(state.form).toMatchObject({
    ref_module_name: '',
    direction: null,
    activeness: false,
    start_index: 0
  })
  expect(state.previousCrop).toEqual({ start_index: 2, text_length: 7 })
  Object.assign(state.form, input, { target_module_name: '/Project/a' })
  expect(state.canQueue.value).toBe(false)
  expect(state.inputHint.value).toContain('must be different')
  Object.assign(state.form, input, { activeness: true })
  await state.queue()
  expect(api.enqueueDoorsRequirementLink).not.toHaveBeenCalled()
  state.form.direction = 'tar2ref'
  await state.queue()
  expect(api.enqueueDoorsRequirementLink).toHaveBeenCalledWith(
    expect.objectContaining({ direction: 'tar2ref', activeness: true }),
    expect.any(String)
  )
  expect(saved.read()).toEqual({ start_index: 0, text_length: -1 })
  expect(state.form).toMatchObject({ activeness: false, direction: null })
  wrapper.unmount()
})
