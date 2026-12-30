import { defineStore } from 'pinia'
import type {
  ProjectCapability,
  ProjectRoleDomain,
  ProjectJiraRole,
  ProjectManagementRole,
  ProjectRegistryItem
} from '@/features/projects/models/projectRegistry'
import {
  DOMAIN_FEATURE,
  hasProjectJiraRole,
  hasProjectManagementRole
} from '@/features/projects/models/projectRegistry'
import { fetchProjectRegistry } from '@/features/projects/api/projectRegistry'
import { fetchProjectOverview, type ProjectOverview } from '@/features/projects/api/projectOverview'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'

export type ProjectCatalogStatus = 'unknown' | 'loading' | 'ready' | 'error'

let pendingRequest: Promise<ProjectRegistryItem[]> | null = null

function enabledRole(projects: ProjectRegistryItem[], slug: string, domain: ProjectRoleDomain) {
  const project = projects.find((item) => item.slug === slug)
  return project?.capabilities.includes(DOMAIN_FEATURE[domain]) ? project.roles[domain] : null
}

/** Own the authenticated project catalog and its domain-role decisions. */
export const useProjectCatalogStore = defineStore('projectCatalog', {
  state: () => ({
    projects: [] as ProjectRegistryItem[],
    status: 'unknown' as ProjectCatalogStatus,
    error: '' as ErrorFeedback,
    requestVersion: 0
  }),
  getters: {
    complianceProjects: (state) =>
      state.projects.filter(
        (project) =>
          project.capabilities.includes('certification') && project.roles.compliance !== null
      ),
    jiraProjects: (state) =>
      state.projects.filter(
        (project) => project.capabilities.includes('jira') && project.roles.jira !== null
      ),
    hasFeature:
      (state) =>
      (slug: string, feature: ProjectCapability): boolean =>
        state.status === 'ready' &&
        state.projects.some(
          (project) => project.slug === slug && project.capabilities.includes(feature)
        ),
    hasAnyRole:
      (state) =>
      (domain: ProjectRoleDomain): boolean =>
        state.status === 'ready' &&
        state.projects.some(
          (project) =>
            project.capabilities.includes(DOMAIN_FEATURE[domain]) && project.roles[domain] !== null
        ),
    roleFor: (state) => (slug: string, domain: ProjectRoleDomain) =>
      enabledRole(state.projects, slug, domain),
    hasManagementRole:
      (state) =>
      (slug: string, domain: 'compliance' | 'organization', minimum: ProjectManagementRole) =>
        hasProjectManagementRole(enabledRole(state.projects, slug, domain), minimum),
    hasJiraRole: (state) => (slug: string, minimum: ProjectJiraRole) =>
      hasProjectJiraRole(enabledRole(state.projects, slug, 'jira'), minimum)
  },
  actions: {
    async refreshConfiguration(): Promise<ProjectOverview[]> {
      const overview = await fetchProjectOverview()
      await this.refreshCatalog()
      return overview
    },
    async refreshCatalog() {
      // A catalog read started before the management update can contain the old metadata.
      pendingRequest = null
      await this.load(true)
    },
    async load(force = false): Promise<ProjectRegistryItem[]> {
      if (!force && this.status === 'ready') return this.projects
      if (pendingRequest) return pendingRequest

      const requestVersion = ++this.requestVersion
      this.status = 'loading'
      this.error = ''
      const request = fetchProjectRegistry()
      pendingRequest = request
      try {
        const projects = await request
        if (requestVersion !== this.requestVersion) return []
        this.projects = projects
        this.status = 'ready'
        return this.projects
      } catch (error) {
        if (requestVersion !== this.requestVersion) return []
        this.projects = []
        this.status = 'error'
        this.error = formatApiErrorFeedback(error)
        throw error
      } finally {
        if (pendingRequest === request) pendingRequest = null
      }
    },
    clear(): void {
      this.requestVersion += 1
      pendingRequest = null
      this.projects = []
      this.status = 'unknown'
      this.error = ''
    }
  }
})
