// @vitest-environment jsdom
import { flushPromises } from '@vue/test-utils'
import { effectScope, ref } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  browserDashboardSettings,
  useDashboardSettings,
  type DashboardSettings
} from '@/features/compliance/composables/dashboardSettings'

describe('project dashboard settings', () => {
  afterEach(() => localStorage.clear())

  it('defaults off, ignores broken settings and isolates browser projects', async () => {
    const store = browserDashboardSettings
    const signal = new AbortController().signal
    const enabled = { show_slice_labels: true }
    const disabled = { show_slice_labels: false }
    await store.save('one', enabled)
    expect(await store.read('two', signal)).toEqual(disabled)
    expect(await store.read('one', signal)).toEqual(enabled)
    localStorage.setItem(localStorage.key(0)!, '{')
    expect(await store.read('one', signal)).toEqual(disabled)
    localStorage.setItem(localStorage.key(0)!, '{"show_slice_labels":"true"}')
    expect(await store.read('one', signal)).toEqual(disabled)
  })

  it('persists per-project timeline options, retaining older defaults on project change', async () => {
    const project = ref('one')
    const scope = effectScope()
    const settings = scope.run(() =>
      useDashboardSettings(() => project.value, browserDashboardSettings)
    )!
    await flushPromises()
    await settings.update({ showRemaining: false, showTc: false, monthInterval: 12 })
    await settings.setSliceLabels(true)
    project.value = 'two'
    await flushPromises()
    expect(settings.state).toMatchObject({
      showRemaining: true,
      showTc: true,
      showStc: true,
      monthInterval: 0
    })
    project.value = 'one'
    await flushPromises()
    expect(settings.state).toMatchObject({
      showRemaining: false,
      showTc: false,
      showStc: true,
      monthInterval: 12,
      showSliceLabels: true
    })
    scope.stop()
  })

  it('discards stale reads and closes the dialog on project change', async () => {
    const project = ref('one')
    let resolve!: (settings: DashboardSettings) => void
    const first = new Promise<DashboardSettings>((done) => {
      resolve = done
    })
    const read = vi.fn().mockReturnValueOnce(first).mockResolvedValue({ show_slice_labels: false })
    const scope = effectScope()
    const settings = scope.run(() =>
      useDashboardSettings(() => project.value, { read, save: vi.fn() })
    )!
    settings.state.open = true
    project.value = 'two'
    expect(read.mock.calls[0][1].aborted).toBe(true)
    resolve({ show_slice_labels: true })
    await flushPromises()
    expect(settings.state).toMatchObject({ open: false, busy: false, showSliceLabels: false })
    scope.stop()
  })

  it('keeps the dashboard usable when local storage is unavailable', async () => {
    const scope = effectScope()
    const fail = vi.fn().mockRejectedValue(new Error('unavailable'))
    const settings = scope.run(() => useDashboardSettings(() => 'one', { read: fail, save: fail }))!
    await flushPromises()
    expect(settings.state.showSliceLabels).toBe(false)
    expect(settings.state.error).toContain('okunamadı')
    await settings.setSliceLabels(true)
    expect(settings.state.showSliceLabels).toBe(true)
    expect(settings.state.error).toContain('kaydedilemedi')
    expect(settings.state.busy).toBe(false)
    scope.stop()
  })
})
