import { apiClient } from '@/shared/api/http'
import type { ProjectRegistryItem } from '../models/projectRegistry'

export const fieldLabels = {
  jira_component: 'JIRA component',
  aliases: 'Aliases',
  dcc_label: 'DCC label',
  dcc_template_name: 'DCC Word template',
  mail_template_name: 'Email template name'
} as const

export const statusLabels = {
  configured: 'Configured',
  invalid: 'Invalid',
  missing: 'Not configured',
  unavailable: 'Could not read configuration',
  partial: 'Partially valid',
  ambiguous: 'Conflicting name'
} as const

interface FieldDetail {
  status: keyof typeof statusLabels
  value?: string | string[]
}

export interface ProjectOverview extends ProjectRegistryItem {
  enabled: boolean
  configuration: Partial<Record<keyof typeof fieldLabels, FieldDetail>>
}

export async function fetchProjectOverview(): Promise<ProjectOverview[]> {
  return (await apiClient.get<ProjectOverview[]>('projects/overview/')).data
}
