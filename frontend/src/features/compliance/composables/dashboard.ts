import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type {
  CompDocDashboardSummary,
  DashboardBreakdownMode,
  DashboardPanel
} from '@/features/compliance/models/compdocDashboard'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'

export type DashboardLoader = (
  project: string,
  signal: AbortSignal,
  refresh: boolean
) => Promise<CompDocDashboardSummary>

export interface DashboardPreferences {
  read(): Record<string, unknown>
  save(value: Record<string, unknown>): void
}

/** Load analytics for the authorized project selected by the route. */
export function useCompdocDashboard(
  project: () => string,
  fetchDashboard: DashboardLoader,
  preferences?: () => DashboardPreferences | undefined
) {
  const activeProject = computed(project)
  const summary = ref<CompDocDashboardSummary | null>(null)
  const loading = ref(false)
  const error = ref<ErrorFeedback>('')
  const breakdownMode = ref<DashboardBreakdownMode>('panel')
  const breakdowns = computed<Record<DashboardBreakdownMode, DashboardPanel[]>>(() => {
    const data = summary.value
    const unresolved = (data?.unassigned_ata_groups || []).map(({ ata, analytics }) => ({
      id: `unassigned:${ata}`,
      panel_id: 'unassigned',
      panel: 'Unassigned',
      ata,
      analytics
    }))
    return {
      panel: data?.panel_groups || [],
      ata: [...(data?.panels || []), ...unresolved].filter(
        (row) => row.ata.trim() && row.analytics.total
      ),
      cover: data?.panel_groups || []
    }
  })
  const displayedPanels = computed(() => breakdowns.value[breakdownMode.value])
  const selectedPanelId = ref<string | null>(null)
  const selectedPanel = computed(
    () => displayedPanels.value.find((panel) => panel.id === selectedPanelId.value) || null
  )
  watch(breakdownMode, () => (selectedPanelId.value = null), { flush: 'sync' })
  watch([breakdownMode, selectedPanelId], ([mode, panel]) => {
    if (summary.value && !loading.value && summary.value.project === activeProject.value)
      preferences?.()?.save({ mode, panel })
  })
  const focusedAnalytics = computed(() => selectedPanel.value?.analytics || summary.value)
  let activeController: AbortController | null = null
  let requestSequence = 0

  async function loadProject(projectSlug: string, refresh = false) {
    const sequence = ++requestSequence
    activeController?.abort()
    const controller = new AbortController()
    activeController = controller
    const entering = projectSlug !== summary.value?.project
    if (entering) {
      summary.value = null
      selectedPanelId.value = null
    }
    loading.value = true
    error.value = ''
    try {
      const result = await fetchDashboard(projectSlug, controller.signal, refresh)
      if (sequence === requestSequence) {
        summary.value = result
        if (entering) {
          const saved = preferences?.()?.read()
          if (saved?.mode === 'ata' || saved?.mode === 'cover' || saved?.mode === 'panel')
            breakdownMode.value = saved.mode
          selectedPanelId.value =
            typeof saved?.panel === 'string' &&
            displayedPanels.value.some((row) => row.id === saved.panel)
              ? saved.panel
              : null
        }
        if (!displayedPanels.value.length) breakdownMode.value = 'panel'
        if (!selectedPanel.value) selectedPanelId.value = null
      }
    } catch (requestError) {
      if (controller.signal.aborted || sequence !== requestSequence) return
      summary.value = null
      error.value = formatApiErrorFeedback(requestError)
    } finally {
      if (sequence === requestSequence) loading.value = false
    }
  }

  function togglePanel(panel: DashboardPanel) {
    selectedPanelId.value = selectedPanelId.value === panel.id ? null : panel.id
  }

  watch(activeProject, (slug) => loadProject(slug), { immediate: true })
  onBeforeUnmount(() => {
    requestSequence += 1
    activeController?.abort()
  })

  return {
    activeProject,
    breakdownMode,
    breakdowns,
    displayedPanels,
    error,
    loading,
    loadProject,
    summary,
    focusedAnalytics,
    selectedPanel,
    togglePanel,
    clearPanel: () => (selectedPanelId.value = null)
  }
}
