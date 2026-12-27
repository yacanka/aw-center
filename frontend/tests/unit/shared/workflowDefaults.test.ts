// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { matchFields } from '@/shared/utils/matchFields'
import { viewPreferences } from '@/shared/utils/viewPreferences'

afterEach(() => {
  localStorage.clear()
  vi.restoreAllMocks()
})

it('only fills unique exact field matches, keeping aliases reviewable', () => {
  const fields = [
    { label: 'Summary', value: 'summary' },
    { label: 'Description', value: 'desc' },
    { label: 'Assignee', value: 'assignee' }
  ]
  expect(matchFields([' SUMMARY ', 'Description', 'Sorumlu', 'other'], fields)).toEqual([
    { source: ' SUMMARY ', value: 'summary' },
    { source: 'Description', value: 'desc' },
    { source: 'Sorumlu', suggestion: 'assignee' },
    { source: 'other' }
  ])
  expect(matchFields(['desc', 'Description'], fields)).toEqual([
    { source: 'desc' },
    { source: 'Description' }
  ])
  expect(matchFields(['summary'], [...fields, { label: 'Summary', value: 'custom' }])).toEqual([
    { source: 'summary' }
  ])
  expect(matchFields(['Summary', 'Summary'], fields).every((item) => !item.value)).toBe(true)
  expect(matchFields(['Assignee', 'Sorumlu'], fields)[1]).toEqual({ source: 'Sorumlu' })
})

it('keeps views scoped to a user, tool and project and works without browser storage', () => {
  const settings = viewPreferences(7, 'table', 'one')
  settings.save({ sort: 'date' })
  expect(settings.read()).toEqual({ sort: 'date' })
  expect(viewPreferences(8, 'table', 'one').read()).toEqual({})
  expect(viewPreferences(7, 'other', 'one').read()).toEqual({})
  expect(viewPreferences(7, 'table', 'two').read()).toEqual({})
  viewPreferences(undefined, 'table').save({ sort: 'name' })
  expect(localStorage.length).toBe(1)
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
    throw new Error('blocked')
  })
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new Error('blocked')
  })
  expect(settings.read()).toEqual({})
  expect(() => settings.save({ sort: 'date' })).not.toThrow()
})
