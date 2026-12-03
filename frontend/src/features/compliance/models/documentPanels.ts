import type { ICompDoc, PanelAssignment } from './compdocs'

export function documentPanels(document: ICompDoc): PanelAssignment[] {
  if (document.panel_assignments) return document.panel_assignments
  if (!document.panel && !document.panel_name) return []
  return [
    {
      panel: document.panel,
      name: document.panel_name,
      ata_chapters: document.ata ? [document.ata] : []
    }
  ]
}

export function resolvedChapters(document: ICompDoc): string[] {
  if (!document.panel_assignments) return document.ata ? [document.ata] : []
  return [...new Set(document.panel_assignments.flatMap((assignment) => assignment.ata_chapters))]
}

export function chapterLabel(document: ICompDoc): string {
  return [
    ...resolvedChapters(document),
    ...(document.unassigned_ata_chapters || []).map((ata) => `${ata} (unassigned)`)
  ].join(', ')
}
