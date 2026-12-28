<template>
  <div class="timeline-stack">
    <n-card
      v-if="!capture || capture.card === 'burndown'"
      class="chart-card burndown-card"
      :bordered="false"
      :style="capture ? { height: capture.height + 'px' } : undefined"
    >
      <template #header-extra>
        <DashboardPngButton card="burndown" title="Schedule and delivery burndown" />
      </template>
      <template #header>
        <n-flex align="center" justify="space-between" :size="[12, 8]">
          <div class="burndown-heading">
            <div class="card-title">Schedule and delivery burndown</div>
            <n-text depth="3" class="card-subtitle">Remaining documents over time</n-text>
          </div>
          <div v-if="remaining" class="remaining-today" role="group" aria-label="Remaining today">
            <n-text depth="3">Remaining today</n-text>
            <n-flex align="center" :size="[14, 4]">
              <span
                >Initial <strong>{{ remaining.scheduled }}</strong></span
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
      <div class="timeline-surface">
        <Line v-if="hasTimeline" :data="chartData" :options="chartOptions" />
        <n-empty v-else description="No schedule or delivery events" size="small" />
      </div>
    </n-card>

    <n-card
      v-if="!capture || capture.card === 'release'"
      class="metric-card"
      title="Document release status"
      :bordered="false"
    >
      <template #header-extra>
        <DashboardPngButton card="release" title="Document release status" />
      </template>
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
import DashboardPngButton from './DashboardPngButton.vue'
import type { CardCapture } from '../models/dashboardPng'
import { useThemeVars } from 'naive-ui'
import { Bar, Line } from 'vue-chartjs'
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
  capture?: CardCapture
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
const chartData = computed(() =>
  createTimelineChartData(props.timeline, props.documentCount, {
    scheduled: themeVars.value.textColor3,
    actual: themeVars.value.infoColor,
    revised: themeVars.value.warningColor
  })
)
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
    options.devicePixelRatio = props.capture.scale
    options.animation = false
    options.events = []
  }
  return options
})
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
.timeline-stack {
  display: grid;
  grid-template-rows: 1fr auto;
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
