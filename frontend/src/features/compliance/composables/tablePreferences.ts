import type { ICompDocFieldMetadata } from '../models/compdocs'

/** Persist only structured filters, with current field and option validation on restore. */
export function tableView(
  saved: Record<string, unknown>,
  fields: ICompDocFieldMetadata[],
  sources: Record<string, string[]>
) {
  const ordering =
    typeof saved.ordering === 'string' &&
    fields.some(
      (field) =>
        field.sortable && (saved.ordering === field.key || saved.ordering === '-' + field.key)
    )
      ? saved.ordering
      : null
  const filters: Record<string, unknown> = {}
  if (!saved.filters || typeof saved.filters !== 'object') return { ordering, filters }
  const input = saved.filters as Record<string, unknown>
  for (const { key, filter_kind, option_source, choices } of fields) {
    const value = input[key]
    if (filter_kind === 'boolean' && typeof value === 'boolean') filters[key] = value
    if (filter_kind === 'date' && value && typeof value === 'object') {
      const { date, type } = value as Record<string, unknown>
      if (
        typeof date === 'string' &&
        /^(?:\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})$/.test(date) &&
        typeof type === 'string' &&
        ['==', '!=', '<', '<=', '>', '>='].includes(type)
      )
        filters[key] = { date, type }
    }
    if (filter_kind !== 'select' || !Array.isArray(value)) continue
    const available = option_source
      ? (sources[option_source] ?? [])
      : choices.map((item) => item.value)
    const selected = value.filter((item) => available.includes(item))
    if (selected.length) filters[key] = selected
  }
  return { filters, ordering }
}
