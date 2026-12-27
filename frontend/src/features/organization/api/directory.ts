import { apiClient } from '@/shared/api/http'
import { organizationPath } from '@/shared/api/apiPaths'
import type { Contact, IProject } from '../models/orgs'
import type { MailSettings, Permission, PermissionDirectory } from '../models/administration'

interface Directory {
  results: Contact[]
  projects: IProject[]
  can_manage: boolean
}

export async function fetchDirectory() {
  return (await apiClient.get<Directory>('organization/directory/')).data
}

export async function fetchPermissions(project: string) {
  return (await apiClient.get<PermissionDirectory>(organizationPath(project, 'permissions'))).data
}

export async function savePermissions(
  project: string,
  target: { user_id: number } | { group_id: number },
  permissions: Permission[],
  version: number
) {
  return (
    await apiClient.put<PermissionDirectory>(organizationPath(project, 'permissions'), {
      ...target,
      permissions,
      version
    })
  ).data
}

interface AccountImpact {
  projects: { slug: string; name: string; personal: Permission[]; group: Permission[] }[]
}

export async function fetchAccountImpact(project: string, person: number) {
  return (
    await apiClient.get<AccountImpact>(organizationPath(project, 'people', person, 'account'))
  ).data
}

export async function linkAccount(
  project: string,
  person: number,
  user_id: number | null,
  version: number,
  reviewed_projects: AccountImpact['projects']
) {
  await apiClient.post(organizationPath(project, 'people', person, 'account'), {
    user_id,
    version,
    reviewed_projects
  })
}

export async function fetchMailSettings(project: string) {
  return (await apiClient.get<MailSettings>(organizationPath(project, 'mail-settings'))).data
}

export async function saveMailSettings(project: string, settings: MailSettings) {
  return (await apiClient.put<MailSettings>(organizationPath(project, 'mail-settings'), settings))
    .data
}
