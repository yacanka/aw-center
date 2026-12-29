import { expect, it } from 'vitest'
import {
  createCatChartRows,
  createStatusChartData,
  createStatusChartRows
} from '@/features/compliance/api/compdocChartData'

it('omits zero status categories from both arcs and the visible distribution', () => {
  const counts = { authority_review: 0, custom: 2, unknown: 1 }
  const rows = createStatusChartRows(
    counts,
    [
      { value: 'authority_review', label: 'Authority Review' },
      { value: 'unused', label: 'Unused' },
      { value: 'custom', label: 'Project review' }
    ],
    '#888'
  )
  expect(rows.map((row) => [row.value, row.count, row.percentage])).toEqual([
    ['custom', 2, 67],
    ['unknown', 1, 33]
  ])
  expect(createStatusChartData(rows).labels).toEqual(['Project review', 'Unknown'])
  expect(counts).toEqual({ authority_review: 0, custom: 2, unknown: 1 })
})

it('preserves review and re-submission keys while sharing their status colors', () => {
  const rows = createStatusChartRows({
    'aw-review': 1,
    aw_review: 2,
    'to_be_updated_to_be_re-submitted': 3
  })
  expect(rows.map(({ value, color }) => [value, color])).toEqual([
    ['aw-review', '#91ead2'],
    ['aw_review', '#91ead2'],
    ['to_be_updated_to_be_re-submitted', '#ffc000']
  ])
})

it('keeps CAT colors stable when filtering and accepts numeric and labelled categories', () => {
  for (const [key, color] of [
    ['1', '#5b9bd5'],
    ['CAT 2', '#ed7d31'],
    ['cat 3', '#a5a5a5']
  ]) {
    const rows = createCatChartRows({ [key]: 2, '': 1 }, ['fallback'], 'neutral')
    expect(rows.map((row) => row.color)).toEqual([color, 'neutral'])
  }
})

it('omits zero CAT values while retaining positive unspecified values and ordering', () => {
  const rows = createCatChartRows({ A: 0, C: 2, B: 1, '': 1 }, ['red', 'blue'], 'gray')
  expect(rows.map((row) => [row.value, row.count, row.percentage])).toEqual([
    ['B', 1, 25],
    ['C', 2, 50],
    ['', 1, 25]
  ])
  expect(rows[2].label).toBe('Unspecified')
})

it('returns empty distributions for all-zero and empty inputs', () => {
  expect(createStatusChartRows({ unknown: 0 }, [{ value: 'unknown', label: 'Unknown' }])).toEqual(
    []
  )
  expect(createCatChartRows({ A: 0, '': 0 }, [], 'gray')).toEqual([])
  expect(createStatusChartData([]).datasets[0].data).toEqual([])
  expect(createStatusChartRows({})).toEqual([])
})
