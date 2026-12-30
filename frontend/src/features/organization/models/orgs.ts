export interface IProject {
  slug: string
  name: string
  can_manage: boolean
  can_import_panels: boolean
  can_manage_people: boolean
  can_manage_access: boolean
}

export const roleOptions = ['AS', 'CVE', 'IPT', 'SSB', 'Air Force', 'PSK', 'PCE'].map((value) => ({
  label: value,
  value
}))

export const assignmentRemovalNotice =
  'Removing the last assignment in this project revokes automatic read and all personal Certification permissions. Group permissions remain.'

export interface Contact {
  id: number
  project: string
  project_name: string
  panel: number | null
  panel_name: string
  panel_ata: string
  ata_chapter: number | null
  name: string
  email: string
  responsibility_role: string
}

export interface PanelAtaChapter {
  id?: number
  ata: string
}

export interface IPanel {
  id?: number
  name: string
  slug?: string
  project?: string
  project_slug?: string
  ata: string
  ata_chapters?: PanelAtaChapter[]
}

export interface IResponsible {
  id?: number
  version?: number
  project?: string
  panel: number | null
  panel_ata?: string
  ata_chapter?: number | null
  name: string
  email: string
  responsibility_role: string
  panel_name?: string
  person_id: string
}

export interface IPerson {
  id?: number
  version?: number
  user_id?: number | null
  username?: string
  person_id: string
  name: string
  email: string
  mail?: string
}

export type OrganizationOption = { label: string; value: string | number }
