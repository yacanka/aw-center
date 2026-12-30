<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { Line, type ChartComponentRef } from 'vue-chartjs'
import type { ChartData, ChartOptions, Plugin } from 'chart.js'
import { ArrowReset20Regular, ZoomIn20Regular, ZoomOut20Regular } from '@vicons/fluent'
import { errorText as t } from '@/shared/api/errorLanguage'
import { formatTurkishDate } from '@/shared/utils/time'
import { chartDay } from '../api/compdocChartData'
import { dayIso, moveWindow, timelineWidth, type DayRange } from '../models/burndownCalendar'

const props = defineProps<{
  data: ChartData<'line'>
  options: ChartOptions<'line'>
  contrast: Plugin<'line'>
  bounds: DayRange & { labels: number[] }
}>()

const line = useTemplateRef<ChartComponentRef<'line'>>('line')
const viewport = useTemplateRef<HTMLDivElement>('viewport')
const drag = ref<{ id: number; x: number; start: number; scroll: number; width: number }>()
const selection = ref<DayRange>()
const range = computed(() => selection.value ?? props.bounds)
const span = computed(() => range.value.end - range.value.start)
const min = computed(() => chartDay(dayIso(range.value.start)))
const max = computed(() => chartDay(dayIso(range.value.end)))
const visibleTicks = computed(() =>
  props.bounds.labels.filter((x) => x >= min.value && x <= max.value)
)
const detailData = computed(() => {
  // A zoom window can fall entirely between two monthly ticks.
  if (selection.value && props.bounds.labels.length && !visibleTicks.value.length) {
    return { ...props.data, labels: [min.value, max.value] }
  }
  return props.data
})
const detailOptions = computed<ChartOptions<'line'>>(() => {
  if (!selection.value) return props.options
  return {
    ...props.options,
    scales: {
      ...props.options.scales,
      x: { ...props.options.scales?.x, min: min.value, max: max.value }
    }
  }
})

function zoom(factor: number, anchor = 0.5) {
  const width = Math.max(1, Math.round(span.value * factor))
  if (width >= props.bounds.end - props.bounds.start) {
    selection.value = undefined
    return
  }
  const left = range.value.start + (span.value - width) * anchor
  selection.value = moveWindow(props.bounds, left, width)
}

function pan(event: KeyboardEvent, direction: number) {
  if (!selection.value || drag.value) return
  event.preventDefault()
  const step = Math.max(1, Math.round(span.value / 2))
  selection.value = moveWindow(props.bounds, range.value.start + direction * step, span.value)
}

function beginDrag(event: PointerEvent) {
  const area = line.value?.chart?.chartArea
  const view = viewport.value
  if (!area || !view || !event.isPrimary || event.button !== 0) return
  if (!selection.value && view.scrollWidth <= view.clientWidth) return
  if (event.offsetY < area.top || event.offsetY > area.bottom) return
  view.setPointerCapture(event.pointerId)
  drag.value = {
    id: event.pointerId,
    x: event.clientX,
    start: range.value.start,
    scroll: view.scrollLeft,
    width: area.width
  }
}

function moveDrag(event: PointerEvent) {
  const origin = drag.value
  const view = viewport.value
  if (!origin || origin.id !== event.pointerId || !view) return
  // On narrow screens scroll the visible canvas before moving the date window.
  const offset = origin.scroll + origin.x - event.clientX
  view.scrollLeft = offset
  if (!selection.value) return
  const days = Math.round(((offset - view.scrollLeft) * span.value) / origin.width)
  const next = moveWindow(props.bounds, origin.start + days, span.value)
  if (next.start !== range.value.start) selection.value = next
}

function endDrag(event: PointerEvent) {
  if (drag.value?.id === event.pointerId) drag.value = undefined
}

function onWheel(event: WheelEvent) {
  const area = line.value?.chart?.chartArea
  if (
    !area ||
    drag.value ||
    event.ctrlKey ||
    !event.deltaY ||
    event.offsetX < area.left ||
    event.offsetX > area.right
  )
    return
  event.preventDefault()
  zoom(event.deltaY < 0 ? 0.5 : 2, (event.offsetX - area.left) / area.width)
}

const actions = computed(() => [
  {
    label: t('Zoom out', 'Uzaklaştır'),
    icon: ZoomOut20Regular,
    disabled: !selection.value,
    run: () => zoom(2)
  },
  {
    label: t('Zoom in', 'Yakınlaştır'),
    icon: ZoomIn20Regular,
    disabled: span.value <= 1,
    run: () => zoom(0.5)
  },
  {
    label: t('Reset zoom', 'Sıfırla'),
    icon: ArrowReset20Regular,
    disabled: !selection.value,
    run: () => {
      selection.value = undefined
    }
  }
])
</script>

<template>
  <n-flex align="center" justify="space-between" :size="8">
    <n-text strong aria-live="polite" class="date-range">
      {{ formatTurkishDate(dayIso(range.start)) }} – {{ formatTurkishDate(dayIso(range.end)) }}
    </n-text>
    <n-flex align="center" :size="6">
      <n-button
        v-for="action in actions"
        :key="action.label"
        :title="action.label"
        :aria-label="action.label"
        :disabled="action.disabled"
        secondary
        size="small"
        @click="action.run"
      >
        <template #icon><n-icon :component="action.icon" /></template>
      </n-button>
    </n-flex>
  </n-flex>
  <div
    ref="viewport"
    class="detail-scroll"
    :class="{ zoomed: selection, dragging: drag }"
    tabindex="0"
    role="group"
    :aria-label="
      t('Drag or use the arrow keys to pan', 'Sürükleyerek veya yön tuşlarıyla tarihleri kaydırın')
    "
    @keydown.left="pan($event, -1)"
    @keydown.right="pan($event, 1)"
    @pointerdown="beginDrag"
    @pointermove="moveDrag"
    @pointerup="endDrag"
    @pointercancel="endDrag"
    @lostpointercapture="endDrag"
  >
    <div
      class="detail-plot"
      :style="{ minWidth: timelineWidth(visibleTicks.length) }"
      @wheel="onWheel"
    >
      <Line
        ref="line"
        :data="detailData"
        :options="detailOptions"
        :plugins="[contrast]"
        update-mode="none"
      />
    </div>
  </div>
</template>

<style scoped>
.detail-scroll {
  overflow-x: auto;
  margin-top: 12px;
}
.detail-scroll.zoomed {
  cursor: grab;
  touch-action: pan-y pinch-zoom;
}
.detail-scroll.dragging {
  cursor: grabbing;
  user-select: none;
}
.detail-plot {
  position: relative;
  height: max(300px, calc(100dvh - 240px));
}
</style>
