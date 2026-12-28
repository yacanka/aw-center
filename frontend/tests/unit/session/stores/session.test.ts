// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createApp, defineComponent, nextTick, watch } from 'vue'
import { mount } from '@vue/test-utils'

vi.mock('@/features/session/api/sessionApi', () => ({
  changeSessionPassword: vi.fn(),
  confirmPasswordReset: vi.fn(),
  createSession: vi.fn(),
  deleteSession: vi.fn(),
  fetchSession: vi.fn(),
  requestPasswordReset: vi.fn(),
  updateSessionProfile: vi.fn(),
  updateSessionPreferences: vi.fn()
}))
vi.mock('@/shared/services/notify', () => ({
  notifyError: vi.fn(),
  notifySuccess: vi.fn()
}))

import * as sessionApi from '@/features/session/api/sessionApi'
import { notifySuccess } from '@/shared/services/notify'
import { useSessionStore } from '@/features/session/stores/session'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { registerSessionScopedStore } from '@/features/session/stores/sessionScope'

const currentUser = { id: 7, username: 'operator', is_active: true }
const SessionHarness = defineComponent({
  setup: () => ({ session: useSessionStore() }),
  template: '<output data-status>{{ session.status }}</output>'
})

describe('session store', () => {
  beforeEach(() => {
    const pinia = createPinia()
    pinia.use(registerSessionScopedStore)
    createApp({}).use(pinia)
    setActivePinia(pinia)
    vi.clearAllMocks()
  })

  it('authenticates only after the server session bootstrap succeeds', async () => {
    vi.mocked(sessionApi.fetchSession).mockResolvedValue({
      state: 'authenticated',
      user: currentUser
    })
    const session = useSessionStore()

    await expect(session.bootstrap()).resolves.toBe('authenticated')

    expect(session.getUser).toEqual(currentUser)
    expect(session.isAuthenticated).toBe(true)
    await session.bootstrap()
    expect(sessionApi.fetchSession).toHaveBeenCalledOnce()
  })

  it('treats the explicit anonymous bootstrap response as initialized and signed out', async () => {
    vi.mocked(sessionApi.fetchSession).mockResolvedValue({ state: 'anonymous', user: null })
    const session = useSessionStore()

    await expect(session.bootstrap()).resolves.toBe('anonymous')

    expect(session.isSessionInitialized).toBe(true)
    expect(session.isAuthenticated).toBe(false)
    expect(session.user).toBeNull()
  })

  it('fails closed on a network error and never restores a cached identity', async () => {
    vi.mocked(sessionApi.fetchSession).mockRejectedValue(new Error('offline'))
    const session = useSessionStore()

    await expect(session.bootstrap()).resolves.toBe('unavailable')

    expect(session.user).toBeNull()
    expect(session.isAuthenticated).toBe(false)
  })

  it('checks the active account once when a login response is lost without replaying the login', async () => {
    vi.mocked(sessionApi.createSession).mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 504 }
    })
    vi.mocked(sessionApi.fetchSession).mockResolvedValueOnce({
      state: 'authenticated',
      user: currentUser
    })
    const session = useSessionStore()
    const credentials = { username: currentUser.username, password: '' }
    const attempt = session.login(credentials)
    await expect(session.login(credentials)).resolves.toBeNull()
    await expect(attempt).resolves.toEqual(currentUser)
    expect(sessionApi.createSession).toHaveBeenCalledOnce()
    expect(sessionApi.fetchSession).toHaveBeenCalledOnce()
    expect(session.isAuthenticated).toBe(true)
  })

  it('never exposes a different account while checking a lost login response', async () => {
    vi.mocked(sessionApi.createSession).mockRejectedValueOnce({
      isAxiosError: true,
      code: 'ERR_NETWORK'
    })
    vi.mocked(sessionApi.fetchSession).mockResolvedValueOnce({
      state: 'authenticated',
      user: currentUser
    })
    const session = useSessionStore()
    const identities: number[] = []
    const stop = watch(
      () => session.user,
      (user) => {
        if (user?.id) identities.push(user.id)
      },
      { flush: 'sync' }
    )
    await expect(session.login({ username: 'different', password: '' })).resolves.toBeNull()
    stop()
    expect(identities).toEqual([])
    expect(session.status).toBe('anonymous')
  })

  it('does not probe an invalid login or silently submit credentials again', async () => {
    vi.mocked(sessionApi.createSession).mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 403 }
    })
    const session = useSessionStore()
    await expect(
      session.login({ username: currentUser.username, password: '' })
    ).resolves.toBeNull()
    expect(sessionApi.createSession).toHaveBeenCalledOnce()
    expect(sessionApi.fetchSession).not.toHaveBeenCalled()
  })

  it('renders an unavailable session state after bootstrap transport failure', async () => {
    vi.mocked(sessionApi.fetchSession).mockRejectedValue(new Error('offline'))
    const wrapper = mount(SessionHarness)

    await wrapper.vm.session.bootstrap()
    await nextTick()

    expect(wrapper.get('[data-status]').text()).toBe('unavailable')
  })

  it('does not clear local authenticated state or report success when logout fails', async () => {
    vi.mocked(sessionApi.deleteSession).mockRejectedValue(new Error('offline'))
    const session = useSessionStore()
    session.setAuthenticatedUser(currentUser)

    await expect(session.logout()).rejects.toThrow('offline')

    expect(session.status).toBe('authenticated')
    expect(session.getUser).toEqual(currentUser)
    expect(notifySuccess).not.toHaveBeenCalled()
  })

  it('closes the session only after confirming a lost logout response', async () => {
    const session = useSessionStore()
    session.setAuthenticatedUser(currentUser)
    vi.mocked(sessionApi.deleteSession).mockRejectedValueOnce({
      isAxiosError: true,
      code: 'ERR_NETWORK'
    })
    vi.mocked(sessionApi.fetchSession).mockResolvedValueOnce({ state: 'anonymous', user: null })
    await session.logout()
    expect(sessionApi.deleteSession).toHaveBeenCalledOnce()
    expect(sessionApi.fetchSession).toHaveBeenCalledOnce()
    expect(session.status).toBe('anonymous')
  })

  it('confirms matching profile and preference writes with reads only', async () => {
    const session = useSessionStore()
    const profile = { first_name: 'First', last_name: 'Last', email: 'test@example.com' }
    const user = { ...currentUser, ...profile, preferences: { has_particles: false } }
    session.setAuthenticatedUser({ ...currentUser })
    const lost = { isAxiosError: true, response: { status: 504 } }
    vi.mocked(sessionApi.updateSessionProfile).mockRejectedValueOnce(lost)
    vi.mocked(sessionApi.updateSessionPreferences).mockRejectedValueOnce(lost)
    vi.mocked(sessionApi.fetchSession).mockResolvedValue({ state: 'authenticated', user })
    await expect(session.updateProfile(profile)).resolves.toEqual(profile)
    await session.updatePreference(user.preferences)
    expect(session.user).toMatchObject(user)
    expect(sessionApi.fetchSession).toHaveBeenCalledTimes(2)
    expect(sessionApi.updateSessionProfile).toHaveBeenCalledOnce()
    expect(sessionApi.updateSessionPreferences).toHaveBeenCalledOnce()
  })

  it('does not treat another account or an old value as a confirmed change', async () => {
    const session = useSessionStore()
    session.setAuthenticatedUser({ ...currentUser, preferences: { theme: 'dark' } })
    const lost = { isAxiosError: true, code: 'ETIMEDOUT' }
    vi.mocked(sessionApi.updateSessionPreferences).mockRejectedValue(lost)
    for (const user of [
      { ...currentUser, id: 91, preferences: { theme: 'light' as const } },
      { ...currentUser, preferences: { theme: 'dark' as const } }
    ]) {
      vi.mocked(sessionApi.fetchSession).mockResolvedValueOnce({ state: 'authenticated', user })
      await expect(session.updatePreference({ theme: 'light' })).rejects.toBe(lost)
      expect(session.user?.id).toBe(currentUser.id)
      expect(session.getPreferences.theme).toBe('dark')
    }
    expect(notifySuccess).not.toHaveBeenCalled()
  })

  it('becomes anonymous only after server-side logout succeeds', async () => {
    vi.mocked(sessionApi.deleteSession).mockResolvedValue()
    const session = useSessionStore()
    session.setAuthenticatedUser(currentUser)

    await session.logout()

    expect(session.status).toBe('anonymous')
    expect(session.user).toBeNull()
    expect(notifySuccess).toHaveBeenCalledWith('Logout successful')
  })

  it('clears account-scoped feature state when the session becomes anonymous', () => {
    const session = useSessionStore()
    const dcc = useJiraStore()
    dcc.jiraConnection = {
      state: 'connected',
      user: { username: 'operator', display_name: 'Operator' },
      expires_at: '2099-01-01T00:00:00Z'
    }

    session.markAnonymous()

    expect(dcc.jiraConnection.state).toBe('disconnected')
    expect(dcc.jiraConnection.user).toBeNull()
  })

  it('clears account-scoped feature state before switching identities', () => {
    const session = useSessionStore()
    const dcc = useJiraStore()
    session.setAuthenticatedUser(currentUser)
    dcc.jiraConnection = {
      state: 'connected',
      user: { username: 'operator', display_name: 'Operator' },
      expires_at: '2099-01-01T00:00:00Z'
    }

    session.setAuthenticatedUser({ ...currentUser, id: 8, username: 'publisher' })

    expect(dcc.jiraConnection.state).toBe('disconnected')
    expect(dcc.jiraConnection.user).toBeNull()
    expect(session.getUser.username).toBe('publisher')
  })

  it('clears cached feature state if the current identity becomes dashboard-only', () => {
    const session = useSessionStore()
    const jira = useJiraStore()
    session.setAuthenticatedUser(currentUser)
    jira.jiraConnection = {
      state: 'connected',
      user: { username: 'operator', display_name: 'Operator' },
      expires_at: '2099-01-01T00:00:00Z'
    }

    session.setAuthenticatedUser({ ...currentUser, dashboard_only: true })

    expect(jira.jiraConnection.state).toBe('disconnected')
    expect(session.getUser.dashboard_only).toBe(true)
  })
})
