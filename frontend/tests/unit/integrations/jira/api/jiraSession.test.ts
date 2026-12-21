import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('@/shared/services/notify', () => ({ notifyError: vi.fn() }))

import { notifyError } from '@/shared/services/notify'
import { connectJira } from '@/features/integrations/jira/api/jiraSession'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'

describe('Jira connection reads', () => {
  const connected = {
    state: 'connected',
    user: { username: 'operator', display_name: 'Operator' },
    expires_at: null
  }
  const disconnected = { state: 'disconnected', user: null, expires_at: null }

  beforeEach(() => {
    vi.resetAllMocks()
    setActivePinia(createPinia())
  })

  it('shares a pending read within one store and allows subsequent refreshes', async () => {
    const jira = useJiraStore()
    const other = useJiraStore(createPinia())
    http.get.mockResolvedValueOnce({ data: connected }).mockResolvedValue({ data: disconnected })
    const first = jira.fetchJiraConnection()
    const second = jira.fetchJiraConnection()
    const independent = other.fetchJiraConnection()
    await expect(Promise.all([first, second, independent])).resolves.toEqual([
      connected,
      connected,
      disconnected
    ])
    expect(http.get).toHaveBeenCalledTimes(2)
    expect(jira.isJiraConnected).toBe(true)
    expect(other.isJiraConnected).toBe(false)
    await expect(jira.fetchJiraConnection()).resolves.toEqual(disconnected)
    expect(http.get).toHaveBeenCalledTimes(3)
  })

  it('reports a shared failure once and allows retry', async () => {
    const jira = useJiraStore()
    const error = new Error('Connection unavailable')
    http.get.mockRejectedValue(error)
    const reads = await Promise.allSettled([jira.fetchJiraConnection(), jira.fetchJiraConnection()])
    expect(reads).toEqual([
      { status: 'rejected', reason: error },
      { status: 'rejected', reason: error }
    ])
    expect(http.get).toHaveBeenCalledOnce()
    expect(notifyError).toHaveBeenCalledExactlyOnceWith('Connection unavailable')
    http.get.mockResolvedValueOnce({ data: connected })
    await expect(jira.fetchJiraConnection()).resolves.toEqual(connected)
  })

  it.each(['connect', 'restore', 'disconnect', 'invalidate', 'reset'])(
    'keeps the connection after %s when an older read completes',
    async (action) => {
      const jira = useJiraStore()
      const expected = action === 'connect' || action === 'restore' ? connected : disconnected
      let finish!: (result: { data: unknown }) => void
      http.get.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
      const old = jira.fetchJiraConnection()
      http.post.mockResolvedValueOnce({ data: connected })
      http.put.mockResolvedValueOnce({ data: connected })
      if (action === 'connect') await jira.connectJira('fixture')
      if (action === 'restore') await jira.restoreJiraConnection()
      if (action === 'disconnect') await jira.disconnectJira()
      if (action === 'invalidate') jira.invalidateJiraConnection()
      if (action === 'reset') jira.$reset()
      finish({ data: expected === connected ? disconnected : connected })
      await expect(old).resolves.toEqual(expected)
      expect(jira.jiraConnection).toEqual(expected)
    }
  )

  it('ignores an obsolete failed read without releasing a newer pending read', async () => {
    const jira = useJiraStore()
    let fail!: (reason: Error) => void
    let finish!: (result: { data: unknown }) => void
    http.get
      .mockReturnValueOnce(new Promise((_, reject) => (fail = reject)))
      .mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
    const old = jira.fetchJiraConnection()
    jira.invalidateJiraConnection()
    const current = jira.fetchJiraConnection()
    fail(new Error('Outdated connection'))
    await expect(old).resolves.toEqual(disconnected)
    expect(notifyError).not.toHaveBeenCalled()
    const shared = jira.fetchJiraConnection()
    finish({ data: connected })
    await expect(Promise.all([current, shared])).resolves.toEqual([connected, connected])
    expect(http.get).toHaveBeenCalledTimes(2)
  })
})

describe('Jira credential exchange', () => {
  beforeEach(() => vi.clearAllMocks())

  it('sends only the selected credential to the canonical POST resource', async () => {
    const connection = {
      state: 'connected',
      user: { username: 'operator', display_name: 'Operator' },
      expires_at: '2027-01-01T00:00:00Z'
    }
    http.post.mockResolvedValue({ data: connection })

    await expect(connectJira('fixture-token', 'personal_access_token')).resolves.toEqual(connection)
    await expect(connectJira('fixture-session', 'session_id')).resolves.toEqual(connection)
    expect(http.post.mock.calls).toEqual([
      ['integrations/jira/session/', { personal_access_token: 'fixture-token' }],
      ['integrations/jira/session/', { JSESSIONID: 'fixture-session' }]
    ])
  })

  it('keeps the new connection when an older restore finishes after credential exchange', async () => {
    setActivePinia(createPinia())
    const jira = useJiraStore()
    let finishRestore!: (result: { data: unknown }) => void
    http.put.mockReturnValue(new Promise((resolve) => (finishRestore = resolve)))
    const restoring = jira.restoreJiraConnection()
    const connection = {
      state: 'connected',
      user: { username: 'operator', display_name: 'Operator' },
      expires_at: null
    }
    http.post.mockResolvedValue({ data: connection })

    await jira.connectJira('fixture-token', 'personal_access_token')
    finishRestore({ data: { state: 'disconnected', user: null, expires_at: null } })
    await restoring

    expect(jira.jiraConnection).toEqual(connection)
  })

  it('waits for disconnect before restoring when the user opens JIRA', async () => {
    setActivePinia(createPinia())
    const jira = useJiraStore()
    let finishDisconnect!: () => void
    http.delete.mockReturnValue(new Promise<void>((resolve) => (finishDisconnect = resolve)))
    const disconnected = { state: 'disconnected', user: null, expires_at: null }
    http.put.mockResolvedValue({ data: disconnected })

    const disconnecting = jira.disconnectJira()
    const restoring = jira.restoreJiraConnection()
    expect(http.put).not.toHaveBeenCalled()
    finishDisconnect()
    await disconnecting

    await expect(restoring).resolves.toEqual(disconnected)
    expect(http.put).toHaveBeenCalledOnce()
  })
})
