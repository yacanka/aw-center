import { humanizeCompdocStatus } from './compdocWorkspace'
import { statusColors } from './compdocCatalog'
import type { CompdocOption } from './compdocCatalog'
import type { ChartData } from 'chart.js'
import type {
  DashboardPoint,
  DashboardTimeline
} from '@/features/compliance/models/compdocDashboard'

export const STATUS_PRESENTATION = [
  { value: 'to_be_issued', label: 'In Design', color: statusColors['to_be_issued'].color },
  {
    value: 'expected',
    label: humanizeCompdocStatus('expected'),
    color: statusColors['expected'].color
  },
  {
    value: 'missing_target',
    label: 'In Design (date missing)',
    color: statusColors['missing_target'].color
  },
  { value: 'delayed', label: 'Delayed', color: statusColors['delayed'].color },
  { value: 'to_be_updated', label: 'To be Updated', color: statusColors['to_be_updated'].color },
  {
    value: 'airworthiness_review',
    label: 'Aw Review',
    color: statusColors['airworthiness_review'].color
  },
  {
    value: 'to_be_re-submitted',
    label: 'To be Re-Submitted',
    color: statusColors['to_be_re-submitted'].color
  },
  {
    value: 'authority_review',
    label: 'Authority Review',
    color: statusColors['authority_review'].color
  },
  {
    value: 'authority_approved',
    label: 'Authority Approved',
    color: statusColors['authority_approved'].color
  },
  { value: 'unknown', label: 'Unknown', color: statusColors['unknown'].color }
] as const

export interface StatusChartRow {
  value: string
  label: string
  color: string
  count: number
  percentage: number
}

export const releaseColors = { filled: statusColors.authority_approved.color, missing: '#ff0000' }
const catColors = new Map([
  ['1', '#5b9bd5'],
  ['2', '#ed7d31'],
  ['3', '#a5a5a5']
])

/** CAT colors follow the category, even when a filter removes earlier slices. */
export function createCatChartRows(
  counts: Record<string, number>,
  colors: string[],
  neutralColor: string
): StatusChartRow[] {
  return createDistributionRows(counts, colors, neutralColor).map((row) => {
    const category = /^(?:cat[\s_-]*)?([123])$/i.exec(row.value.trim())?.[1]
    return { ...row, color: catColors.get(category ?? '') ?? row.color }
  })
}

/** Common ordering and percentages for CAT and MoC, including unspecified values. */
export function createDistributionRows(
  counts: Record<string, number>,
  colors: string[],
  neutralColor: string
): StatusChartRow[] {
  const total = Object.values(counts).reduce((sum, count) => sum + safeNumber(count), 0)
  return Object.keys(counts)
    .sort((left, right) => {
      if (!left) return 1
      if (!right) return -1
      return left.localeCompare(right, 'en', { numeric: true })
    })
    .map((value, index) => {
      const count = safeNumber(counts[value])
      return {
        value,
        label: value || 'Unspecified',
        color: value ? colors[index % colors.length] || neutralColor : neutralColor,
        count,
        percentage: total ? Math.round((count / total) * 100) : 0
      }
    })
    .filter((row) => row.count > 0)
}

/** Build positive status rows shared by chart arcs and their distribution legend. */
export function createStatusChartRows(
  counts: Record<string, number>,
  options: CompdocOption[] = [],
  neutralColor = 'currentColor'
): StatusChartRow[] {
  const total = Object.values(counts).reduce((sum, value) => sum + safeNumber(value), 0)
  const vocabulary = new Map(options.map((option) => [option.value, option.label]))
  Object.keys(counts).forEach((value) => {
    if (!vocabulary.has(value))
      vocabulary.set(
        value,
        STATUS_PRESENTATION.find((item) => item.value === value)?.label ||
          value.replaceAll('_', ' ')
      )
  })
  return [...vocabulary]
    .filter(([value]) => safeNumber(counts[value]) > 0)
    .map(([value, label]) => {
      const color = statusColors[value]?.color ?? neutralColor
      const defaultLabels: Record<string, string[]> = {
        to_be_issued: ['to be issued', 'in design'],
        airworthiness_review: ['airworthiness review', 'aw review'],
        missing_target: ['target date missing', 'in design (date missing)']
      }
      const displayLabel =
        Object.hasOwn(defaultLabels, value) && defaultLabels[value].includes(label.toLowerCase())
          ? STATUS_PRESENTATION.find((item) => item.value === value)!.label
          : humanizeCompdocStatus(value, label)
      const status = { value, label: displayLabel, color }
      const count = safeNumber(counts[status.value])
      return { ...status, count, percentage: total ? Math.round((count / total) * 100) : 0 }
    })
}

/** Return a zero-safe doughnut dataset without invisible zero-sized arcs. */
export function createStatusChartData(rows: StatusChartRow[]): ChartData<'doughnut'> {
  const visible = rows.filter((row) => row.count > 0)
  return {
    labels: visible.map((row) => row.label),
    datasets: [
      {
        label: 'Documents',
        data: visible.map((row) => row.count),
        backgroundColor: visible.map((row) => row.color),
        borderWidth: 3,
        hoverOffset: 10,
        spacing: 2
      }
    ]
  }
}

/** Align all series to calendar days so tooltips compare the same date. */
export function createTimelineChartData(
  timeline: DashboardTimeline,
  total: number,
  colors = { planned: '#000000', actual: releaseColors.filled, revised: releaseColors.missing }
): ChartData<'line'> {
  const source = [timeline.scheduled, timeline.actual]
  if (timeline.revised_scheduled?.length) source.push(timeline.revised_scheduled)
  const series = dailySeries(source, timeline.today, total)
  const today = timeline.today.flatMap(normalizePoint)[0]?.x
  const datasets = [
    timelineDataset('Planned', series[0], colors.planned, [7, 5]),
    timelineDataset(
      'Actual',
      series[1].filter((point) => today !== undefined && point.x <= today),
      colors.actual
    )
  ]
  if (series[2]) datasets.push(timelineDataset('Revised plan', series[2], colors.revised, [2, 4]))
  return { datasets }
}

/** All counts use the server's Istanbul calendar day for the selected scope. */
export function remainingToday(timeline: DashboardTimeline, total: number) {
  const today = timeline.today[0]
  const date = today && toIsoDate(today.x)
  if (!date) return null
  const planned = (points: DashboardPoint[]) =>
    points.findLast((point) => {
      const day = toIsoDate(point.x)
      return day && day <= date
    })?.y ?? total
  return {
    planned: planned(timeline.scheduled),
    revised: timeline.revised_scheduled?.length ? planned(timeline.revised_scheduled) : null,
    actual: today.y
  }
}

export interface RevisedScheduleComparison {
  todayDate: string
  targetDate: string
  remaining: number
  days: number
}

/** Compare today's remaining count with the date the revised plan reaches that level. */
export function compareRevisedSchedule(
  timeline: DashboardTimeline,
  total: number
): RevisedScheduleComparison | null {
  const today = timeline.today[0]
  if (!today || today.y >= total || !timeline.revised_scheduled?.length) return null
  const todayDate = toIsoDate(today.x)
  if (!todayDate) return null

  const revised = timeline.revised_scheduled
    .flatMap(({ x, y }) => {
      const date = toIsoDate(x)
      return date ? [{ date, y }] : []
    })
    .sort((left, right) => left.date.localeCompare(right.date))
  const reached = revised.find((point) => point.y <= today.y)
  if (!reached) return null

  // When the two series agree today, the current date is a match on the plateau.
  const plannedToday = revised.findLast((point) => point.date <= todayDate)
  const targetDate = plannedToday?.y === today.y ? todayDate : reached.date
  // Date-only ISO values parse at UTC midnight, independent of local DST changes.
  const days = (Date.parse(todayDate) - Date.parse(targetDate)) / 86_400_000
  return Number.isFinite(days) ? { todayDate, targetDate, remaining: today.y, days } : null
}

/** Build the three unchanged pending-day categories as a horizontal bar dataset. */
export function createPendingChartData(
  pendingDays: Record<'authority' | 'ubm' | 'aw', number>
): ChartData<'bar'> {
  return {
    labels: ['Authority', 'UBM', 'Airworthiness'],
    datasets: [
      {
        label: 'Accumulated days',
        data: [pendingDays.authority, pendingDays.ubm, pendingDays.aw].map(safeNumber),
        backgroundColor: ['#3b82f6', '#06b6d4', '#8b5cf6'],
        borderRadius: 8,
        borderSkipped: false,
        barPercentage: 0.62
      }
    ]
  }
}

function timelineDataset(
  label: string,
  points: Array<{ x: number; y: number }>,
  color: string,
  borderDash?: number[]
) {
  return {
    label,
    data: points,
    borderColor: color,
    backgroundColor: color,
    borderWidth: label === 'Actual' ? 3 : 2,
    borderDash,
    // Hold the earlier value until the next event's x coordinate.
    stepped: 'before' as const,
    tension: 0,
    pointRadius: 0,
    pointHoverRadius: 5,
    pointHitRadius: 12,
    fill: false
  }
}

function dailySeries(source: DashboardPoint[][], today: DashboardPoint[], total: number) {
  const normalized = source.map((points) =>
    points.flatMap(normalizePoint).sort((a, b) => a.x - b.x)
  )
  const dates = [
    ...normalized.flat().map((point) => point.x),
    ...today.flatMap(normalizePoint).map((point) => point.x)
  ]
  if (!dates.length) return source.map(() => [])
  const start = new Date(Math.min(...dates))
  start.setDate(start.getDate() - 1)
  const end = Math.max(...dates)
  return normalized.map((points) => {
    const daily: Array<{ x: number; y: number }> = []
    let index = 0
    let remaining = total
    // Calendar increments preserve local midnights across daylight-saving changes.
    for (const day = new Date(start); day.getTime() <= end; day.setDate(day.getDate() + 1)) {
      while (index < points.length && points[index].x <= day.getTime()) {
        remaining = points[index++].y
      }
      daily.push({ x: day.getTime(), y: remaining })
    }
    return daily
  })
}

function normalizePoint(point: DashboardPoint) {
  const x = toIsoDate(point.x)
  return x ? [{ x: chartDay(x), y: Math.max(0, safeNumber(point.y)) }] : []
}

/** Chart.js date-fns uses local calendar midnights. Keep points and annotations on the same axis. */
export function chartDay(isoDate: string) {
  return new Date(`${isoDate}T00:00:00`).getTime()
}

export function toIsoDate(value: string) {
  const eu = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(value)
  if (eu) return `${eu[3]}-${eu[2]}-${eu[1]}`
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null
}

function safeNumber(value: unknown) {
  const number = Number(value)
  return Number.isFinite(number) && number > 0 ? number : 0
}
