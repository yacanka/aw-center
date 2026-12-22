<template>
  <n-alert v-if="error" type="error" title="Dashboard could not be loaded" class="dashboard-alert">
    {{ error }}
    <n-button v-if="activeProject" size="small" @click="loadProject(activeProject, true)"
      >Retry</n-button
    >
  </n-alert>

  <n-spin :show="loading" content-style="container: certification-dashboard / inline-size">
    <n-empty v-if="!summary && !loading" description="No dashboard data is available." />
    <template v-else-if="summary && focusedAnalytics">
      <n-flex justify="space-between" align="center" class="summary-meta">
        <n-flex align="center">
          <n-tag v-if="selectedPanel" closable type="info" @close="clearPanel">
            <template v-if="breakdownMode === 'cover'">Cover Page · </template>
            {{ selectedPanel.panel
            }}<template v-if="selectedPanel.ata"> · {{ selectedPanel.ata }}</template>
          </n-tag>
          <n-text v-else>{{ breakdownMode === 'panel' ? 'All panels' : 'All documents' }}</n-text>
          <n-text depth="3" class="scope-caption"
            >Charts and risk priorities share this scope.</n-text
          >
        </n-flex>
        <n-text depth="3" class="scope-caption">Updated {{ formattedGeneratedAt }}</n-text>
      </n-flex>
      <n-grid cols="2 m:4" responsive="screen" :x-gap="12" :y-gap="12" class="metrics">
        <n-gi>
          <n-statistic label="Active documents" :value="focusedAnalytics.total" />
        </n-gi>
        <n-gi>
          <n-statistic label="Overdue actions" :value="focusedAnalytics.overdue" />
        </n-gi>
        <n-gi>
          <n-statistic
            label="Documents with risk signals"
            :value="focusedAnalytics.risk.at_risk_count"
          />
        </n-gi>
        <n-gi>
          <n-statistic label="Archived in project" :value="summary.archived" />
        </n-gi>
      </n-grid>
      <n-alert
        v-if="focusedAnalytics.data_quality.issue_count"
        type="warning"
        title="Data quality needs attention"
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
      <div class="dashboard-grid">
        <div class="dashboard-column">
          <CompDocStatusDashboard
            :show-slice-labels="showSliceLabels"
            :theme-name="themeName"
            :statuses="summary.statuses"
            :counts="focusedAnalytics.chart_status_counts"
            :groups="publicationGroups"
            :slice-route="deliverySliceRoute"
            subtitle="Delivery status · percentages of all documents"
          />
          <CompDocStatusDashboard
            :show-slice-labels="showSliceLabels"
            :theme-name="themeName"
            title="Document CAT"
            subtitle="Category distribution"
            empty-description="No CAT data"
            :counts="focusedAnalytics.cat_counts"
            :rows="catRows"
            :slice-route="catSliceRoute"
          >
            <template #distribution-extra>
              <section class="moc-distribution">
                <h3 class="distribution-heading">Not issued by MoC</h3>
                <div v-for="item in mocRows" :key="item.value" class="moc-row">
                  <span>{{ item.label }}</span>
                  <strong>{{ item.count }}</strong>
                  <n-text depth="3">{{ item.percentage }}%</n-text>
                </div>
                <n-text v-if="!mocRows.length" depth="3">No unissued documents</n-text>
              </section>
            </template>
          </CompDocStatusDashboard>
        </div>
        <CompDocTimelineDashboard
          :display="timelineDisplay"
          :targets="summary.certification_targets"
          :theme-name="themeName"
          :document-count="focusedAnalytics.total"
          :timeline="focusedAnalytics.timeline"
          :performance="focusedAnalytics.performance"
          :pending-days="focusedAnalytics.pending_days"
        />
      </div>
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
      <CompDocRiskDashboard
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
import { computed } from 'vue'
import { ChevronRight20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { RouteLocationRaw } from 'vue-router'
import {
  createCatChartRows,
  createStatusChartRows
} from '@/features/compliance/api/compdocChartData'
import type { TimelineDisplay } from '../composables/dashboardSettings'
import type { ThemeName } from '@/app/services/theme'
import type { DashboardRiskLoader, DashboardRiskScope } from '../models/compdocDashboard'
import {
  useCompdocDashboard,
  type DashboardLoader
} from '@/features/compliance/composables/dashboard'
import { isoToTurkishDateTime } from '@/shared/utils/time'
import CompDocPanelDashboard from './CompDocPanelDashboard.vue'
import CompDocRiskDashboard from './CompDocRiskDashboard.vue'
import CompDocStatusDashboard from './CompDocStatusDashboard.vue'
import CompDocTimelineDashboard from './CompDocTimelineDashboard.vue'

// Match STATUS_FILLS in the Compliance Documents Excel export.
const excelStatusFills = new Map([
  ['authority_approved', '#E2F2E8'],
  ['authority_review', '#FFF0CA'],
  ['airworthiness_review', '#FCE8DA'],
  ['to_be_updated', '#E4EEFC'],
  ['to_be_re-submitted', '#E4EEFC']
])

const props = defineProps<{
  project: string
  loadDashboard: DashboardLoader
  loadRisks: DashboardRiskLoader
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
} = useCompdocDashboard(() => props.project, props.loadDashboard)
const riskScope = computed<DashboardRiskScope>(() => {
  const panel = selectedPanel.value
  if (!panel) return {}
  if (breakdownMode.value === 'cover') return { cover_page_no: panel.panel }
  if (panel.panel_id) {
    return {
      panel_id: panel.panel_id,
      ata: breakdownMode.value === 'ata' ? panel.ata || undefined : undefined
    }
  }
  return breakdownMode.value === 'panel' ? { panel: panel.panel } : { panel_id: panel.id }
})
const themeVars = useThemeVars()
const catRows = computed(() => {
  const colors = themeVars.value
  return createCatChartRows(
    focusedAnalytics.value?.cat_counts ?? {},
    [
      colors.primaryColor,
      colors.infoColor,
      colors.warningColor,
      colors.successColor,
      colors.errorColor
    ],
    colors.textColor3
  )
})
const publicationGroups = computed(() => {
  const analytics = focusedAnalytics.value
  if (!analytics) return []
  return (['issued', 'not_issued'] as const).map((key) => {
    const group = analytics.publication[key]
    const options =
      key === 'issued'
        ? summary.value?.statuses
        : [
            { value: 'delayed', label: 'Delayed' },
            { value: 'expected', label: 'Expected' },
            { value: 'missing_target', label: 'Target date missing' }
          ]
    return {
      key,
      label: key === 'issued' ? 'Issued' : 'Not issued',
      total: group.total,
      rows: createStatusChartRows(group.status_counts, options, themeVars.value.textColor3).map(
        (row) => ({
          ...row,
          color: excelStatusFills.get(row.value) ?? row.color,
          percentage: analytics.total ? Math.round((row.count / analytics.total) * 100) : 0
        })
      )
    }
  })
})
const mocRows = computed(() =>
  createCatChartRows(
    focusedAnalytics.value?.unissued_moc_counts ?? {},
    [],
    themeVars.value.textColor3
  ).map((row) => ({ ...row, label: row.value ? `MoC ${row.value}` : row.label }))
)
const formattedGeneratedAt = computed(() =>
  summary.value ? isoToTurkishDateTime(summary.value.generated_at) : ''
)
const qualityRows = computed(() => {
  const quality = focusedAnalytics.value?.data_quality
  if (!quality) return []
  return (
    [
      ['missing_panel', 'missing panel'],
      ['unknown_status', 'unknown status'],
      ['blank_cover_page', 'blank cover page'],
      ['out_of_order_dates', 'out-of-order workflow dates']
    ] as const
  )
    .map(([key, label]) => ({ key, label, count: quality[key] }))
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
.moc-distribution {
  border-top: 1px solid v-bind('themeVars.dividerColor');
  padding-top: 12px;
}

.distribution-heading {
  margin: 0 0 10px;
  font-size: 15px;
  color: v-bind('themeVars.textColor1');
}

.moc-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 34px 42px;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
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

.dashboard-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  align-items: start;
  margin-bottom: 16px;
}

.dashboard-column {
  display: grid;
  gap: 16px;
  min-width: 0;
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

@container certification-dashboard (min-width: 960px) {
  .dashboard-grid {
    grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
  }
}
</style>
