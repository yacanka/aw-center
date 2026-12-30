<template>
  <n-alert
    v-if="error"
    type="error"
    :title="errorTitle || errorText('Dashboard could not be loaded', 'Pano yüklenemedi')"
    class="dashboard-alert"
  >
    <ErrorMessage :message="error" />
    <n-button v-if="activeProject" size="small" @click="loadProject(activeProject, true)">{{
      retryLabel || errorText('Retry', 'Yeniden yükle')
    }}</n-button>
  </n-alert>

  <n-spin :show="loading" content-style="container: certification-dashboard / inline-size">
    <n-card v-if="!summary && !loading && !error" size="small">
      <CertificationEmptyState description="No dashboard data is available." />
    </n-card>
    <template v-else-if="summary && focusedAnalytics">
      <DashboardSummary
        :scope="focusedAnalytics"
        :panels="summary.panel_groups"
        :atas="breakdowns.ata"
        :selected="selectedPanel"
        :updated="formattedGeneratedAt"
        :slice-route="sliceRoute"
        @focus="focusScope"
      >
        <n-flex justify="space-between" align="center" :size="8">
          <n-tabs v-model:value="view" type="segment" size="small" class="view-tabs">
            <n-tab name="detailed">{{ errorText('Detailed Dashboard', 'Detaylı pano') }}</n-tab>
            <n-tab name="executive">{{ errorText('Executive Summary', 'Yönetici özeti') }}</n-tab>
          </n-tabs>
          <GeneratePresentation
            v-if="loadPresentation"
            :project="project"
            :summary="summary"
            :load-presentation="loadPresentation"
          />
        </n-flex>
        <template #actions>
          <DashboardPngButton v-if="view === 'detailed'" @open="pngExport?.open($event)" />
        </template>
      </DashboardSummary>
      <template v-if="view === 'executive'">
        <n-alert
          v-if="qualityRows.length"
          :type="focusedAnalytics.data_quality.issue_count ? 'warning' : 'info'"
          :title="
            focusedAnalytics.data_quality.issue_count
              ? errorText('Data quality needs attention', 'Veri kalitesi kontrolü gerekiyor')
              : errorText('Unable to check', 'Kontrol edilemedi')
          "
          class="dashboard-alert"
        >
          <n-flex :size="8">
            <router-link
              v-for="row in qualityRows"
              :key="row.key"
              class="quality-link"
              :to="sliceRoute({ dashboard_quality: row.key })"
            >
              {{ row.count }} {{ row.label }}
              <ChevronRight20Regular aria-hidden="true" />
            </router-link>
          </n-flex>
        </n-alert>
        <n-alert v-else type="success" class="dashboard-alert">{{
          errorText('No data quality findings', 'Veri kalitesi sorunu bulunmadı')
        }}</n-alert>
        <ExecutiveSummary :summary="summary" :selected="selectedPanel" @focus="focusScope" />
        <CompDocRiskDashboard
          :project="activeProject"
          :risk="focusedAnalytics.risk"
          :scope="riskScope"
          :load-risks="loadRisks"
          :level-route="(level) => sliceRoute({ dashboard_risk: level })"
        />
      </template>
      <template v-else>
        <DashboardPngExport
          ref="pngExport"
          :theme-name="themeName"
          :scope="focusedAnalytics"
          v-slot="{ theme, capture }"
        >
          <DashboardCharts
            v-model:category-filter="categoryFilter"
            :theme-name="theme"
            :capture="capture"
            :focused-analytics="focusedAnalytics"
            :summary="summary"
            :show-slice-labels="showSliceLabels"
            :timeline-display="timelineDisplay"
            :delivery-slice-route="deliverySliceRoute"
            :cat-slice-route="catSliceRoute"
          />
        </DashboardPngExport>
        <CompDocPanelDashboard
          v-model:mode="breakdownMode"
          :has-ata="breakdowns.ata.length > 0"
          :has-cover="breakdowns.cover.length > 0"
          :statuses="summary.statuses"
          class="panel-breakdown"
          :loading="loading"
          :panels="displayedPanels"
          :selected-panel="selectedPanel?.id"
          @select="togglePanel"
        />
      </template>
    </template>
  </n-spin>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, ref, useTemplateRef } from 'vue'
import GeneratePresentation from './GeneratePresentation.vue'
import CertificationEmptyState from './CertificationEmptyState.vue'
import DashboardSummary from './DashboardSummary.vue'
import ExecutiveSummary from './ExecutiveSummary.vue'
import { qualityRules } from '../models/qualityRules'
import { ChevronRight20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { RouteLocationRaw } from 'vue-router'
import type { TimelineDisplay } from '../composables/dashboardSettings'
import type { ThemeName } from '@/app/services/theme'
import type {
  DashboardCategoryFilter,
  DashboardRiskLoader,
  DashboardRiskScope,
  PresentationLoader,
  DashboardPanel
} from '../models/compdocDashboard'
import {
  useCompdocDashboard,
  type DashboardPreferences,
  type DashboardLoader
} from '@/features/compliance/composables/dashboard'
import { isoToTurkishDateTime } from '@/shared/utils/time'
import CompDocPanelDashboard from './CompDocPanelDashboard.vue'
import CompDocRiskDashboard from './CompDocRiskDashboard.vue'
import DashboardCharts from './DashboardCharts.vue'
import DashboardPngButton from './DashboardPngButton.vue'
import DashboardPngExport from './DashboardPngExport.vue'

const props = defineProps<{
  retryLabel?: string
  errorTitle?: string
  project: string
  loadDashboard: DashboardLoader
  preferences?: DashboardPreferences
  loadRisks: DashboardRiskLoader
  loadPresentation?: PresentationLoader
  themeName: ThemeName
  showSliceLabels?: boolean
  timelineDisplay?: TimelineDisplay
}>()
const {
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
  clearPanel
} = useCompdocDashboard(
  () => props.project,
  props.loadDashboard,
  () => props.preferences
)
const view = ref<'executive' | 'detailed'>('detailed')
const pngExport = useTemplateRef<InstanceType<typeof DashboardPngExport>>('pngExport')
const categoryFilter = ref<DashboardCategoryFilter>('all')
function focusScope(row: DashboardPanel | null, mode: 'panel' | 'ata') {
  if (!row) {
    clearPanel()
    return
  }
  breakdownMode.value = mode
  togglePanel(row)
}
const riskScope = computed<DashboardRiskScope>(() => {
  const panel = selectedPanel.value
  if (!panel) return {}
  if (panel.panel_id) {
    return {
      panel_id: panel.panel_id,
      ata: breakdownMode.value === 'ata' ? panel.ata || undefined : undefined
    }
  }
  return breakdownMode.value !== 'ata' ? { panel: panel.panel } : { panel_id: panel.id }
})
const themeVars = useThemeVars()
const formattedGeneratedAt = computed(() =>
  summary.value ? isoToTurkishDateTime(summary.value.generated_at) : ''
)
const qualityRows = computed(() => {
  const quality = focusedAnalytics.value?.data_quality
  if (!quality) return []
  return qualityRules
    .map(({ key, en, tr }) => ({ key, label: errorText(en, tr), count: quality[key] }))
    .filter((row) => row.count)
})

function deliverySliceRoute(value: string, group?: 'issued' | 'not_issued') {
  return sliceRoute({ dashboard_delivery: group === 'issued' ? `issued:${value}` : value })
}

function catSliceRoute(value: string) {
  return sliceRoute({
    dashboard_cat: value,
    ...(categoryFilter.value !== 'all' && { dashboard_delivery: categoryFilter.value })
  })
}

function sliceRoute(query: Record<string, string>): RouteLocationRaw {
  const { panel_id, panel, ata, cover_page_no } = riskScope.value
  if (cover_page_no) query.dashboard_cover_page_no = cover_page_no
  if (panel_id) query.dashboard_panel_id = panel_id
  if (panel) query.dashboard_panel = panel
  if (ata) query.dashboard_ata = ata
  return { name: 'compdocs', params: { project: activeProject.value }, query }
}
</script>

<style scoped>
.view-tabs {
  width: min(100%, 420px);
}
.dashboard-alert,
.panel-breakdown {
  margin-bottom: 16px;
}

.quality-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 32px;
  padding: 4px 8px;
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: 6px;
  background: v-bind('themeVars.cardColor');
  color: v-bind('themeVars.textColor1');
  text-decoration: none;
}

.quality-link svg {
  width: 14px;
  height: 14px;
}

.quality-link:is(:hover, :focus-visible) {
  border-color: v-bind('themeVars.primaryColor');
}

.quality-link:focus-visible {
  outline: 2px solid v-bind('themeVars.primaryColor');
  outline-offset: 2px;
}
</style>
