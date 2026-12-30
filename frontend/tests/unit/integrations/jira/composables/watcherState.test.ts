import { effectScope } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import { useWatcherPreferences } from '@/features/integrations/jira/composables/useWatcherPreferences'
import { useWatcherRecords } from '@/features/integrations/jira/composables/useWatcherRecords'
import type { WatcherStatus } from '@/features/integrations/jira/api/watcher'
import type { IJiraTrackedIssue } from '@/features/integrations/jira/models/records'

const api = vi.hoisted(() => ({
  list: vi.fn(),
  status: vi.fn(),
  batch: vi.fn(),
  preferences: vi.fn(),
  update: vi.fn()
}))
vi.mock('@/features/integrations/jira/api/jiraRecords', () => ({
  fetchJiraTrackedIssues: api.list
}))
vi.mock('@/features/integrations/jira/api/watcher', () => ({
  fetchWatcherStatus: api.status,
  fetchWatcherStatuses: api.batch,
  fetchWatcherPreferences: api.preferences,
  updateWatcherPreferences: api.update
}))

const row = { id: 'item', title: 'initial', version: 1 } as IJiraTrackedIssue
const result = { results: [row], pagination: { count: 1, previous: null, next: null } }
const fresh = { record_version: 3, title: 'updated', components: ['part'] } as WatcherStatus

afterEach(() => {
  vi.resetAllMocks()
  vi.useRealTimers()
})

const tracked = (id: string) => ({ ...row, id, project_slugs: ['hys'] })

it('syncs a page in one read, isolating missing rows and ignoring superseded results', async () => {
  const scope = effectScope()
  const list = scope.run(useWatcherRecords)!
  list.records.value = [tracked('first'), tracked('missing'), tracked('newer')]
  list.applyStatus('missing', fresh)
  api.batch.mockResolvedValue([
    { id: 'first', status: fresh },
    { id: 'missing', error: { detail: 'Issue unavailable.', code: 'JIRA_RESOURCE_NOT_FOUND' } },
    { id: 'newer', status: fresh }
  ])
  const pending = list.syncPage()
  expect(list.syncingIds.value).toEqual(['first', 'missing', 'newer'])
  await list.syncRow(list.records.value[0])
  list.applyStatus('newer', { ...fresh, record_version: 4, title: 'most recent' })
  await pending
  expect(api.batch).toHaveBeenCalledTimes(1)
  expect(api.batch).toHaveBeenCalledWith(['first', 'missing', 'newer'], expect.any(AbortSignal))
  expect(api.status).not.toHaveBeenCalled()
  expect(list.records.value[0]).toMatchObject({ title: fresh.title, version: 3 })
  expect(list.statuses.value.missing).toBeUndefined()
  expect(list.statusErrors.value.missing).toBeTruthy()
  expect(list.statuses.value.newer.title).toBe('most recent')
  expect(list.syncFinished.value).toBe(3)
  expect(list.syncingIds.value).toEqual([])
  scope.stop()
})

it('aborts page sync on disposal and never requests the remaining batch', async () => {
  const scope = effectScope()
  const list = scope.run(useWatcherRecords)!
  list.records.value = Array.from({ length: 50 }, (_, index) => tracked(String(index)))
  api.batch.mockImplementation(async (ids: string[]) => ids.map((id) => ({ id, status: fresh })))
  const pending = list.syncPage()
  scope.stop()
  await pending
  expect(api.batch).toHaveBeenCalledTimes(1)
  expect(api.batch.mock.calls[0][0]).toHaveLength(25)
  expect(api.batch.mock.calls[0][1].aborted).toBe(true)
  expect(list.statuses.value).toEqual({})
  expect(list.syncing.value).toBe(false)
})

it('keeps single-record sync and refuses a mixed-project page', async () => {
  const scope = effectScope()
  const list = scope.run(useWatcherRecords)!
  list.records.value = [tracked('first'), { ...tracked('second'), project_slugs: ['other'] }]
  await list.syncPage()
  expect(api.batch).not.toHaveBeenCalled()
  expect(api.status).not.toHaveBeenCalled()
  list.records.value = [tracked('first')]
  api.status.mockResolvedValue(fresh)
  await list.syncPage()
  expect(api.status).toHaveBeenCalledTimes(1)
  expect(list.statuses.value.first).toEqual(fresh)
  scope.stop()
})

it('invalidates the list before debounce, coalesces changes and clears pending timers', async () => {
  vi.useFakeTimers()
  api.list.mockResolvedValue(result)
  const scope = effectScope()
  const list = scope.run(useWatcherRecords)!
  const pending = list.fetchDcc()
  list.issueFilter.value = ' A '
  list.titleFilter.value = ' document '
  await pending
  expect(list.records.value).toEqual([])
  await vi.advanceTimersByTimeAsync(250)
  expect(api.list).toHaveBeenCalledTimes(2)
  expect(api.list).toHaveBeenLastCalledWith(
    {
      page: 1,
      page_size: 12,
      issue: 'A',
      title: 'document'
    },
    expect.any(AbortSignal)
  )
  expect(api.list.mock.calls[0][1].aborted).toBe(true)
  expect(api.list.mock.calls[1][1].aborted).toBe(false)
  expect(list.records.value).toEqual([row])
  list.issueFilter.value = 'B'
  scope.stop()
  expect(api.list.mock.calls[1][1].aborted).toBe(true)
  await vi.advanceTimersByTimeAsync(500)
  expect(api.list).toHaveBeenCalledTimes(2)
})

it('keeps newer status metadata on the table and the open drawer across late reads', async () => {
  api.list.mockResolvedValue({ ...result, results: [{ ...row }] })
  api.status.mockResolvedValue({ ...fresh, record_version: 2, title: 'late' })
  const scope = effectScope()
  const list = scope.run(useWatcherRecords)!
  list.selectedRecord.value = { ...row }
  const pending = list.fetchDcc()
  const checking = list.syncRow(row)
  await list.syncRow(row)
  list.applyStatus(row.id, fresh)
  await Promise.all([pending, checking])
  expect(api.status).toHaveBeenCalledTimes(1)
  expect(list.statuses.value[row.id]).toEqual(fresh)
  for (const record of [list.records.value[0], list.selectedRecord.value]) {
    expect(record).toMatchObject({ version: 3, title: 'updated', components: ['part'] })
  }
  scope.stop()
})

it('expires cached details when a newer list row replaces the open record', async () => {
  const scope = effectScope()
  const list = scope.run(useWatcherRecords)!
  list.selectedRecord.value = { ...row }
  list.applyStatus(row.id, fresh)
  api.list.mockResolvedValue({ ...result, results: [{ ...row, version: 4, title: 'new list' }] })
  await list.fetchDcc()
  expect(list.statuses.value[row.id]).toBeUndefined()
  expect(list.checkedCount.value).toBe(0)
  expect(list.selectedRecord.value).toMatchObject({ version: 4, title: 'new list' })
  list.applyStatus(row.id, fresh)
  expect(list.statuses.value[row.id]).toBeUndefined()
  scope.stop()
})

it('rejects a stale same-version observation even across time offsets', () => {
  const scope = effectScope()
  const list = scope.run(useWatcherRecords)!
  const latest = { ...fresh, status: 'Done', checked_at: '2026-01-01T11:00:00.000042Z' }
  list.applyStatus(row.id, latest)
  list.applyStatus(row.id, { ...fresh, status: 'Open', checked_at: '2026-01-01T13:59:59+03:00' })
  list.applyStatus(row.id, { ...fresh, status: 'Open', checked_at: '2026-01-01T11:00:00.000041Z' })
  expect(list.statuses.value[row.id]).toEqual(latest)
  scope.stop()
})

it('keeps a dialog save when an older initial read or failed toggle settles', async () => {
  api.preferences.mockResolvedValue({ outstanding_only: false, detail_fields: {} })
  api.update.mockRejectedValue(new Error('older request'))
  const scope = effectScope()
  const state = scope.run(useWatcherPreferences)!
  const initial = state.loadPreferences()
  const saved = { outstanding_only: true, detail_fields: { project: ['priority'] } }
  state.applyPreferences(saved)
  await initial
  expect(state.preferences.value).toEqual(saved)
  const saving = state.saveOutstanding(false)
  const latest = { ...saved, outstanding_only: false }
  state.applyPreferences(latest)
  await saving
  expect(state.preferences.value).toEqual(latest)
  expect(state.preferencesLoading.value).toBe(false)
  scope.stop()
})
