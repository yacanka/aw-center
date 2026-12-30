import { apiClient as axios } from '@/shared/api/http'
import { readWithRetry } from '@/shared/api/readWithRetry'
import {
  PROJECT_CAPABILITIES,
  PROJECT_ROLE_DOMAINS,
  DOMAIN_FEATURE,
  COMPLIANCE_PERMISSIONS,
  type ProjectCapability,
  type ProjectRoleDomain,
  type ProjectRegistryItem
} from '@/features/projects/models/projectRegistry'

/** Fetch all project entries for which the authenticated user has a domain role. */
export async function fetchProjectRegistry(): Promise<ProjectRegistryItem[]> {
  const response = await readWithRetry((signal) => axios.get<unknown>('projects/', { signal }))
  return parseProjectRegistryItems(response.data)
}

export function parseProjectRegistryItems(
  data: unknown,
  domain?: ProjectRoleDomain
): ProjectRegistryItem[] {
  if (!Array.isArray(data)) throw new Error('The project catalog response is invalid.')

  if (!data.every(isProjectRegistryItem)) {
    throw new Error('The project catalog contains an invalid item.')
  }

  return data.filter((project) =>
    domain
      ? project.roles[domain] !== null
      : PROJECT_ROLE_DOMAINS.some((key) => project.roles[key] !== null)
  )
}

function isProjectRegistryItem(item: unknown): item is ProjectRegistryItem {
  if (!isRecord(item)) return false
  const capabilities = item.capabilities
  const roles = item.roles
  if (
    typeof item.slug !== 'string' ||
    item.slug.length > 50 ||
    !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(item.slug) ||
    typeof item.name !== 'string' ||
    !item.name.trim() ||
    Array.from(item.name).length > 255 ||
    (item.has_tc_certificate !== undefined && typeof item.has_tc_certificate !== 'boolean') ||
    (item.selection !== undefined && !isProjectSelection(item.selection)) ||
    (item.compliance_permissions !== undefined &&
      (!Array.isArray(item.compliance_permissions) ||
        !item.compliance_permissions.every((key) => COMPLIANCE_PERMISSIONS.includes(key)))) ||
    !isProjectCapabilityArray(capabilities) ||
    (item.issue_check_providers !== undefined &&
      (!Array.isArray(item.issue_check_providers) ||
        new Set(item.issue_check_providers).size !== item.issue_check_providers.length ||
        !item.issue_check_providers.every(
          (provider) =>
            (provider === 'docproof' || provider === 'teamcenter') &&
            capabilities.includes(provider)
        ))) ||
    !isProjectRoles(roles)
  ) {
    return false
  }

  return PROJECT_ROLE_DOMAINS.every(
    (domain) => roles[domain] === null || capabilities.includes(DOMAIN_FEATURE[domain])
  )
}

function isProjectSelection(value: unknown): boolean {
  if (!isRecord(value)) return false
  const { order, label, group } = value
  return (
    (value.artwork === undefined || typeof value.artwork === 'string') &&
    typeof order === 'number' &&
    Number.isSafeInteger(order) &&
    order >= 0 &&
    typeof label === 'string' &&
    !!label.trim() &&
    (group === null ||
      (isRecord(group) &&
        typeof group.key === 'string' &&
        !!group.key.trim() &&
        typeof group.label === 'string' &&
        !!group.label.trim()))
  )
}

function isRecord(item: unknown): item is Record<string, unknown> {
  return Object.prototype.toString.call(item) === '[object Object]'
}

function isProjectCapabilityArray(item: unknown): item is ProjectCapability[] {
  return (
    Array.isArray(item) && new Set(item).size === item.length && item.every(isProjectCapability)
  )
}

function isProjectCapability(item: unknown): item is ProjectCapability {
  return typeof item === 'string' && PROJECT_CAPABILITIES.includes(item as ProjectCapability)
}

function isProjectRoles(item: unknown): item is ProjectRegistryItem['roles'] {
  if (!isRecord(item)) return false
  return (
    [null, 'viewer', 'editor', 'manager'].includes(item.compliance as string | null) &&
    [null, 'viewer', 'manager'].includes(item.organization as string | null) &&
    [null, 'viewer', 'operator', 'publisher'].includes(item.jira as string | null)
  )
}
