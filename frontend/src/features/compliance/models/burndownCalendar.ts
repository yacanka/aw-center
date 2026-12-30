import { chartDay, toIsoDate } from '../api/compdocChartData'
import type { MonthInterval } from '../composables/dashboardSettings'
import type { DashboardTimeline } from './compdocDashboard'

// Do range arithmetic in calendar days. Chart.js uses local midnight, which
// can be 23 or 25 hours away from the next midnight.
const DAY = 86_400_000
export const dayIso = (day: number) => new Date(day * DAY).toISOString().slice(0, 10)

export interface DayRange {
  start: number
  end: number
}

export function burndownCalendar(
  timeline: DashboardTimeline,
  milestones: (string | undefined)[],
  interval: MonthInterval = 0
) {
  const days = [
    ...timeline.scheduled,
    ...(timeline.revised_scheduled ?? []),
    ...timeline.actual,
    ...timeline.today
  ].map(({ x }) => toIsoDate(x))
  const dates = [...days, ...milestones].flatMap((date) => {
    const timestamp = date ? Date.parse(date) : NaN
    return Number.isFinite(timestamp) ? [timestamp / DAY] : []
  })
  if (!dates.length) return { start: 0, end: 0, labels: [] }
  const first = Math.min(...dates)
  const end = Math.max(...dates)
  const labels: number[] = []
  // Keep the same month anchor across resizes and zoom levels.
  const cursor = new Date(first * DAY)
  cursor.setUTCDate(1)
  // Include the lead-in day of the stepped series and the first fixed tick.
  const start = interval ? Math.min(first - 1, cursor.getTime() / DAY) : first - 1
  if (interval) {
    while (cursor.getTime() <= end * DAY) {
      labels.push(chartDay(dayIso(cursor.getTime() / DAY)))
      cursor.setUTCMonth(cursor.getUTCMonth() + interval)
    }
  }
  return { start, end, labels }
}

export function moveWindow(bounds: DayRange, start: number, span: number): DayRange {
  const width = Math.min(bounds.end - bounds.start, Math.max(1, Math.round(span)))
  const left = Math.max(bounds.start, Math.min(bounds.end - width, Math.round(start)))
  return { start: left, end: left + width }
}

// Reserve room for the count axis and a rotated date per tick on dense charts.
export function timelineWidth(count: number) {
  return count ? Math.min(4096, 100 + count * 24) + 'px' : undefined
}
