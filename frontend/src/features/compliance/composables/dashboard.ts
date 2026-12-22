import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type {
  CompDocDashboardSummary,
  DashboardBreakdownMode,
  DashboardPanel
} from '@/features/compliance/models/compdocDashboard'
import { formatApiError } from '@/shared/api/apiError'

export type DashboardLoader = (
  project: string,
  signal: AbortSignal,
  refresh: boolean
) => Promise<CompDocDashboardSummary>

/** Load analytics for the authorized project selected by the route. */
export function useCompdocDashboard(project: () => string, fetchDashboard: DashboardLoader) {
  const activeProject = computed(project)
  const summary = ref<CompDocDashboardSummary | null>(null)
  const loading = ref(false)
  const error = ref('')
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
      cover: (data?.cover_page_groups || [])
        .filter((row) => row.cover_page_no.trim() && row.analytics.total)
        .map(({ cover_page_no, analytics }) => ({
          id: `cover:${cover_page_no}`,
          panel: cover_page_no,
          ata: '',
          analytics
        }))
    }
  })
  const displayedPanels = computed(() => breakdowns.value[breakdownMode.value])
  const selectedPanelId = ref<string | null>(null)
  const selectedPanel = computed(
    () => displayedPanels.value.find((panel) => panel.id === selectedPanelId.value) || null
  )
  watch(breakdownMode, () => (selectedPanelId.value = null))
  const focusedAnalytics = computed(() => selectedPanel.value?.analytics || summary.value)
  let activeController: AbortController | null = null
  let requestSequence = 0

  async function loadProject(projectSlug: string, refresh = false) {
    const sequence = ++requestSequence
    activeController?.abort()
    const controller = new AbortController()
    activeController = controller
    if (projectSlug !== summary.value?.project) {
      summary.value = null
      selectedPanelId.value = null
    }
    loading.value = true
    error.value = ''
    try {
      const result = await fetchDashboard(projectSlug, controller.signal, refresh)
      if (sequence === requestSequence) {
        summary.value = result
        if (!displayedPanels.value.length) breakdownMode.value = 'panel'
        if (!selectedPanel.value) selectedPanelId.value = null
      }
    } catch (requestError) {
      if (controller.signal.aborted || sequence !== requestSequence) return
      summary.value = null
      error.value = formatApiError(requestError)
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
