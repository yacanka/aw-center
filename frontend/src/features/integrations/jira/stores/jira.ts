import { defineStore } from 'pinia'
import type { LocationQueryRaw } from 'vue-router'
import { notifyError } from '@/shared/services/notify'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import {
  connectJira,
  disconnectJira,
  fetchJiraConnection,
  restoreJiraConnection,
  type JiraAuthMethod,
  type JiraConnection
} from '@/features/integrations/jira/api/jiraSession'

interface JiraConnectionReturn {
  name: 'jira' | 'ecrTask' | 'jobs'
  query: LocationQueryRaw
}

let nextConnectionRevision = 0
// Pinia can proxy `this` per action. The store's state is shared across those calls.
const pendingConnectionReads = new WeakMap<
  object,
  { revision: number; request: Promise<JiraConnection> }
>()
const pendingDisconnects = new WeakMap<object, Promise<void>>()

export const useJiraStore = defineStore('jira', {
  state: () => ({
    jiraConnection: disconnectedJiraConnection() as JiraConnection,
    connectionReturn: null as JiraConnectionReturn | null,
    connectionRevision: ++nextConnectionRevision
  }),
  getters: {
    isJiraConnected: (state) => state.jiraConnection.state === 'connected',
    getJiraConnection: (state) => state.jiraConnection
  },
  actions: {
    /** Load the public, credential-free JIRA connection state. */
    fetchJiraConnection(): Promise<JiraConnection> {
      const state = this.$state
      const revision = this.connectionRevision
      const pending = pendingConnectionReads.get(state)
      if (pending?.revision === revision) return pending.request

      const request = fetchJiraConnection()
        .then((connection) => {
          if (this.connectionRevision === revision) this.jiraConnection = connection
          return this.jiraConnection
        })
        .catch((error) => {
          if (this.connectionRevision !== revision) return this.jiraConnection
          notifyError(formatApiError(error))
          throw error
        })
        .finally(() => {
          if (pendingConnectionReads.get(state)?.request === request) {
            pendingConnectionReads.delete(state)
          }
        })
      pendingConnectionReads.set(state, { revision, request })
      return request
    },
    async restoreJiraConnection(): Promise<JiraConnection> {
      const pending = pendingDisconnects.get(this.$state)
      if (pending) await pending.catch(() => undefined)
      this.invalidateJiraConnection()
      const revision = this.connectionRevision
      const connection = await restoreJiraConnection()
      if (this.connectionRevision === revision) {
        this.connectionRevision = ++nextConnectionRevision
        this.jiraConnection = connection
      }
      return this.jiraConnection
    },
    /** Exchange a one-time credential for an opaque server-side JIRA connection. */
    async connectJira(
      credential: string,
      method: JiraAuthMethod = 'session_id'
    ): Promise<JiraConnection> {
      const revision = (this.connectionRevision = ++nextConnectionRevision)
      try {
        const connection = await connectJira(credential, method)
        if (this.connectionRevision === revision) {
          this.connectionRevision = ++nextConnectionRevision
          this.jiraConnection = connection
        }
        return this.jiraConnection
      } catch (error) {
        notifyError(formatApiError(error))
        throw error
      }
    },
    /** Revoke the opaque server-side JIRA connection. */
    async disconnectJira(): Promise<void> {
      const state = this.$state
      const pending = pendingDisconnects.get(state)
      if (pending) return pending
      const revision = (this.connectionRevision = ++nextConnectionRevision)
      const request = disconnectJira()
      pendingDisconnects.set(state, request)
      try {
        await request
        if (this.connectionRevision === revision) this.invalidateJiraConnection()
      } catch (error) {
        notifyError(formatApiError(error))
        throw error
      } finally {
        pendingDisconnects.delete(state)
      }
    },
    invalidateIfSessionError(error: unknown): void {
      const code = getApiErrorCode(error)
      if (code === 'JIRA_SESSION_REQUIRED' || code === 'JIRA_SESSION_INVALID') {
        this.invalidateJiraConnection()
      }
    },
    invalidateJiraConnection(): void {
      this.connectionRevision = ++nextConnectionRevision
      this.jiraConnection = disconnectedJiraConnection()
    }
  }
})

function disconnectedJiraConnection(): JiraConnection {
  return { state: 'disconnected', user: null, expires_at: null }
}
