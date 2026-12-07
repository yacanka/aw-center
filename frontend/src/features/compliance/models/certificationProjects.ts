import type { ProjectRegistryItem } from '@/features/projects/models/projectRegistry'

export type CertificationProject = Pick<
  ProjectRegistryItem,
  'slug' | 'name' | 'has_tc_certificate' | 'selection'
>

export type CertificationCard = {
  key: string
  label: string
  grouped: boolean
  members: CertificationProject[]
}

export function certificationCards(projects: readonly CertificationProject[]): CertificationCard[] {
  const entries = projects.flatMap((project) =>
    project.selection ? [{ project, selection: project.selection }] : []
  )
  entries.sort((first, second) => first.selection.order - second.selection.order)
  const cards = new Map<string, CertificationCard>()
  for (const { project, selection } of entries) {
    const key = selection.group?.key ?? project.slug
    const card = cards.get(key)
    if (card) {
      card.members.push(project)
    } else {
      cards.set(key, {
        key,
        label: selection.group?.label ?? selection.label,
        grouped: selection.group !== null,
        members: [project]
      })
    }
  }
  return [...cards.values()]
}
