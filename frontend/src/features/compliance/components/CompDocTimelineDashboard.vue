<template>
  <div class="timeline-stack" :class="{ 'timeline-stack--empty': !documentCount && !hasTimeline }">
    <n-card class="chart-card burndown-card" size="small">
      <template #header>
        <n-flex align="center" justify="space-between" :size="[12, 8]">
          <div class="burndown-heading">
            <div>Schedule and delivery burndown</div>
            <n-text depth="3" class="card-subtitle">Remaining documents over time</n-text>
          </div>
          <div v-if="remaining" class="remaining-today" role="group" aria-label="Remaining today">
            <n-text depth="3">Remaining today</n-text>
            <n-flex align="center" :size="[14, 4]">
              <span
                >Planned <strong>{{ remaining.planned }}</strong></span
              >
              <span v-if="remaining.revised !== null"
                >Revised <strong>{{ remaining.revised }}</strong></span
              >
              <span
                >Actual <strong>{{ remaining.actual }}</strong></span
              >
            </n-flex>
          </div>
        </n-flex>
      </template>
      <n-flex v-if="scheduleComparison" align="center" :size="[8, 4]" class="schedule-comparison">
        <n-tag size="small" :type="comparisonType">{{ comparisonLabel }}</n-tag>
        <n-text depth="3" class="card-subtitle">
          Revised plan · {{ formatTurkishDate(scheduleComparison.targetDate) }}
        </n-text>
      </n-flex>
      <n-text
        v-else-if="timeline.revised_scheduled?.length"
        tag="div"
        depth="3"
        class="schedule-comparison card-subtitle"
      >
        No matching revised target date
      </n-text>
      <n-flex v-if="tc || stc" class="schedule-comparison" :size="[8, 4]">
        <n-tag v-if="tc" size="small" type="success">TC · {{ formatTurkishDate(tc.date) }}</n-tag>
        <n-tag v-if="stc" size="small" type="info">STC · {{ formatTurkishDate(stc.date) }}</n-tag>
      </n-flex>
      <div v-if="hasTimeline" class="timeline-surface">
        <!-- Panel changes can replace a horizontal annotation with Today at the same index. -->
        <Line
          :data="chartData"
          :options="chartOptions"
          :plugins="[plannedContrast]"
          update-mode="none"
        />
      </div>
      <CertificationEmptyState v-else description="No schedule or delivery events" />
    </n-card>

    <n-card class="metric-card" size="small" title="Document release status">
      <CertificationEmptyState v-if="!documentCount" description="No document release data" />
      <template v-else>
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
            :color="releaseColors.filled"
            :rail-color="releaseColors.missing"
          />
          <n-text depth="3" class="metric-caption">
            {{ item.value.filled }} of {{ documentCount }} documents
            <template v-if="item.key === 'planned'"> · Current target due by today</template>
            <template v-else-if="item.key === 'actual'"> · Delivery date recorded</template>
          </n-text>
        </div>
      </template>
    </n-card>

    <n-card v-if="SHOW_PENDING_DAYS" class="chart-card" size="small">
      <template #header>
        <div>
          <div>Accumulated pending days</div>
          <n-text depth="3" class="card-subtitle">Time spent in each workflow stage</n-text>
        </div>
      </template>
      <div class="pending-surface">
        <Bar :data="pendingChartData" :options="pendingChartOptions" />
      </div>
    </n-card>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import { Bar, Line } from 'vue-chartjs'
import type { Plugin } from 'chart.js'
import CertificationEmptyState from './CertificationEmptyState.vue'
import type {
  CertificationTargets,
  DashboardMetric,
  DashboardTimeline
} from '@/features/compliance/models/compdocDashboard'
import type { TimelineDisplay } from '../composables/dashboardSettings'
import type { ThemeName } from '@/app/services/theme'
import {
  compareRevisedSchedule,
  remainingToday,
  releaseColors,
  createPendingChartData,
  createTimelineChartData
} from '@/features/compliance/api/compdocChartData'
import { ensureCompdocChartsRegistered } from '@/features/compliance/api/compdocChartTheme'
import {
  createPendingChartOptions,
  createTimelineChartOptions
} from '@/features/compliance/api/compdocChartAxisOptions'
import { formatTurkishDate } from '@/shared/utils/time'

// #126: temporarily hidden; retain the chart, helpers and pending_days API for restoration.
const SHOW_PENDING_DAYS = false

const props = defineProps<{
  capture?: number
  themeName: ThemeName
  display?: TimelineDisplay
  targets?: CertificationTargets
  documentCount: number
  timeline: DashboardTimeline
  performance: Record<'scheduled' | 'actual' | 'approved', DashboardMetric>
  pendingDays: Record<'authority' | 'ubm' | 'aw', number>
}>()

ensureCompdocChartsRegistered()
const themeVars = useThemeVars()
const remaining = computed(() =>
  props.display?.showRemaining === false
    ? null
    : remainingToday(props.timeline, props.documentCount)
)
const tc = computed(() =>
  props.targets?.tc_date && props.display?.showTc !== false
    ? {
        date: props.targets.tc_date,
        color: themeVars.value.successColor,
        surface: themeVars.value.cardColor
      }
    : undefined
)
const stc = computed(() =>
  props.targets?.stc_date && props.display?.showStc !== false
    ? {
        date: props.targets.stc_date,
        color: themeVars.value.infoColor,
        surface: themeVars.value.cardColor
      }
    : undefined
)
const hasTimeline = computed(
  () =>
    Boolean(tc.value || stc.value) ||
    props.timeline.scheduled.length > 0 ||
    Boolean(props.timeline.revised_scheduled?.length) ||
    props.timeline.actual.length > 1 ||
    props.timeline.last_actual !== null
)
// Keep the original plan black while separating its dashes from dark chart surfaces.
const plannedContrast: Plugin<'line'> = {
  id: 'plannedContrast',
  beforeDatasetDraw({ ctx }, { index }) {
    if (index !== 0 || props.themeName !== 'dark') return
    ctx.save()
    ctx.shadowColor = themeVars.value.textColor1
    ctx.shadowBlur = 3
  },
  afterDatasetDraw({ ctx }, { index }) {
    if (index === 0 && props.themeName === 'dark') ctx.restore()
  }
}
const chartData = computed(() => createTimelineChartData(props.timeline, props.documentCount))
const scheduleComparison = computed(() =>
  compareRevisedSchedule(props.timeline, props.documentCount)
)
const comparisonType = computed(() =>
  !scheduleComparison.value?.days
    ? 'default'
    : scheduleComparison.value.days > 0
      ? 'error'
      : 'success'
)
const comparisonLabel = computed(() => {
  const days = scheduleComparison.value?.days
  if (!days) return '0 days late'
  const count = Math.abs(days)
  return `${count} ${count === 1 ? 'day' : 'days'} ${days > 0 ? 'late' : 'ahead'}`
})
const chartOptions = computed(() => {
  const comparison = scheduleComparison.value
  const options = createTimelineChartOptions(
    props.themeName,
    props.timeline.today[0]?.x,
    props.documentCount,
    comparison
      ? {
          ...comparison,
          color: comparison.days > 0 ? themeVars.value.errorColor : themeVars.value.successColor
        }
      : undefined,
    { tc: tc.value, stc: stc.value, monthInterval: props.display?.monthInterval }
  )
  if (props.capture) {
    options.devicePixelRatio = props.capture
    options.animation = false
    options.events = []
  }
  return options
})
const pendingChartData = computed(() => createPendingChartData(props.pendingDays))
const pendingChartOptions = computed(() => createPendingChartOptions(props.themeName))
const metrics = computed(() => [
  {
    key: 'planned',
    label: 'Planned',
    value: props.performance.scheduled
  },
  {
    key: 'actual',
    label: 'Actual',
    value: props.performance.actual
  },
  {
    key: 'approved',
    label: 'Authority approved',
    value: props.performance.approved
  }
])
</script>

<style scoped>
.timeline-stack {
  display: grid;
  grid-template-rows: 1fr auto;
  gap: 16px;
  min-width: 0;
}
.timeline-stack--empty {
  grid-template-rows: auto auto;
  align-content: start;
}

.chart-card,
.metric-card {
  min-width: 0;
}

.card-subtitle,
.metric-caption {
  font-size: v-bind('themeVars.fontSizeSmall');
}

.burndown-heading {
  flex: 1 1 154px;
}
.remaining-today {
  margin-inline-start: auto;
  padding: 6px 12px;
  text-align: center;
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: v-bind('themeVars.borderRadius');
  font-size: 12px;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
}
.remaining-today strong {
  display: block;
  color: v-bind('themeVars.textColor1');
  font-size: 16px;
  line-height: 1.25;
}

.schedule-comparison {
  margin-bottom: 8px;
}

.burndown-card :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
}

.timeline-surface {
  position: relative;
  flex: 1 0 390px;
  min-height: 390px;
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
