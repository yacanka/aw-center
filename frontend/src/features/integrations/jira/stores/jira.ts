import { defineStore } from 'pinia'
import type { LocationQueryRaw } from 'vue-router'
import { notifyError } from '@/shared/services/notify'
import { formatApiError } from '@/shared/api/apiError'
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
    async fetchJiraConnection(): Promise<JiraConnection> {
      const revision = this.connectionRevision
      try {
        const connection = await fetchJiraConnection()
        if (this.connectionRevision === revision) this.jiraConnection = connection
        return this.jiraConnection
      } catch (error) {
        notifyError(formatApiError(error))
        throw error
      }
    },
    async restoreJiraConnection(): Promise<JiraConnection> {
      const pending = pendingDisconnects.get(this)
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
      const pending = pendingDisconnects.get(this)
      if (pending) return pending
      const revision = (this.connectionRevision = ++nextConnectionRevision)
      const request = disconnectJira()
      pendingDisconnects.set(this, request)
      try {
        await request
        if (this.connectionRevision === revision) this.invalidateJiraConnection()
      } catch (error) {
        notifyError(formatApiError(error))
        throw error
      } finally {
        pendingDisconnects.delete(this)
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
