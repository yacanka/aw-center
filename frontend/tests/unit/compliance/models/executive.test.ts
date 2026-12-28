import { describe, expect, it } from 'vitest'
import { dashboardAnalytics, dashboardSummary } from '../../../fixtures/compdocDashboard.fixtures'
import { panelHealth, scheduleVariance } from '@/features/compliance/models/executive'
import { parsePresentation } from '@/features/compliance/models/parseCompdocDashboard'

describe('executive summary', () => {
  it.each([
    [0, 0, 'empty'],
    [100, 0, 'green'],
    [100, 1, 'yellow'],
    [100, 10, 'yellow'],
    [100, 11, 'red'],
    [999, 100, 'red']
  ] as const)('classifies %i total and %i late without rounding', (total, delayed, expected) => {
    const data = dashboardAnalytics(total)
    data.publication.not_issued.status_counts.delayed = delayed
    expect(panelHealth(data)).toBe(expected)
  })
  it('uses the signed issued minus scheduled variance', () => {
    const data = dashboardAnalytics(5)
    data.performance.scheduled.filled = 3
    for (const issued of [0, 3, 5]) {
      data.performance.actual.filled = issued
      expect(scheduleVariance(data)).toBe(issued - 3)
    }
  })
  it('rejects out-of-scope or invalid presentation responses', () => {
    const data = {
      summary: dashboardSummary('one'),
      can_view_assignments: false,
      assignments: [],
      overdue: []
    }
    expect(parsePresentation(data, 'one')).toEqual(data)
    expect(() => parsePresentation(data, 'another')).toThrow()
    expect(() =>
      parsePresentation(
        { ...data, assignments: [{ panel_id: 'a', ata: '01', name: 'Contact' }] },
        'one'
      )
    ).toThrow()
    expect(() => parsePresentation({ ...data, overdue: [{ days: -1 }] }, 'one')).toThrow()
  })
})
