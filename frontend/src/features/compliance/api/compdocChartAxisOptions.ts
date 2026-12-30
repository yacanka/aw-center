import type { ChartOptions, Scale } from 'chart.js'
import type { MonthInterval } from '../composables/dashboardSettings'
import { formatTurkishDate } from '@/shared/utils/time'
import { color as chartColor } from 'chart.js/helpers'
import type { ThemeName } from '@/app/services/theme'
import {
  chartDay,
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
  showTodayDate?: boolean
  tc?: Milestone
  stc?: Milestone
}

/** Return readable time-axis options for stepped planned/actual burndown lines. */
export function createTimelineChartOptions(
  theme: ThemeName,
  today: string | undefined,
  documentCount: number,
  comparison?: RevisedScheduleComparison & { color: string },
  options: TimelineOptions = {}
): ChartOptions<'line'> {
  const colors = getCompdocChartColors(theme)
  const day = today && toIsoDate(today)
  const marker = day ? { timestamp: chartDay(day), date: day } : undefined
  return {
    responsive: true,
    maintainAspectRatio: false,
    locale: 'tr-TR',
    color: colors.text,
    interaction: { mode: 'index', intersect: false, axis: 'x' },
    animation: { duration: 450 },
    plugins: timelinePlugins(colors, marker, options, comparison),
    scales: timelineScales(colors, documentCount, options, marker?.timestamp)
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
  today: { timestamp: number; date: string } | undefined,
  options: TimelineOptions,
  comparison?: RevisedScheduleComparison & { color: string }
) {
  return {
    legend: { position: 'top' as const, align: 'end' as const, labels: legendLabels() },
    tooltip: { backgroundColor: colors.tooltip, padding: 12 },
    annotation: today ? timelineAnnotations(today, options, colors, comparison) : undefined
  }
}

function timelineScales(
  colors: ChartColors,
  documentCount: number,
  options: TimelineOptions,
  today?: number
) {
  return {
    x: timeScale(colors, options, today),
    y: remainingScale(colors, documentCount)
  }
}

function timeScale(colors: ChartColors, options: TimelineOptions, today?: number) {
  const interval = options.monthInterval
  const labelSpace = options.showTodayDate ? 48 : 32
  return {
    type: 'time' as const,
    // The annotation plugin clamps labels against the plot edges. Reserve space
    // on the time axis so Today stays centered on the last Actual point.
    afterDataLimits(scale: Scale) {
      // Never pull an off-screen date back into a zoomed window.
      if (today === undefined || today < scale.min || today > scale.max || scale.max <= scale.min)
        return
      const margin =
        ((scale.max - scale.min) * labelSpace) / Math.max(scale.width - 2 * labelSpace, 64)
      scale.min = Math.min(scale.min, today - margin)
      scale.max = Math.max(scale.max, today + margin)
    },
    bounds: 'data' as const,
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
      // Chart.js skips ticks for source 'auto' even with autoSkip disabled.
      source: interval ? ('labels' as const) : ('auto' as const),
      autoSkip: !interval,
      autoSkipPadding: 16,
      maxRotation: interval ? 90 : 0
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
    xMin: chartDay(target.date),
    xMax: chartDay(target.date),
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
  today: { timestamp: number; date: string },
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
        xMin: today.timestamp,
        xMax: today.timestamp,
        borderColor: '#ef4444',
        borderWidth: 2,
        borderDash: [5, 5],
        label: todayLabel(options.showTodayDate ? formatTurkishDate(today.date) : undefined)
      }
    }
  }
}

function revisedScheduleGap(comparison: RevisedScheduleComparison & { color: string }) {
  const { days, todayDate, targetDate, remaining, color } = comparison
  return {
    type: 'line' as const,
    xMin: chartDay(days > 0 ? targetDate : todayDate),
    xMax: chartDay(days > 0 ? todayDate : targetDate),
    yMin: remaining,
    yMax: remaining,
    adjustScaleRange: false,
    borderColor: chartColor(color).alpha(0.4).rgbString(),
    borderWidth: 2,
    borderDash: [4, 3]
  }
}

function todayLabel(date?: string) {
  return {
    display: true,
    content: date ? ['Today', date] : 'Today',
    position: 'start' as const,
    color: '#ffffff',
    backgroundColor: '#ef4444',
    padding: 5
  }
}
