import type { ProjectRegistryItem } from '@/features/projects/models/projectRegistry'

export type CertificationProject = Pick<
  ProjectRegistryItem,
  'slug' | 'name' | 'has_tc_certificate' | 'selection'
>

export type CertificationCard = {
  artwork?: { key: string; project: string }
  key: string
  label: string
  grouped: boolean
  members: CertificationProject[]
}

/** A sole visible group still requires a choice when it has more than one member. */
export function onlyCertificationProject(cards: CertificationCard[]) {
  return cards.length === 1 && cards[0].members.length === 1 ? cards[0].members[0].slug : undefined
}

export function certificationCards(projects: readonly CertificationProject[]): CertificationCard[] {
  const entries = projects.flatMap((project) =>
    project.selection ? [{ project, selection: project.selection }] : []
  )
  entries.sort(
    (first, second) =>
      first.selection.order - second.selection.order ||
      (first.project.slug < second.project.slug
        ? -1
        : first.project.slug > second.project.slug
          ? 1
          : 0)
  )
  const cards = new Map<string, CertificationCard>()
  for (const { project, selection } of entries) {
    const key = selection.group ? `group:${selection.group.key}` : project.slug
    // The artwork endpoint checks the grant on the member that owns the image.
    const artwork = selection.artwork
      ? { key: selection.artwork, project: project.slug }
      : undefined
    const card = cards.get(key)
    if (card) {
      card.members.push(project)
      card.artwork ??= artwork
    } else {
      cards.set(key, {
        key,
        artwork,
        label: selection.group?.label ?? selection.label,
        grouped: selection.group !== null,
        members: [project]
      })
    }
  }
  for (const card of cards.values()) {
    if (!card.grouped || card.members.length !== 1) continue
    const member = card.members[0]
    const label = member.selection?.label ?? member.name
    if (card.label !== label) card.label += ' · ' + label
    card.grouped = false
  }
  return [...cards.values()]
}
