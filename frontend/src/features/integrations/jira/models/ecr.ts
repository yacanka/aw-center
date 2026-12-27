import type { EcrSnapshot } from '../api/ecrWorkflows'

/** A non-empty PDF hint must match one authorized project exactly. */
export function matchEcrProject(name: string, options: { label: string; value: string }[]) {
  const target = name.trim().toLowerCase()
  const matches = target
    ? options.filter((p) => [p.label, p.value].some((s) => s.trim().toLowerCase() === target))
    : options
  return matches.length === 1 ? [matches[0].value] : []
}

export const snapshotFields: ReadonlyArray<{
  key: keyof EcrSnapshot
  label: string
  wide?: boolean
}> = [
  { key: 'title', label: 'Title', wide: true },
  { key: 'project', label: 'Source project' },
  { key: 'change_class', label: 'Change class' },
  { key: 'change_type', label: 'Change type' },
  { key: 'effectivity', label: 'Effectivity' },
  { key: 'track_type', label: 'Track type' },
  { key: 'record_of_change', label: 'Record of change', wide: true },
  { key: 'requestor', label: 'Requestor' },
  { key: 'originator', label: 'Originator' },
  { key: 'ata', label: 'ATA' },
  { key: 'subata', label: 'Sub-ATA' },
  { key: 'initiator', label: 'Initiator' },
  { key: 'impacted_groups', label: 'Impacted groups' },
  { key: 'justification', label: 'Justification', wide: true },
  { key: 'proposed_solution', label: 'Proposed solution', wide: true },
  {
    key: 'nonimplementation_consequence',
    label: 'Consequence of non-implementation',
    wide: true
  }
]
