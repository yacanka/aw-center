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
    <n-empty v-if="!summary && !loading && !error" description="No dashboard data is available." />
    <template v-else-if="summary && focusedAnalytics">
      <n-flex justify="space-between" align="center" class="views">
        <n-tabs v-model:value="view" type="segment" class="view-tabs">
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
      <n-flex justify="space-between" align="center" class="summary-meta">
        <n-flex align="center">
          <n-tag v-if="selectedPanel" closable type="info" @close="clearPanel">
            {{ selectedPanel.panel
            }}<template v-if="selectedPanel.ata"> · {{ selectedPanel.ata }}</template>
          </n-tag>
          <n-text v-else>{{ breakdownMode !== 'ata' ? 'All panels' : 'All documents' }}</n-text>
          <n-text depth="3" class="scope-caption"
            >Charts and risk priorities share this scope.</n-text
          >
        </n-flex>
        <n-text depth="3" class="scope-caption">Updated {{ formattedGeneratedAt }}</n-text>
      </n-flex>
      <ExecutiveSummary
        v-if="view === 'executive'"
        :scope="focusedAnalytics"
        :summary="summary"
        :atas="breakdowns.ata"
        :selected="selectedPanel"
        :slice-route="sliceRoute"
        @focus="focusExecutive"
      />
      <n-grid v-else cols="1 s:2" responsive="screen" :x-gap="12" :y-gap="12" class="metrics">
        <n-gi>
          <n-statistic label="Active documents" :value="focusedAnalytics.total" />
        </n-gi>
        <n-gi>
          <n-statistic
            label="Documents with risk signals"
            :value="focusedAnalytics.risk.at_risk_count"
          />
        </n-gi>
      </n-grid>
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
      <n-alert v-else-if="view === 'executive'" type="success" class="dashboard-alert">{{
        errorText('No data quality findings', 'Veri kalitesi sorunu bulunmadı')
      }}</n-alert>
      <DashboardPngExport
        :theme-name="themeName"
        :scope="focusedAnalytics"
        v-slot="{ theme, capture }"
      >
        <DashboardCharts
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
        v-if="view === 'detailed'"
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
      <CompDocRiskDashboard
        v-if="view === 'detailed'"
        :project="activeProject"
        :risk="focusedAnalytics.risk"
        :scope="riskScope"
        :load-risks="loadRisks"
        :level-route="(level) => sliceRoute({ dashboard_risk: level })"
      />
    </template>
  </n-spin>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, ref } from 'vue'
import GeneratePresentation from './GeneratePresentation.vue'
import ExecutiveSummary from './ExecutiveSummary.vue'
import { qualityRules } from '../models/qualityRules'
import { ChevronRight20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { RouteLocationRaw } from 'vue-router'
import type { TimelineDisplay } from '../composables/dashboardSettings'
import type { ThemeName } from '@/app/services/theme'
import type {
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
function focusExecutive(row: DashboardPanel | null, mode: 'panel' | 'ata') {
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
  return sliceRoute({ dashboard_cat: value })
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
.views {
  margin-bottom: 16px;
}
.view-tabs {
  width: min(100%, 420px);
}
.summary-meta {
  margin: 8px 0 16px;
}

.scope-caption {
  font-size: 12px;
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

.metrics {
  margin: 4px 0 16px;
}

.metrics :deep(.n-statistic) {
  height: 100%;
  padding: clamp(12px, 2vw, 18px);
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: 10px;
  background: v-bind('themeVars.cardColor');
  font-variant-numeric: tabular-nums;
}
</style>
