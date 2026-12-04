<template>
  <div>
    <n-card class="chart-card burndown-card" :bordered="false">
      <template #header>
        <div>
          <div class="card-title">Schedule and delivery burndown</div>
          <n-text depth="3" class="card-subtitle">Remaining documents over time</n-text>
        </div>
      </template>
      <div class="timeline-surface">
        <Line v-if="hasTimeline" :data="chartData" :options="chartOptions" />
        <n-empty v-else description="No schedule or delivery events" size="small" />
      </div>
    </n-card>

    <slot name="distributions" />

    <div class="timeline-stack">
      <n-card class="metric-card" title="Flow performance" :bordered="false">
        <div v-for="item in metrics" :key="item.key" class="metric">
          <n-flex justify="space-between" align="center">
            <span>{{ item.label }}</span>
            <strong>{{ item.value.percentage }}%</strong>
          </n-flex>
          <n-progress
            type="line"
            :percentage="item.value.percentage"
            :show-indicator="false"
            :height="10"
            :border-radius="8"
            :color="item.color"
            :rail-color="themeVars.railColor"
          />
          <n-text depth="3" class="metric-caption">
            {{ item.value.filled }} of {{ documentCount }} documents
            <template v-if="item.key === 'scheduled'"> · Current target due by today</template>
            <template v-else-if="item.key === 'actual'"> · Delivery date recorded</template>
          </n-text>
        </div>
      </n-card>

      <n-card v-if="SHOW_PENDING_DAYS" class="chart-card" :bordered="false">
        <template #header>
          <div>
            <div class="card-title">Accumulated pending days</div>
            <n-text depth="3" class="card-subtitle">Time spent in each workflow ownership</n-text>
          </div>
        </template>
        <div class="pending-surface">
          <Bar :data="pendingChartData" :options="pendingChartOptions" />
        </div>
      </n-card>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import { Bar, Line } from 'vue-chartjs'
import type {
  DashboardMetric,
  DashboardTimeline
} from '@/features/compliance/models/compdocDashboard'
import type { ThemeName } from '@/app/services/theme'
import {
  createPendingChartData,
  createTimelineChartData
} from '@/features/compliance/api/compdocChartData'
import { ensureCompdocChartsRegistered } from '@/features/compliance/api/compdocChartTheme'
import {
  createPendingChartOptions,
  createTimelineChartOptions
} from '@/features/compliance/api/compdocChartAxisOptions'

// #126: temporarily hidden; retain the chart, helpers and pending_days API for restoration.
const SHOW_PENDING_DAYS = false

const props = defineProps<{
  themeName: ThemeName
  documentCount: number
  timeline: DashboardTimeline
  performance: Record<'scheduled' | 'actual' | 'approved', DashboardMetric>
  pendingDays: Record<'authority' | 'ubm' | 'aw', number>
}>()

ensureCompdocChartsRegistered()
const themeVars = useThemeVars()
const hasTimeline = computed(
  () =>
    props.timeline.scheduled.length > 0 ||
    Boolean(props.timeline.revised_scheduled?.length) ||
    props.timeline.actual.length > 1 ||
    props.timeline.last_actual !== null
)
const chartData = computed(() =>
  createTimelineChartData(props.timeline, props.documentCount, {
    scheduled: themeVars.value.textColor3,
    actual: themeVars.value.infoColor,
    revised: themeVars.value.warningColor
  })
)
const chartOptions = computed(() =>
  createTimelineChartOptions(props.themeName, props.timeline.today[0]?.x, props.documentCount)
)
const pendingChartData = computed(() => createPendingChartData(props.pendingDays))
const pendingChartOptions = computed(() => createPendingChartOptions(props.themeName))
const metrics = computed(() => [
  {
    key: 'scheduled',
    label: 'Scheduled',
    value: props.performance.scheduled,
    color: themeVars.value.textColor3
  },
  {
    key: 'actual',
    label: 'Issued',
    value: props.performance.actual,
    color: themeVars.value.infoColor
  },
  {
    key: 'approved',
    label: 'Authority approved',
    value: props.performance.approved,
    color: themeVars.value.successColor
  }
])
</script>

<style scoped>
.burndown-card {
  grid-column: 1 / -1;
}

.timeline-stack {
  display: grid;
  gap: 16px;
  min-width: 0;
}

.chart-card,
.metric-card {
  min-width: 0;
  background: linear-gradient(145deg, rgba(37, 99, 235, 0.04), transparent 44%);
}

.card-title {
  font-size: 16px;
  font-weight: 650;
}

.card-subtitle,
.metric-caption {
  font-size: 12px;
}

.timeline-surface {
  position: relative;
  height: 390px;
  min-width: 0;
}

.pending-surface {
  position: relative;
  height: 190px;
  min-width: 0;
}

.metric + .metric {
  margin-top: 16px;
}

.metric-caption {
  display: block;
  margin-top: 3px;
}
</style>
