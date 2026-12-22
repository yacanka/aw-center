import { reactive, watch } from 'vue'

export const monthIntervals = [0, 1, 2, 3, 6, 12] as const
export type MonthInterval = (typeof monthIntervals)[number]
export interface TimelineDisplay {
  showRemaining: boolean
  showTc: boolean
  showStc: boolean
  monthInterval: MonthInterval
}
export interface DashboardSettings {
  show_slice_labels: boolean
  show_remaining?: boolean
  show_tc?: boolean
  show_stc?: boolean
  month_interval?: MonthInterval
}

export interface DashboardSettingsStore {
  read(project: string, signal: AbortSignal): Promise<DashboardSettings>
  save(project: string, settings: DashboardSettings): Promise<void>
}

const storageKey = (project: string) => `compdocs>dashboard_settings>${project}`

const defaults = (): TimelineDisplay => ({
  showRemaining: true,
  showTc: true,
  showStc: true,
  monthInterval: 0
})

function parseSettings(data: DashboardSettings | null): DashboardSettings {
  const result: DashboardSettings = { show_slice_labels: data?.show_slice_labels === true }
  for (const key of ['show_remaining', 'show_tc', 'show_stc'] as const) {
    if (typeof data?.[key] === 'boolean') result[key] = data[key]
  }
  if (data?.month_interval !== undefined && monthIntervals.includes(data.month_interval)) {
    result.month_interval = data.month_interval
  }
  return result
}

export const browserDashboardSettings: DashboardSettingsStore = {
  async read(project) {
    const raw = localStorage.getItem(storageKey(project))
    if (raw) {
      try {
        return parseSettings(JSON.parse(raw))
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
  const state = reactive({
    ...defaults(),
    showSliceLabels: false,
    busy: false,
    error: '',
    open: false
  })
  let current: AbortController | undefined
  watch(
    project,
    async (slug, _, onCleanup) => {
      Object.assign(state, defaults())
      state.open = false
      state.showSliceLabels = false
      state.error = ''
      state.busy = Boolean(slug)
      if (!slug) return

      const controller = new AbortController()
      current = controller
      onCleanup(() => controller.abort())
      try {
        const settings = parseSettings(await store.read(slug, controller.signal))
        if (controller.signal.aborted) return
        state.showSliceLabels = settings.show_slice_labels
        state.showRemaining = settings.show_remaining ?? true
        state.showTc = settings.show_tc ?? true
        state.showStc = settings.show_stc ?? true
        state.monthInterval = settings.month_interval ?? 0
      } catch {
        if (!controller.signal.aborted)
          state.error = 'Ayarlar okunamadı. Varsayılan görünüm kullanılıyor.'
      } finally {
        if (!controller.signal.aborted) state.busy = false
      }
    },
    { immediate: true, flush: 'sync' }
  )

  async function update(change: Partial<TimelineDisplay & { showSliceLabels: boolean }>) {
    const slug = project()
    const signal = current?.signal
    if (!slug || !signal || signal.aborted || state.busy) return
    Object.assign(state, change)
    state.busy = true
    state.error = ''
    try {
      // Let a submitted save finish for its original project even after navigation.
      await store.save(slug, {
        show_slice_labels: state.showSliceLabels,
        show_remaining: state.showRemaining,
        show_tc: state.showTc,
        show_stc: state.showStc,
        month_interval: state.monthInterval
      })
    } catch {
      if (!signal.aborted)
        state.error = 'Ayar kaydedilemedi. Değişiklik yalnızca bu görünümde geçerli.'
    } finally {
      if (!signal.aborted) state.busy = false
    }
  }
  return {
    state,
    update,
    setSliceLabels: (enabled: boolean) => update({ showSliceLabels: enabled })
  }
}
