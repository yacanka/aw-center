import { expect, it } from 'vitest'
import { createEmptyCompdoc, statusColors } from '@/features/compliance/api/compdocCatalog'
import { workflowHolder, withCompdocDisplayStatus } from '@/features/compliance/api/compdocStatus'
import { deliveryFilterLabel } from '@/features/compliance/api/compdocWorkspace'
import { createStatusChartRows } from '@/features/compliance/api/compdocChartData'

it.each([
  ['to_be_issued', 'Design'],
  ['expected', 'Design'],
  ['missing_target', 'Airworthiness'],
  ['delayed', 'Design'],
  ['to_be_updated', 'Design'],
  ['airworthiness_review', 'Airworthiness'],
  ['aw-review', 'Airworthiness'],
  ['aw_review', 'Airworthiness'],
  ['to_be_updated_to_be_re-submitted', 'Design'],
  ['to_be_re-submitted', 'Design'],
  ['authority_review', 'Authority'],
  ['authority_approved', 'None'],
  ['unknown', 'Airworthiness'],
  ['custom_review', '—'],
  ['constructor', '—']
])('identifies the current holder of %s without assigning custom stages', (status, holder) => {
  expect(workflowHolder(status)).toBe(holder)
})

it('uses the same label for expected in charts, the register and active filters', () => {
  for (const [label, display] of [
    ['Expected', 'In design'],
    ['In Design', 'In design'],
    ['Project gate', 'Project gate']
  ]) {
    const row = { ...createEmptyCompdoc(), status: 'expected', status_label: label }
    expect(withCompdocDisplayStatus(row).status_label).toBe(display)
    expect(createStatusChartRows({ expected: 1 }, [{ value: 'expected', label }])[0].label).toBe(
      display
    )
    expect(deliveryFilterLabel('issued:expected', label)).toBe('Actual · ' + display)
  }
  expect(deliveryFilterLabel('expected')).toBe('Not issued · In design')
})

it('changes to delayed at Istanbul midnight without caching the current day', () => {
  const row = { ...createEmptyCompdoc(), status: 'to_be_issued', target_date: '2026-12-12' }
  expect(withCompdocDisplayStatus(row, new Date('2026-12-12T20:59:59Z')).status).toBe(
    'to_be_issued'
  )
  expect(withCompdocDisplayStatus(row, new Date('2026-12-12T21:00:00Z')).status).toBe('delayed')
})

it('displays In Design labels for unissued documents while retaining stored status codes', () => {
  const row = { ...createEmptyCompdoc(), status: 'to_be_issued', status_label: 'To be Issued' }
  const today = new Date(2026, 9, 13)
  expect(withCompdocDisplayStatus(row, today)).toMatchObject({
    status: 'to_be_issued',
    status_label: 'In Design (date missing)'
  })
  for (const date of ['2026-10-13', '2026-11-01']) {
    expect(withCompdocDisplayStatus({ ...row, target_date: date }, today)).toMatchObject({
      status: 'to_be_issued',
      status_label: 'In Design'
    })
  }
  expect(withCompdocDisplayStatus({ ...row, target_date: '2026-10-12' }, today)).toMatchObject({
    status: 'delayed',
    status_label: 'Delayed'
  })
  expect(
    withCompdocDisplayStatus(
      { ...row, target_date: '2026-01-01', revised_target_date: '2026-11-01' },
      today
    ).status_label
  ).toBe('In Design')
  expect(row.status_label).toBe('To be Issued')
})

it('uses the requested default labels and colors consistently in tables and charts', () => {
  const rows = createStatusChartRows(
    {
      expected: 1,
      missing_target: 1,
      airworthiness_review: 1,
      authority_review: 1,
      'to_be_re-submitted': 1,
      to_be_updated: 1
    },
    [{ value: 'airworthiness_review', label: 'Airworthiness Review' }]
  )
  expect(rows.find((row) => row.value === 'expected')?.label).toBe('In design')
  expect(rows.find((row) => row.value === 'missing_target')?.label).toBe('In Design (date missing)')
  expect(rows.find((row) => row.value === 'airworthiness_review')?.label).toBe('Aw Review')
  expect(statusColors.airworthiness_review.color).toBe('#91ead2')
  expect(statusColors.authority_review.color).toBe('#e98960')
  expect(statusColors['to_be_re-submitted'].color).toBe('#ffc000')
  expect(statusColors.to_be_updated.color).toBe('#ffc000')
  expect(statusColors.to_be_issued.color).toBe('#ffc000')
  expect(statusColors.authority_approved.color).toBe('#92d050')
  expect(statusColors.missing_target.color).toBe('#64748b')
  for (const row of rows) expect(row.color).toBe(statusColors[row.value].color)
})

it('preserves customized project labels for known default codes', () => {
  const row = {
    ...createEmptyCompdoc(),
    status: 'airworthiness_review',
    status_label: 'Project engineering gate'
  }
  expect(withCompdocDisplayStatus(row).status_label).toBe('Project engineering gate')
  expect(
    createStatusChartRows({ airworthiness_review: 1 }, [
      { value: 'airworthiness_review', label: 'Project engineering gate' }
    ])[0].label
  ).toBe('Project engineering gate')
})

it('uses the Istanbul calendar day across midnight regardless of browser timezone', () => {
  const row = { ...createEmptyCompdoc(), status: 'to_be_issued', target_date: '2026-10-13' }
  expect(withCompdocDisplayStatus(row, new Date('2026-10-13T22:00:00Z')).status).toBe('delayed')
})
