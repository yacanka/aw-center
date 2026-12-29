<template>
  <n-card class="dashboard-card" size="small">
    <template #header>
      <n-flex align="center" justify="space-between">
        <div>
          <div>{{ title }}</div>
          <n-text depth="3" class="card-subtitle">{{ subtitle }}</n-text>
        </div>
        <slot name="filter" />
      </n-flex>
    </template>
    <CertificationEmptyState v-if="!total" :description="emptyDescription" />
    <div
      v-if="
        total || displayGroups.some((group) => group.rows.length) || $slots['distribution-extra']
      "
      class="status-layout"
      :class="{ 'status-layout--empty': !total }"
    >
      <div
        v-if="total"
        class="chart-stage"
        :style="layout && { paddingTop: layout.above + 'px', paddingBottom: layout.below + 'px' }"
      >
        <div class="chart-surface">
          <Doughnut
            :data="chartData"
            :options="chartOptions"
            :plugins="[centerTextPlugin, labelPlugin]"
          />
        </div>
        <svg v-if="layout" class="slice-labels" aria-hidden="true" :style="{ font: labelFont }">
          <g :transform="`translate(0 ${layout.above})`">
            <g
              v-for="(item, index) in layout.labels"
              :key="index"
              class="slice-label"
              :visibility="underTooltip(item) ? 'hidden' : 'visible'"
            >
              <polyline
                v-if="item.line"
                :points="item.line"
                fill="none"
                :stroke="themeVars.textColor2"
              />
              <rect
                v-else
                :x="item.x - item.width / 2"
                :y="item.y - labelHeight / 2"
                :width="item.width"
                :height="labelHeight"
                rx="4"
                :fill="themeVars.cardColor"
              />
              <text
                :x="item.x"
                :y="item.y"
                dominant-baseline="central"
                text-anchor="middle"
                :fill="themeVars.textColor1"
              >
                {{ item.text }}
              </text>
            </g>
          </g>
        </svg>
      </div>
      <div class="status-list">
        <section
          v-for="group in displayGroups"
          :key="group.label"
          :class="{ 'publication-group': Boolean(groups) }"
        >
          <h3 v-if="groups" class="group-heading">
            <span>{{ group.label }}</span
            ><strong>{{ group.total }}</strong>
          </h3>
          <div v-for="item in group.rows" :key="item.value" class="status-row">
            <span class="status-dot" :style="{ background: item.color }" />
            <RouterLink
              v-if="item.to"
              :to="item.to"
              class="status-label status-link"
              :title="item.label"
            >
              <span class="status-label">{{ item.label }}</span>
              <ChevronRight20Regular class="status-chevron" aria-hidden="true" />
            </RouterLink>
            <span v-else class="status-label">{{ item.label }}</span>
            <strong>{{ item.count }}</strong>
            <n-text depth="3">{{ item.percentage }}%</n-text>
            <n-text v-if="groups" class="status-holder" depth="3">{{
              workflowHolder(item.value)
            }}</n-text>
            <span class="status-rail">
              <span
                class="status-fill"
                :style="{ width: `${item.percentage}%`, background: item.color }"
              />
            </span>
          </div>
          <n-text v-if="groups && !group.rows.length" depth="3">No documents</n-text>
        </section>
        <slot name="distribution-extra" />
      </div>
    </div>
  </n-card>
</template>

<script setup lang="ts">
import { workflowHolder } from '../api/compdocStatus'
import CertificationEmptyState from './CertificationEmptyState.vue'
import { ChevronRight20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { CompdocOption } from '@/features/compliance/api/compdocCatalog'
import { computed, shallowRef } from 'vue'
import { useRouter, type RouteLocationRaw } from 'vue-router'
import type { ArcElement, ChartOptions, Plugin } from 'chart.js'
import { labelHeight, layoutSliceLabels, type SliceLabel } from '../models/sliceLabels'
import { Doughnut } from 'vue-chartjs'
import type { ThemeName } from '@/app/services/theme'
import {
  createStatusChartData,
  createStatusChartRows,
  type StatusChartRow
} from '@/features/compliance/api/compdocChartData'
import {
  centerTextPlugin,
  createStatusChartOptions,
  ensureCompdocChartsRegistered
} from '@/features/compliance/api/compdocChartTheme'

const props = withDefaults(
  defineProps<{
    themeName: ThemeName
    scale?: number
    showSliceLabels?: boolean
    counts: Record<string, number>
    statuses?: CompdocOption[]
    rows?: StatusChartRow[]
    groups?: Array<{
      key?: 'issued' | 'not_issued'
      label: string
      total: number
      rows: StatusChartRow[]
    }>
    sliceRoute?: (value: string, group?: 'issued' | 'not_issued') => RouteLocationRaw
    title?: string
    subtitle?: string
    emptyDescription?: string
  }>(),
  {
    title: 'Document status',
    subtitle: 'Current workflow distribution',
    emptyDescription: 'No status data'
  }
)

ensureCompdocChartsRegistered()
const router = useRouter()
const themeVars = useThemeVars()
const displayGroups = computed(() => {
  const groups = props.groups ?? [
    {
      label: '',
      total: 0,
      rows:
        props.rows ??
        createStatusChartRows(props.counts, props.statuses, themeVars.value.textColor3)
    }
  ]
  return groups.map((group) => ({
    ...group,
    rows: group.rows
      .filter((row) => row.count > 0)
      .map((row) => ({
        ...row,
        to: props.sliceRoute?.(row.value, 'key' in group ? group.key : undefined)
      }))
  }))
})
const statusRows = computed(() =>
  displayGroups.value.flatMap((group) =>
    group.rows.map((row) =>
      props.groups ? { ...row, label: `${group.label}: ${row.label}` } : row
    )
  )
)
const total = computed(() => statusRows.value.reduce((sum, row) => sum + row.count, 0))
const chartData = computed(() => createStatusChartData(statusRows.value))
const labelFont = computed(() => `600 12px ${themeVars.value.fontFamily}`)
const geometry = shallowRef<ReturnType<typeof layoutSliceLabels>>()
const layout = computed(() => (props.showSliceLabels && total.value ? geometry.value : undefined))
const tooltip = shallowRef<{ x: number; y: number; width: number; height: number }>()

function underTooltip(item: SliceLabel) {
  const box = tooltip.value
  return (
    box &&
    item.x + item.width / 2 > box.x &&
    item.x - item.width / 2 < box.x + box.width &&
    item.y + labelHeight / 2 > box.y &&
    item.y - labelHeight / 2 < box.y + box.height
  )
}

const labelPlugin: Plugin<'doughnut'> = {
  id: 'dashboardSliceLabels',
  afterRender(chart) {
    if (!props.showSliceLabels) return
    const { ctx, width, height } = chart
    ctx.save()
    ctx.font = labelFont.value
    geometry.value = layoutSliceLabels(
      chart.getDatasetMeta(0).data as ArcElement[],
      chart.data.datasets[0].data,
      width,
      height,
      (text) => ctx.measureText(text).width
    )
    ctx.restore()
  },
  afterDraw(chart) {
    if (!props.showSliceLabels) return
    const box = chart.tooltip
    tooltip.value = box?.opacity
      ? { x: box.x, y: box.y, width: box.width, height: box.height }
      : undefined
  },
  afterDestroy() {
    geometry.value = undefined
    tooltip.value = undefined
  }
}
const chartOptions = computed<ChartOptions<'doughnut'>>(() => {
  const options = createStatusChartOptions(props.themeName)
  if (props.scale) {
    options.devicePixelRatio = props.scale
    options.animation = false
    options.events = []
  }
  if (props.showSliceLabels) options.animation = false
  if (!props.sliceRoute) return options
  return {
    ...options,
    onClick: (_event, [element]) => {
      if (element?.datasetIndex !== 0) return
      const to = statusRows.value[element.index]?.to
      if (to) void router.push(to)
    },
    onHover: (_event, elements, chart) => {
      chart.canvas.style.cursor = elements.length ? 'pointer' : ''
    }
  }
})
</script>

<style scoped>
.dashboard-card {
  width: 100%;
  min-width: 0;
}

.card-subtitle {
  font-size: v-bind('themeVars.fontSizeSmall');
}

.status-layout {
  display: grid;
  grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr);
  gap: 24px;
  align-items: center;
}
.status-layout--empty {
  grid-template-columns: minmax(0, 1fr);
}

.chart-stage {
  position: relative;
  min-width: 0;
}

.slice-labels {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.chart-surface {
  position: relative;
  height: 310px;
  min-width: 0;
}

.status-list {
  display: grid;
  gap: 10px;
  min-width: 0;
}

.group-heading {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 12px;
  font-size: 15px;
  color: v-bind('themeVars.textColor1');
}

.status-row + .status-row {
  margin-top: 10px;
}

.status-row {
  display: grid;
  grid-template-columns: 10px minmax(0, 1fr) 34px 42px;
  gap: 8px;
  align-items: center;
}

.status-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  box-shadow: 0 0 0 3px rgba(148, 163, 184, 0.12);
}

.status-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-link {
  display: flex;
  align-items: center;
  gap: 4px;
  min-height: 26px;
  border-radius: 4px;
  color: v-bind('themeVars.textColor1');
  font-weight: 600;
  text-decoration: none;
}

.status-chevron {
  flex: none;
  width: 14px;
  height: 14px;
  color: v-bind('themeVars.textColor3');
}

.status-link:is(:hover, :focus-visible) {
  background: color-mix(in srgb, v-bind('themeVars.primaryColor') 12%, transparent);
}

.status-link:focus-visible {
  outline: 2px solid v-bind('themeVars.primaryColor');
  outline-offset: 2px;
}

.status-holder {
  grid-column: 2 / 5;
  font-size: 12px;
  margin-top: -8px;
}

.status-rail {
  grid-column: 2 / 5;
  height: 3px;
  overflow: hidden;
  background: rgba(148, 163, 184, 0.16);
  border-radius: 999px;
}

.status-fill {
  display: block;
  height: 100%;
  min-width: 2px;
  border-radius: inherit;
  transition: width 300ms ease;
}

@container certification-dashboard (max-width: 720px) {
  .status-layout {
    grid-template-columns: 1fr;
  }
}
</style>
