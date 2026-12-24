import { apiClient } from '@/shared/api/http'

export interface JiraProject {
  name: string
  slug: string
}

export async function fetchJiraProjects(): Promise<JiraProject[]> {
  return (await apiClient.get<JiraProject[]>('integrations/jira/projects/')).data
}
