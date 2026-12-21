import assert from 'node:assert/strict'
import test from 'node:test'
import {
  getArrayFilterFunc,
  getBooleanFilterFunc,
  getDateFilterFunc,
  getStringFilterFunc
} from '../../src/shared/services/tableFilters.ts'
import { serializeCompdocFilters } from '../../src/features/compliance/composables/table.ts'
import {
  createDefaultColumnSettings,
  reconcileColumnSettings
} from '../../src/features/compliance/api/compdocColumns.ts'
import { buildClientCompdocSummary } from '../../src/features/compliance/api/compdocChartAlgorithms.ts'
import { withCompdocDisplayStatus } from '../../src/features/compliance/api/compdocStatus.ts'

test('matches equal dates and supports both accepted date formats', () => {
  const filter = getDateFilterFunc('date')
  assert.equal(filter({ date: '19.07.2026', type: '==' }, { date: '2026-07-19' }), true)
  assert.equal(filter({ date: '19.07.2026', type: '!=' }, { date: '2026-07-19' }), false)
})

test('compares dates and fails closed for malformed values', () => {
  const filter = getDateFilterFunc('date')
  assert.equal(filter({ date: '18.07.2026', type: '>' }, { date: '2026-07-19' }), true)
  assert.equal(filter({ date: '20.07.2026', type: '<' }, { date: '2026-07-19' }), true)
  assert.equal(filter({ date: 'not-a-date', type: '==' }, { date: '2026-07-19' }), false)
})

test('handles string, boolean, and array cells without unsafe assumptions', () => {
  assert.equal(getStringFilterFunc('number')('23', { number: 1234 }), true)
  assert.equal(getBooleanFilterFunc('active')(true, { active: true }), true)
  assert.equal(getArrayFilterFunc('status')(['open'], { status: ['draft', 'open'] }), true)
  assert.equal(getArrayFilterFunc('status')([], { status: null }), true)
})

test('serializes remote date operators and multi-select filters', () => {
  assert.deepEqual(
    serializeCompdocFilters({
      panel: ['Systems', 'Structures'],
      target_date: { date: '19.07.2026', type: '>=' },
      empty: []
    }),
    {
      panel_name: ['Systems', 'Structures'],
      target_date__gte: '2026-07-19'
    }
  )
})

test('reconciles preferences with the current server field schema', () => {
  const fields = [
    field('document_name', true, 'text'),
    field('status', true, 'select'),
    field('notes', false, 'text')
  ]
  const settings = reconcileColumnSettings(
    [
      { key: 'removed', width: 10, sorter: true, filter: true, ellipsis: true },
      { key: 'document_name', width: 900, sorter: true, filter: true, ellipsis: false },
      { key: 'document_name', width: 100, sorter: true, filter: true, ellipsis: true }
    ],
    fields
  )

  assert.deepEqual(
    settings.map((setting) => setting.key),
    ['document_name']
  )
  assert.equal(settings[0].width, 600)
  assert.deepEqual(
    createDefaultColumnSettings(fields).map((setting) => setting.key),
    ['document_name', 'status']
  )
})

test('restores recommended columns only when no saved columns remain valid', () => {
  const fields = [field('document_name', true, 'text'), field('status', true, 'select')]
  assert.deepEqual(
    reconcileColumnSettings([{ key: 'removed' }], fields),
    createDefaultColumnSettings(fields)
  )
  assert.deepEqual(reconcileColumnSettings(null, fields), createDefaultColumnSettings(fields))
})

function field(key, defaultVisible, filterKind) {
  return {
    key,
    label: key,
    type: 'CharField',
    width: 160,
    filter_kind: filterKind,
    sortable: true,
    default_visible: defaultVisible,
    ellipsis: true,
    choices: [],
    option_source: null
  }
}

test('builds resilient CompDoc chart aggregates including custom project statuses', () => {
  const rows = [
    {
      ...document('delayed', [{ status: 'to_be_issued', date: '20.07.2026' }]),
      target_date: '2026-07-20'
    },
    {
      ...document('authority_approved', [
        { status: 'to_be_issued', date: '01.07.2026' },
        { status: 'authority_review', date: '10.07.2026' },
        { status: 'authority_approved', date: '15.07.2026' }
      ]),
      target_date: '2026-07-01'
    },
    document('to_be_updated', [{ status: 'to_be_updated', date: '18.07.2026' }]),
    document('unexpected', [{ status: 'to_be_issued', date: '31.02.2026' }])
  ]

  const summary = buildClientCompdocSummary(rows, new Date(2026, 6, 22))

  assert.equal(summary.statuses.delayed, 1)
  assert.equal(summary.statuses.authority_approved, 1)
  assert.equal(summary.statuses.unexpected, 1)
  assert.equal(summary.statuses.unknown, undefined)
  assert.deepEqual(summary.pendingDays, { authority: 5, ubm: 6, aw: 0 })
  assert.equal(summary.timeline.scheduled.length, 2)
})

test('builds chart milestones from canonical workflow projections', () => {
  const summary = buildClientCompdocSummary(
    [
      {
        ...document('authority_review', []),
        target_date: '2026-07-20',
        release_date: '2026-07-21'
      }
    ],
    new Date(2026, 6, 22)
  )

  assert.equal(summary.timeline.scheduled.length, 1)
  assert.equal(summary.timeline.actual[0].x, '21.07.2026')
})

test('keeps delivery-only workflow projections out of the scheduled series', () => {
  const summary = buildClientCompdocSummary(
    [
      {
        ...document('authority_review', []),
        target_date: null,
        release_date: '2026-07-21'
      }
    ],
    new Date(2026, 6, 22)
  )

  assert.equal(summary.timeline.scheduled.length, 0)
  assert.equal(summary.timeline.actual[0].x, '21.07.2026')
})

test('separates original and revised schedule while preserving delayed display', () => {
  const row = {
    ...document('to_be_issued', []),
    target_date: '2026-07-01',
    revised_target_date: '2026-08-01',
    release_date: '2026-06-01'
  }
  const summary = buildClientCompdocSummary([row], new Date(2026, 6, 22))
  assert.equal(summary.timeline.scheduled[0].x, '01.07.2026')
  assert.equal(summary.timeline.revised_scheduled[0].x, '01.08.2026')
  assert.equal(summary.timeline.actual[0].x, '01.06.2026')
  assert.equal(withCompdocDisplayStatus(row, new Date(2026, 6, 22)).status, 'to_be_issued')
})

test('marks yesterday as delayed without a UTC/local timezone offset', () => {
  const row = {
    ...document('to_be_issued', []),
    target_date: '2026-07-21'
  }

  assert.equal(withCompdocDisplayStatus(row, new Date(2026, 6, 22)).status, 'delayed')
  assert.equal(withCompdocDisplayStatus(row, new Date(2026, 6, 21)).status, 'to_be_issued')
  assert.equal(
    withCompdocDisplayStatus({ ...row, release_date: '2026-07-01' }, new Date(2026, 6, 22)).status,
    'to_be_issued'
  )
})

function document(status, statusFlow) {
  return { status, status_flow: statusFlow }
}
