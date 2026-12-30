import type { IssueProvider } from '@/features/integrations/api/issueLookup'

/**
 * Allowed project capabilities shared with the backend registry contract.
 * Adding a capability is a backend/frontend contract change: update
 * backend/projects/constants.py, API/integrity tests, and consumers together.
 */
export const PROJECT_CAPABILITIES = [
  'certification',
  'office',
  'doors',
  'jira',
  'docproof',
  'teamcenter',
  'numarator'
] as const

export type ProjectCapability = (typeof PROJECT_CAPABILITIES)[number]
export const PROJECT_ROLE_DOMAINS = ['compliance', 'organization', 'jira'] as const
export type ProjectRoleDomain = (typeof PROJECT_ROLE_DOMAINS)[number]

/** Certification shares a feature switch while keeping two independent grants. */
export const DOMAIN_FEATURE: Record<ProjectRoleDomain, ProjectCapability> = {
  compliance: 'certification',
  organization: 'certification',
  jira: 'jira'
}
export type ProjectRole = 'viewer' | 'editor' | 'manager' | 'operator' | 'publisher'
export type ProjectManagementRole = 'viewer' | 'editor' | 'manager'
export type ProjectJiraRole = 'viewer' | 'operator' | 'publisher'

export interface ProjectSelection {
  artwork?: string
  order: number
  label: string
  group: { key: string; label: string } | null
}

export const COMPLIANCE_PERMISSIONS = ['read', 'edit', 'add', 'delete', 'integrate'] as const
export type CompliancePermission = (typeof COMPLIANCE_PERMISSIONS)[number]

/** Standard role projections are compact. A custom grant overrides the preset completely. */
export function hasCompliancePermission(
  project: ProjectRegistryItem | undefined,
  action: CompliancePermission
) {
  if (!project?.roles.compliance || !project.capabilities.includes('certification')) return false
  if (project.compliance_permissions) return project.compliance_permissions.includes(action)
  const role = project.roles.compliance
  return role === 'manager' || (role === 'editor' && action !== 'delete') || action === 'read'
}

export interface ProjectRegistryItem {
  compliance_permissions?: CompliancePermission[]
  issue_check_providers?: IssueProvider[]
  slug: string
  name: string
  capabilities: ProjectCapability[]
  roles: Record<ProjectRoleDomain, ProjectRole | null>
  has_tc_certificate?: boolean
  selection?: ProjectSelection
}

const MANAGEMENT_ROLE_RANK: Record<ProjectManagementRole, number> = {
  viewer: 1,
  editor: 2,
  manager: 3
}

const JIRA_ROLE_RANK: Record<ProjectJiraRole, number> = {
  viewer: 1,
  operator: 2,
  publisher: 3
}

/** Compare project-domain roles without reusing unrelated Django model permissions. */
export function hasProjectManagementRole(
  role: ProjectRole | null | undefined,
  minimum: ProjectManagementRole
): boolean {
  if (!role || !(role in MANAGEMENT_ROLE_RANK)) return false
  return MANAGEMENT_ROLE_RANK[role as ProjectManagementRole] >= MANAGEMENT_ROLE_RANK[minimum]
}

/** Compare roles only within the DCC authorization hierarchy. */
export function hasProjectJiraRole(
  role: ProjectRole | null | undefined,
  minimum: ProjectJiraRole
): boolean {
  if (!role || !(role in JIRA_ROLE_RANK)) return false
  return JIRA_ROLE_RANK[role as ProjectJiraRole] >= JIRA_ROLE_RANK[minimum]
}
