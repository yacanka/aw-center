import { expect, it } from 'vitest'
import { inspectTeamcenterUpdates } from '@/features/tools/models/teamcenterUpdates'

const record = { object: { uid: 'A' }, properties: { object_name: ['Next'] } }

it('checks an empty field, syntax, missing properties and duplicate targets without posting', () => {
  for (const input of ['', '{', '{}', '{"updates":[]}', '{"updates":[null]}']) {
    expect(inspectTeamcenterUpdates(input).updates).toBeUndefined()
    expect(inspectTeamcenterUpdates(input).error).toBeTruthy()
  }
  const duplicate = { ...record, object: { uid: ' A ' } }
  expect(
    inspectTeamcenterUpdates(JSON.stringify({ updates: [record, duplicate] })).error
  ).toContain('repeats UID A')
  expect(
    inspectTeamcenterUpdates(
      JSON.stringify({ updates: [{ ...record, properties: { object_name: [] } }] })
    ).error
  ).toContain('properties')
})

it('validates batch bounds and retains the reviewed target and properties', () => {
  const records = Array.from({ length: 50 }, (_, index) => ({
    ...record,
    object: { uid: 'UID-' + index }
  }))
  expect(inspectTeamcenterUpdates(JSON.stringify({ updates: records }))).toEqual({
    updates: records
  })
  expect(
    inspectTeamcenterUpdates(JSON.stringify({ updates: [record, ...records] })).error
  ).toContain('1 to 50')
})
