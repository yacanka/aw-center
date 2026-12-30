import { apiClient } from '@/shared/api/http'

export interface JiraProject {
  name: string
  slug: string
}

export async function fetchJiraAvailability() {
  return (
    await apiClient.get<{ jira: boolean; office: boolean }>(
      'integrations/jira/projects/?availability=1'
    )
  ).data
}

export async function fetchJiraProjects(office = false): Promise<JiraProject[]> {
  return (
    await apiClient.get<JiraProject[]>(
      office ? 'integrations/jira/projects/?office=1' : 'integrations/jira/projects/'
    )
  ).data
}
