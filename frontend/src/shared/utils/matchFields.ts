export interface FieldMatch {
  source: string
  value?: string
  suggestion?: string
}

const aliases = new Map([
  ['sorumlu', 'assignee'],
  ['target date', 'due date']
])

function normalize(value: string) {
  return value.trim().normalize('NFC').toLowerCase()
}

/** A match must be unique in both directions, including collisions between IDs and labels. */
export function matchFields(
  sources: string[],
  targets: { value: string; label: string }[]
): FieldMatch[] {
  const byName = new Map<string, Set<string>>()
  for (const target of targets) {
    for (const name of [target.value, target.label].map(normalize)) {
      if (!name || !target.value) continue
      if (!byName.has(name)) byName.set(name, new Set())
      byName.get(name)!.add(target.value)
    }
  }
  const counts = new Map<string, number>()
  const matches = sources.map((source) => {
    const name = normalize(source)
    const candidates = byName.get(name)
    if (candidates) {
      for (const id of candidates) counts.set(id, (counts.get(id) ?? 0) + 1)
      return candidates.size === 1 ? { source, value: [...candidates][0] } : { source }
    }
    const suggestions = byName.get(aliases.get(name) ?? '')
    return suggestions?.size === 1 ? { source, suggestion: [...suggestions][0] } : { source }
  })
  return matches.map((match) => {
    if (match.value && counts.get(match.value) !== 1) return { source: match.source }
    if (match.suggestion && counts.has(match.suggestion)) return { source: match.source }
    return match
  })
}
