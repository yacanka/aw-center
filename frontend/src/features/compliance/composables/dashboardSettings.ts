import { reactive, watch } from 'vue'

export interface DashboardSettings {
  show_slice_labels: boolean
}

export interface DashboardSettingsStore {
  read(project: string, signal: AbortSignal): Promise<DashboardSettings>
  save(project: string, settings: DashboardSettings): Promise<void>
}

const storageKey = (project: string) => `compdocs>dashboard_settings>${project}`

export const browserDashboardSettings: DashboardSettingsStore = {
  async read(project) {
    const raw = localStorage.getItem(storageKey(project))
    if (raw) {
      try {
        return { show_slice_labels: JSON.parse(raw)?.show_slice_labels === true }
      } catch (error) {
        if (!(error instanceof SyntaxError)) throw error
      }
    }
    return { show_slice_labels: false }
  },
  async save(project, settings) {
    localStorage.setItem(storageKey(project), JSON.stringify(settings))
  }
}

export function useDashboardSettings(
  project: () => string | undefined,
  store: DashboardSettingsStore
) {
  const state = reactive({ showSliceLabels: false, busy: false, error: '', open: false })
  let current: AbortController | undefined
  watch(
    project,
    async (slug, _, onCleanup) => {
      state.open = false
      state.showSliceLabels = false
      state.error = ''
      state.busy = Boolean(slug)
      if (!slug) return

      const controller = new AbortController()
      current = controller
      onCleanup(() => controller.abort())
      try {
        const settings = await store.read(slug, controller.signal)
        if (!controller.signal.aborted) state.showSliceLabels = settings.show_slice_labels
      } catch {
        if (!controller.signal.aborted)
          state.error = 'Ayarlar okunamadı. Varsayılan görünüm kullanılıyor.'
      } finally {
        if (!controller.signal.aborted) state.busy = false
      }
    },
    { immediate: true, flush: 'sync' }
  )

  async function setSliceLabels(enabled: boolean) {
    const slug = project()
    const signal = current?.signal
    if (!slug || !signal || signal.aborted || state.busy) return
    state.showSliceLabels = enabled
    state.busy = true
    state.error = ''
    try {
      // Let a submitted save finish for its original project even after navigation.
      await store.save(slug, { show_slice_labels: enabled })
    } catch {
      if (!signal.aborted)
        state.error = 'Ayar kaydedilemedi. Değişiklik yalnızca bu görünümde geçerli.'
    } finally {
      if (!signal.aborted) state.busy = false
    }
  }
  return { state, setSliceLabels }
}
