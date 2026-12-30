import { expect, it } from 'vitest'
import { isBaselineReport } from '@/features/integrations/api/doorsBaselines'

const input = {
  module_path: '/Module',
  from_baseline: '1.0',
  to_baseline: '2.0',
  attributes: ['Object Text']
}
const summary = { before: 1, after: 1, added: 0, deleted: 0, changed: 1, unchanged: 0 }
const comparison = {
  ...input,
  type: 'doors_baseline_comparison',
  schema_version: 1,
  complete: true,
  summary,
  operation_result: {
    schema_version: 1,
    input,
    operation: 'compare_baselines',
    outcome: 'success',
    code: 'COMPARE_BASELINES_DONE'
  },
  changed: [
    { absolute_number: 1, fields: { 'Object Text': { before: 'Earlier', after: 'Later' } } }
  ],
  deleted: [],
  added: []
}

it('rejects partial, contradictory or misbound DOORS comparisons', () => {
  expect(isBaselineReport(comparison)).toBe(true)
  for (const override of [
    { complete: false },
    { schema_version: 2 },
    { module_path: '/Other' },
    { from_baseline: '1.1' },
    { operation_result: {} },
    { changed: [] },
    { summary: { ...summary, after: 2 } },
    { changed: [{ absolute_number: 1, fields: {} }] },
    { summary: { ...summary, after: 2, added: 1 }, added: [{ absolute_number: 1, attributes: {} }] }
  ])
    expect(isBaselineReport({ ...comparison, ...override })).toBe(false)
})
