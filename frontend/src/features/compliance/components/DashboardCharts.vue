<template>
  <div class="dashboard-grid" :class="{ capturing: capture }">
    <div
      v-if="!capture || capture.card === 'status' || capture.card === 'cat'"
      class="dashboard-column"
    >
      <CompDocStatusDashboard
        v-if="!capture || capture.card === 'status'"
        card="status"
        :scale="capture?.scale"
        :show-slice-labels="showSliceLabels"
        :theme-name="themeName"
        :statuses="summary.statuses"
        :counts="focusedAnalytics.chart_status_counts"
        :groups="publicationGroups"
        :slice-route="deliverySliceRoute"
        subtitle="Delivery status · percentages of all documents"
      />
      <CompDocStatusDashboard
        v-if="!capture || capture.card === 'cat'"
        card="cat"
        :scale="capture?.scale"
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
      v-if="!capture || capture.card === 'burndown' || capture.card === 'release'"
      :capture="capture"
      :display="timelineDisplay"
      :targets="summary.certification_targets"
      :theme-name="themeName"
      :document-count="focusedAnalytics.total"
      :timeline="focusedAnalytics.timeline"
      :performance="focusedAnalytics.performance"
      :pending-days="focusedAnalytics.pending_days"
    />
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import type { RouteLocationRaw } from 'vue-router'
import type { ThemeName } from '@/app/services/theme'
import type { DashboardAnalytics, CompDocDashboardSummary } from '../models/compdocDashboard'
import type { TimelineDisplay } from '../composables/dashboardSettings'
import type { CardCapture } from '../models/dashboardPng'
import {
  createCatChartRows,
  createStatusChartRows
} from '@/features/compliance/api/compdocChartData'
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
  themeName: ThemeName
  capture?: CardCapture
  focusedAnalytics: DashboardAnalytics
  summary: CompDocDashboardSummary
  showSliceLabels?: boolean
  timelineDisplay?: TimelineDisplay
  deliverySliceRoute: (value: string, group?: 'issued' | 'not_issued') => RouteLocationRaw
  catSliceRoute: (value: string) => RouteLocationRaw
}>()
const themeVars = useThemeVars()
const catRows = computed(() => {
  const colors = themeVars.value
  return createCatChartRows(
    props.focusedAnalytics.cat_counts ?? {},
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
  const analytics = props.focusedAnalytics
  return (['issued', 'not_issued'] as const).map((key) => {
    const group = analytics.publication[key]
    const options =
      key === 'issued'
        ? props.summary.statuses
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
    props.focusedAnalytics.unissued_moc_counts ?? {},
    [],
    themeVars.value.textColor3
  ).map((row) => ({ ...row, label: row.value ? `MoC ${row.value}` : row.label }))
)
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

@container certification-dashboard (min-width: 960px) {
  .dashboard-grid {
    grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
  }
}

.dashboard-grid.capturing {
  display: block;
  margin: 0;
}

/* Live cards blend a translucent gradient into the surrounding dashboard. */
.dashboard-grid.capturing :deep(.n-card) {
  background-color: v-bind('themeVars.cardColor');
}
</style>
