import { apiClient, API_BASE_URL } from '@/shared/api/http'
import type { ProjectCapability, ProjectSelection } from '../models/projectRegistry'
import type { IssueProvider } from '@/features/integrations/api/issueLookup'

export interface ManagedProject extends ProjectSelection {
  slug: string
  name: string
  version: number
  enabled: boolean
  capabilities: ProjectCapability[]
  artwork: string
  jira_component: string
  aliases: string[]
  doors_module_path: string
  numarator_formats: string[]
  issue_check_providers: IssueProvider[]
  dcc_label: string
  dcc_template_name: string
  mail_template_name: string
  dcc_controller: string
  has_tc_certificate: boolean
}

export type ProjectForm = Omit<ManagedProject, 'version' | 'has_tc_certificate'>

export interface ProjectSettings {
  version: number
  cover_pages: { match_text: string; match_label: string; default_label: string }
  dashboard_shares: string[]
}

export interface ProjectChange {
  version: number
  created_at: string
  actor_id: number | null
  action: string
  fields: string[]
  import_id: string
}

export interface ImportRow {
  slug: string
  status: 'new' | 'changed' | 'same' | 'error'
  changes: Record<string, { before: unknown; after: unknown }>
  errors: string[]
}
export interface ImportPreview {
  confirmation_token: string
  rows: ImportRow[]
}

interface ImportResult {
  created: number
  updated: number
  skipped: number
  errors: number
}

const root = 'projects/management/'
const itemPath = (slug: string) => root + 'items/' + encodeURIComponent(slug) + '/'

export async function fetchManagedProjects() {
  return (await apiClient.get<ManagedProject[]>(root)).data
}

export interface ProjectArtwork {
  key: string
  label: string
}

export async function fetchArtwork() {
  return (await apiClient.get<ProjectArtwork[]>(root + 'artwork/')).data
}
export async function uploadArtwork(file: File) {
  return (await apiClient.post<ProjectArtwork>(root + 'artwork/', upload(file), { timeout: 60000 }))
    .data
}
export function artworkPreview(key: string) {
  return API_BASE_URL + root + 'artwork/' + encodeURIComponent(key) + '/'
}

export async function reorderProjects(items: ManagedProject[]) {
  await apiClient.post(
    root + 'order/',
    items.map(({ slug, version }) => ({ slug, version }))
  )
}

export async function saveProject(form: ProjectForm, version?: number) {
  if (version === undefined) return (await apiClient.post<ManagedProject>(root, form)).data
  const { slug, ...fields } = form
  return (await apiClient.patch<ManagedProject>(itemPath(slug), { ...fields, version })).data
}

export async function fetchProjectHistory(slug: string) {
  return (await apiClient.get<ProjectChange[]>(itemPath(slug) + 'history/')).data
}

export async function fetchProjectSettings() {
  return (await apiClient.get<ProjectSettings>(root + 'settings/')).data
}
export async function saveProjectSettings(settings: ProjectSettings) {
  return (await apiClient.patch<ProjectSettings>(root + 'settings/', settings)).data
}

function upload(file: File) {
  const data = new FormData()
  data.append('file', file)
  return data
}

export async function uploadCertificate(project: ManagedProject, file: File) {
  const data = upload(file)
  data.append('version', String(project.version))
  return (
    await apiClient.post<ManagedProject>(itemPath(project.slug) + 'certificate/', data, {
      timeout: 60000
    })
  ).data
}

export async function exportProjects() {
  return (await apiClient.get<Blob>('projects/export/', { responseType: 'blob' })).data
}

export async function previewProjects(file: File) {
  return (await apiClient.post<ImportPreview>('projects/imports/preview/', upload(file))).data
}
export async function confirmProjects(file: File, token: string, selected: string[]) {
  const data = upload(file)
  data.append('confirmation_token', token)
  data.append('selected', JSON.stringify(selected))
  return (await apiClient.post<ImportResult>('projects/imports/confirm/', data, { timeout: 60000 }))
    .data
}
