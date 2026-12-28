// @vitest-environment jsdom
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import CompDocOpenAllocations from '@/features/compliance/components/CompDocOpenAllocations.vue'

const api = vi.hoisted(() => ({ list: vi.fn(), resume: vi.fn(), options: vi.fn() }))
vi.mock('@/features/compliance/api/compdocNumbering', () => ({
  listOpenAllocations: api.list,
  resumeCoverPageAllocation: api.resume,
  fetchNumberingOptions: api.options
}))
const Slot = { template: '<div><slot /></div>' }
const row = (status: string | null) => ({
  id: status || 'none',
  version: 1,
  status: 'requested',
  job_status: status
})
const failed = row('failed')
function open() {
  const panel = mount(CompDocOpenAllocations, {
    props: { project: 'first' },
    global: {
      stubs: {
        NModal: Slot,
        NSpace: Slot,
        NFlex: Slot,
        NSelect: true,
        NSpin: Slot,
        NList: Slot,
        NListItem: Slot,
        NThing: Slot,
        NEmpty: true,
        NPagination: true,
        NumaratorConnectionPrompt: true,
        NButton: { template: '<button><slot /></button>' }
      }
    }
  })
  panel.vm.openModal()
  return panel
}

enableAutoUnmount(afterEach)
beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('$message', { error: vi.fn() })
})
afterEach(() => vi.unstubAllGlobals())

it('keeps another owner’s number request read only', async () => {
  api.list.mockResolvedValue({ count: 1, results: [{ ...failed, can_resume: false }] })
  const panel = open()
  await flushPromises()
  expect(panel.text()).toContain('Only the requester can resume.')
  expect(panel.findAll('button').some((button) => button.text() === 'Resume')).toBe(false)
  expect(api.resume).not.toHaveBeenCalled()
})

it('allows only inactive jobs to resume and reloads the open list after submitting', async () => {
  const rows = [
    'queued',
    'running',
    'cancel_requested',
    'failed',
    'reconciliation_required',
    'cancelled',
    null
  ].map(row)
  api.list
    .mockResolvedValueOnce({ count: rows.length, results: rows })
    .mockResolvedValueOnce({ count: 0, results: [] })
  const panel = open()
  await flushPromises()
  const buttons = panel.findAll('button').filter((button) => button.text() === 'Resume')
  expect(buttons.map((button) => button.element.disabled)).toEqual([
    true,
    true,
    true,
    false,
    false,
    false,
    false
  ])
  await buttons[3].trigger('click')
  await flushPromises()
  expect(api.resume).toHaveBeenCalledExactlyOnceWith('first', failed)
  expect(api.list).toHaveBeenCalledTimes(2)
  expect(panel.text()).not.toContain('Resume')
})

it('keeps late resume errors out of another project’s list', async () => {
  const pending = Promise.withResolvers<unknown>()
  api.list
    .mockResolvedValueOnce({ count: 1, results: [failed] })
    .mockResolvedValue({ count: 0, results: [] })
  api.resume.mockReturnValueOnce(pending.promise)
  const panel = open()
  await flushPromises()
  await panel
    .findAll('button')
    .find((button) => button.text() === 'Resume')!
    .trigger('click')
  await panel.setProps({ project: 'second' })
  pending.reject({ code: 'INTEGRATION_CONNECTION_REQUIRED', detail: 'Connect' })
  await flushPromises()
  expect(window.$message.error).not.toHaveBeenCalled()
  expect(api.list).toHaveBeenLastCalledWith('second', 1, null)
  expect(panel.text()).not.toContain('Resume')
})
