import type { ChartOptions } from 'chart.js'
import type { MonthInterval } from '../composables/dashboardSettings'
import { formatTurkishDate } from '@/shared/utils/time'
import { color as chartColor } from 'chart.js/helpers'
import type { ThemeName } from '@/app/services/theme'
import {
  toIsoDate,
  type RevisedScheduleComparison
} from '@/features/compliance/api/compdocChartData'
import { getCompdocChartColors } from '@/features/compliance/api/compdocChartTheme'

interface Milestone {
  date: string
  color: string
  surface: string
}

interface TimelineOptions {
  monthInterval?: MonthInterval
  tc?: Milestone
  stc?: Milestone
}

/** Return readable time-axis options for stepped scheduled/actual burndown lines. */
export function createTimelineChartOptions(
  theme: ThemeName,
  today: string | undefined,
  documentCount: number,
  comparison?: RevisedScheduleComparison & { color: string },
  options: TimelineOptions = {}
): ChartOptions<'line'> {
  const colors = getCompdocChartColors(theme)
  return {
    responsive: true,
    maintainAspectRatio: false,
    locale: 'tr-TR',
    color: colors.text,
    interaction: { mode: 'index', intersect: false, axis: 'x' },
    animation: { duration: 450 },
    plugins: timelinePlugins(colors, today, options, comparison),
    scales: timelineScales(colors, documentCount, options.monthInterval)
  }
}

/** Return compact horizontal pending-day bar options. */
export function createPendingChartOptions(theme: ThemeName): ChartOptions<'bar'> {
  const colors = getCompdocChartColors(theme)
  return {
    responsive: true,
    maintainAspectRatio: false,
    indexAxis: 'y',
    color: colors.text,
    plugins: pendingPlugins(colors),
    scales: pendingScales(colors)
  }
}

type ChartColors = ReturnType<typeof getCompdocChartColors>

function timelinePlugins(
  colors: ChartColors,
  today: string | undefined,
  options: TimelineOptions,
  comparison?: RevisedScheduleComparison & { color: string }
) {
  const annotationDate = today ? toIsoDate(today) : null
  return {
    legend: { position: 'top' as const, align: 'end' as const, labels: legendLabels() },
    tooltip: { backgroundColor: colors.tooltip, padding: 12 },
    annotation: annotationDate
      ? timelineAnnotations(annotationDate, options, colors, comparison)
      : undefined
  }
}

function timelineScales(colors: ChartColors, documentCount: number, interval?: MonthInterval) {
  return {
    x: timeScale(colors, interval),
    y: remainingScale(colors, documentCount)
  }
}

function timeScale(colors: ChartColors, interval: MonthInterval = 0) {
  return {
    type: 'time' as const,
    bounds: interval ? ('ticks' as const) : ('data' as const),
    time: {
      unit: interval ? ('month' as const) : (false as const),
      minUnit: 'day' as const,
      tooltipFormat: 'dd.MM.yyyy',
      displayFormats: {
        day: 'dd.MM.yyyy',
        week: 'dd.MM.yyyy',
        month: 'dd.MM.yyyy',
        quarter: 'dd.MM.yyyy',
        year: 'dd.MM.yyyy'
      }
    },
    grid: { display: false },
    ticks: {
      color: colors.muted,
      stepSize: interval || 1,
      autoSkip: true,
      autoSkipPadding: 16,
      maxRotation: 0
    },
    border: { color: colors.grid }
  }
}

function remainingScale(colors: ChartColors, documentCount: number) {
  return {
    beginAtZero: true,
    suggestedMax: Math.max(documentCount, 1),
    ticks: { color: colors.muted, precision: 0 },
    grid: { color: colors.grid },
    border: { display: false },
    title: { display: true, text: 'Remaining documents', color: colors.muted }
  }
}

function pendingPlugins(colors: ChartColors) {
  return {
    legend: { display: false },
    tooltip: { backgroundColor: colors.tooltip, padding: 12 }
  }
}

function pendingScales(colors: ChartColors) {
  return {
    x: {
      beginAtZero: true,
      ticks: { color: colors.muted, precision: 0 },
      grid: { color: colors.grid },
      border: { display: false },
      title: { display: true, text: 'Days', color: colors.muted }
    },
    y: { grid: { display: false }, ticks: { color: colors.text }, border: { display: false } }
  }
}

function legendLabels() {
  return { usePointStyle: true, boxWidth: 8 }
}

function milestone(name: 'TC' | 'STC', target: Milestone, colors: ChartColors) {
  return {
    type: 'line' as const,
    xMin: target.date,
    xMax: target.date,
    borderColor: target.color,
    borderWidth: 2,
    borderDash: name === 'TC' ? [8, 4] : [2, 4],
    label: {
      display: true,
      content: name + ' · ' + formatTurkishDate(target.date),
      backgroundColor: target.surface,
      borderColor: target.color,
      borderWidth: 1,
      color: colors.text,
      position: name === 'TC' ? ('center' as const) : ('end' as const),
      padding: 5
    }
  }
}

function timelineAnnotations(
  date: string,
  options: TimelineOptions,
  colors: ChartColors,
  comparison?: RevisedScheduleComparison & { color: string }
) {
  return {
    annotations: {
      ...(options.tc && { tc: milestone('TC', options.tc, colors) }),
      ...(options.stc && { stc: milestone('STC', options.stc, colors) }),
      ...(comparison?.days && { revisedScheduleGap: revisedScheduleGap(comparison) }),
      today: {
        type: 'line' as const,
        xMin: date,
        xMax: date,
        borderColor: '#ef4444',
        borderWidth: 2,
        borderDash: [5, 5],
        label: todayLabel()
      }
    }
  }
}

function revisedScheduleGap(comparison: RevisedScheduleComparison & { color: string }) {
  const { days, todayDate, targetDate, remaining, color } = comparison
  return {
    type: 'line' as const,
    xMin: days > 0 ? targetDate : todayDate,
    xMax: days > 0 ? todayDate : targetDate,
    yMin: remaining,
    yMax: remaining,
    adjustScaleRange: false,
    borderColor: chartColor(color).alpha(0.4).rgbString(),
    borderWidth: 2,
    borderDash: [4, 3]
  }
}

function todayLabel() {
  return {
    display: true,
    content: 'Today',
    position: 'start' as const,
    color: '#ffffff',
    backgroundColor: '#ef4444',
    padding: 5
  }
}
