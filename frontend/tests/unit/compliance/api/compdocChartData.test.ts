import { describe, expect, it } from 'vitest'
import {
  createStatusChartData,
  createStatusChartRows,
  compareRevisedSchedule,
  remainingToday,
  createTimelineChartData
} from '@/features/compliance/api/compdocChartData'
import { createTimelineChartOptions } from '@/features/compliance/api/compdocChartAxisOptions'
import { dashboardAnalytics } from '../../../fixtures/compdocDashboard.fixtures'

const stamp = (day: string) => new Date(`${day}T00:00:00`).getTime()

describe('burndown snapshot and milestones', () => {
  it('includes dates due today, excludes future dates and treats a missing revision separately', () => {
    const timeline = {
      ...dashboardAnalytics().timeline,
      today: [{ x: '31.12.2026', y: 3 }],
      scheduled: [
        { x: '30.12.2026', y: 4 },
        { x: '01.01.2027', y: 0 }
      ],
      revised_scheduled: [{ x: '31.12.2026', y: 2 }]
    }
    expect(remainingToday(timeline, 7)).toEqual({ planned: 4, revised: 2, actual: 3 })
    expect(remainingToday({ ...timeline, scheduled: [], revised_scheduled: [] }, 7)).toEqual({
      planned: 7,
      revised: null,
      actual: 3
    })
    expect(remainingToday({ ...timeline, today: [] }, 7)).toBeNull()
  })
  it('keeps coincident dates distinct and reserves automatic skipping for automatic intervals', () => {
    const date = '2027-01-01'
    const options = createTimelineChartOptions('dark', date, 5, undefined, {
      monthInterval: 3,
      tc: { date, color: 'green', surface: '#212121' },
      stc: { date, color: 'blue', surface: '#212121' }
    })
    expect(options.scales?.x).toMatchObject({
      time: { unit: 'month' },
      ticks: { stepSize: 3, source: 'labels', autoSkip: false }
    })
    expect(createTimelineChartOptions('light', date, 5).scales?.x).toMatchObject({
      ticks: { source: 'auto', autoSkip: true }
    })
    expect(options.plugins?.annotation?.annotations).toMatchObject({
      today: { xMin: stamp(date) },
      tc: { xMin: stamp(date), label: { content: 'TC · 01.01.2027', position: 'center' } },
      stc: {
        xMin: stamp(date),
        label: {
          content: 'STC · 01.01.2027',
          position: 'end',
          backgroundColor: '#212121',
          color: options.color,
          borderColor: 'blue'
        }
      }
    })
  })
})

describe('revised schedule comparison', () => {
  const timeline = {
    ...dashboardAnalytics().timeline,
    today: [{ x: '27.10.2026', y: 4 }],
    revised_scheduled: [
      { x: '22.10.2026', y: 6 },
      { x: '24.10.2026', y: 3 },
      { x: '29.10.2026', y: 1 }
    ]
  }

  it('uses the first target day at or below the actual level and counts calendar days', () => {
    expect(compareRevisedSchedule(timeline, 8)).toEqual({
      todayDate: '2026-10-27',
      targetDate: '2026-10-24',
      remaining: 4,
      days: 3
    })
  })

  it.each([
    [6, '2026-10-22', 5],
    [3, '2026-10-27', 0],
    [1, '2026-10-29', -2]
  ])('compares the actual remaining count %i to the plan', (remaining, targetDate, days) => {
    expect(
      compareRevisedSchedule({ ...timeline, today: [{ x: '2026-10-27', y: remaining }] }, 8)
    ).toMatchObject({ targetDate, remaining, days })
  })

  it('reports no comparison without a usable target for the actual progress', () => {
    expect(compareRevisedSchedule({ ...timeline, revised_scheduled: [] }, 8)).toBeNull()
    expect(compareRevisedSchedule({ ...timeline, today: [] }, 8)).toBeNull()
    expect(
      compareRevisedSchedule({ ...timeline, today: [{ x: '27.10.2026', y: 8 }] }, 8)
    ).toBeNull()
    expect(
      compareRevisedSchedule({ ...timeline, today: [{ x: '27.10.2026', y: 0 }] }, 8)
    ).toBeNull()
  })
})

describe('daily burndown comparison', () => {
  it.each(['light', 'dark'] as const)('mutes only the revised plan gap in %s mode', (theme) => {
    const { annotations } = createTimelineChartOptions(theme, '2026-10-27', 8, {
      todayDate: '2026-10-27',
      targetDate: '2026-10-24',
      remaining: 4,
      days: 3,
      color: '#ff0000'
    }).plugins!.annotation!
    expect(annotations).toMatchObject({
      revisedScheduleGap: {
        borderColor: 'rgba(255, 0, 0, 0.4)',
        borderDash: [4, 3],
        yMin: 4,
        yMax: 4
      },
      today: { borderColor: '#ef4444', label: { content: 'Today' } }
    })
  })

  it('holds the previous value on every intermediate day and aligns all series', () => {
    const timeline = {
      ...dashboardAnalytics().timeline,
      scheduled: [
        { x: '01.07.2026', y: 156 },
        { x: '05.07.2026', y: 152 }
      ],
      actual: [{ x: '03.07.2026', y: 158 }],
      revised_scheduled: [
        { x: '02.07.2026', y: 156 },
        { x: '06.07.2026', y: 152 }
      ],
      today: [{ x: '04.07.2026', y: 158 }]
    }
    const data = createTimelineChartData(timeline, 160)
    expect(data.datasets.map((row) => row.label)).toEqual(['Planned', 'Actual', 'Revised plan'])
    expect(data.datasets.map((row) => [row.borderColor, row.borderDash ?? []])).toEqual([
      ['#000000', [7, 5]],
      ['#92d050', []],
      ['#ff0000', [2, 4]]
    ])
    const points = data.datasets.map((row) => row.data as Array<{ x: number; y: number }>)
    expect(points[0].map((point) => point.y)).toEqual([160, 156, 156, 156, 156, 152, 152])
    expect(points[1].map((point) => point.y)).toEqual([160, 160, 160, 158, 158])
    expect(points[2].map((point) => point.y)).toEqual([160, 160, 156, 156, 156, 156, 152])
    const options = createTimelineChartOptions('light', timeline.today[0].x, 160)
    const endpoint = points[1].at(-1)!.x
    expect(options.plugins?.annotation?.annotations).toMatchObject({
      today: { xMin: endpoint, xMax: endpoint }
    })
    expect(points[0][4]).toEqual({ x: stamp('2026-07-04'), y: 156 })
    expect(points[1].map((point) => point.x)).toEqual(points[0].slice(0, 5).map((point) => point.x))
    expect(data.datasets.every((row) => row.stepped === 'before')).toBe(true)
    expect(createTimelineChartOptions('light', '04.07.2026', 160).interaction).toMatchObject({
      mode: 'index',
      intersect: false,
      axis: 'x'
    })
  })

  it('keeps an undelivered series at total and omits the revision legend when absent', () => {
    const timeline = { ...dashboardAnalytics().timeline, actual: [], revised_scheduled: [] }
    const data = createTimelineChartData(timeline, 3)
    expect(data.datasets.map((row) => row.label)).toEqual(['Planned', 'Actual'])
    expect(
      data.datasets[1].data.every((point) => typeof point === 'object' && point?.y === 3)
    ).toBe(true)
    expect(data.datasets[0].data.length).toBe(23)
  })
})

it('uses calendar days through daylight saving changes and combines same-day events', () => {
  const timeline = {
    ...dashboardAnalytics().timeline,
    scheduled: [
      { x: '24.10.2026', y: 2 },
      { x: '26.10.2026', y: 0 }
    ],
    actual: [{ x: '25.10.2026', y: 1 }],
    today: [{ x: '27.10.2026', y: 1 }]
  }
  const data = createTimelineChartData(timeline, 4)
  const points = data.datasets[0].data as Array<{ x: number; y: number }>
  expect(points.map((point) => new Date(point.x).getDate())).toEqual([23, 24, 25, 26, 27])
  expect(points.map((point) => point.y)).toEqual([4, 2, 2, 0, 0])
  expect(points.every((point) => new Date(point.x).getHours() === 0)).toBe(true)
})

it('handles empty timelines without inventing a revision series', () => {
  const data = createTimelineChartData(
    { scheduled: [], actual: [], today: [], last_actual: null, last_scheduled: null },
    0
  )
  expect(data.datasets.map((row) => row.data)).toEqual([[], []])
})

it('creates zero-safe doughnut data and anchored stepped burndown lines', () => {
  const rows = createStatusChartRows({ to_be_issued: 3, authority_approved: 1, delayed: 0 })
  const statusData = createStatusChartData(rows)
  const timelineData = createTimelineChartData(
    {
      scheduled: [{ x: '20.07.2026', y: 3 }],
      actual: [{ x: '21.07.2026', y: 2 }],
      today: [{ x: '22.07.2026', y: 2 }],
      last_scheduled: null,
      last_actual: null
    },
    4
  )

  const points = timelineData.datasets.map((row) => row.data as Array<{ x: number; y: number }>)
  expect(statusData.datasets[0].data).toEqual([3, 1])
  expect(statusData.labels).toEqual(['In Design', 'Authority Approved'])
  expect(timelineData.datasets[0].stepped).toBe('before')
  expect(points[0].map((point) => point.y)).toEqual([4, 3, 3, 3])
  expect(points[1].map((point) => point.y)).toEqual([4, 4, 2, 2])
  expect(points[0][0].y).toBe(4)
  expect(typeof points[0][0].x).toBe('number')
})
