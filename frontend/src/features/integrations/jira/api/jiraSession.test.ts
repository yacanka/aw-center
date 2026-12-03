import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))

import { connectJira } from './jiraSession'
import { useJiraStore } from '../stores/jira'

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
