import type { IUser } from './auth'
import { navigationAccessPolicy, resolveRouteAccess } from '../services/accessPolicy'

export function canUseJiraDocuments(user: IUser) {
  return resolveRouteAccess(navigationAccessPolicy('/jira?jira_tab=documents'), user) === 'allow'
}

/** Workspace permissions also used by the direct-grant editor. */
export const jiraApplications = [
  { label: 'Watcher', value: 'watcher', permission: 'use_jira_watcher' },
  { label: 'Subtasks', value: 'subtask', permission: 'use_jira_subtasks' },
  { label: 'Meeting Minutes', value: 'minutes', permission: 'use_jira_minutes' },
  { label: 'DCC Creator', value: 'jira', permission: 'use_jira_dcc' },
  { label: 'Documents', value: 'documents', permission: 'use_jira_documents' }
]

export const jiraPermissions = [
  ...jiraApplications,
  { label: 'Publish meeting tasks', permission: 'publish_jira_minutes' },
  { label: 'Manage document templates', permission: 'manage_jira_document_templates' }
]
