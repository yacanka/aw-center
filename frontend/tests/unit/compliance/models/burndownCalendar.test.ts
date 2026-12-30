import { describe, expect, it } from 'vitest'
import { burndownCalendar, dayIso, moveWindow } from '@/features/compliance/models/burndownCalendar'
import { dashboardAnalytics } from '../../../fixtures/compdocDashboard.fixtures'

const timeline = {
  ...dashboardAnalytics().timeline,
  scheduled: [{ x: '31.12.2027', y: 2 }],
  actual: [],
  today: [{ x: '15.01.2028', y: 2 }],
  revised_scheduled: [{ x: '29.02.2028', y: 1 }]
}

describe('burndown calendar', () => {
  it('anchors on month starts across year and leap-day boundaries and includes visible milestones', () => {
    const calendar = burndownCalendar(timeline, [undefined, '2028-04-10'], 1)
    expect(calendar.labels).toEqual(
      [11, 12, 13, 14, 15].map((month) => new Date(2027, month, 1).getTime())
    )
    expect(dayIso(calendar.start)).toBe('2027-12-01')
    expect(dayIso(calendar.end)).toBe('2028-04-10')
    expect(burndownCalendar(timeline, [], 2).labels).toEqual([
      calendar.labels[0],
      calendar.labels[2]
    ])
  })

  it('uses the daily series in automatic mode and does not invent events for an empty chart', () => {
    const auto = burndownCalendar(timeline, [])
    expect(auto.labels).toEqual([])
    expect(dayIso(auto.start)).toBe('2027-12-30')
    expect(dayIso(auto.end)).toBe('2028-02-29')
    const empty = { ...timeline, scheduled: [], revised_scheduled: [], today: [] }
    expect(burndownCalendar(empty, [], 1).labels).toEqual([])
  })

  it('keeps zoom and pan inside the data extent with at least one calendar day', () => {
    const bounds = { start: 10, end: 32 }
    expect(moveWindow(bounds, 6, 5)).toEqual({ start: 10, end: 15 })
    expect(moveWindow(bounds, 30, 5)).toEqual({ start: 27, end: 32 })
    expect(moveWindow(bounds, 32, 0)).toEqual({ start: 31, end: 32 })
    expect(moveWindow(bounds, 20, 40)).toEqual(bounds)
  })
})
